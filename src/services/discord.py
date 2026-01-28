"""Discord webhook notification service with tiered routing."""

import asyncio
import logging
from datetime import datetime
from typing import Optional, List

import httpx

from ..config import Config, WebhookConfig
from ..models import EnrichedAlertData
from .routing import AlertTier, TierRouter, TIER_TO_CHANNELS

logger = logging.getLogger(__name__)


class TieredDiscordNotifier:
    """Send tiered notifications to specific Discord webhooks.
    
    Each trade goes to exactly ONE channel (or two for the 20c high-value case).
    No default fallback - only sends to tier-specific channels.
    """
    
    def __init__(
        self,
        webhooks: WebhookConfig,
        router: TierRouter,
        status_webhook: Optional[str] = None,
        dry_run: bool = False,
        max_retries: int = 3,
    ):
        """Initialize the tiered Discord notifier.
        
        Args:
            webhooks: WebhookConfig with all 10 channel URLs.
            router: TierRouter for determining alert destinations.
            status_webhook: Optional webhook for status messages.
            dry_run: If True, log notifications instead of sending.
            max_retries: Maximum retry attempts for failed sends.
        """
        self.webhooks = webhooks
        self.router = router
        self.status_webhook = status_webhook
        self.dry_run = dry_run
        self.max_retries = max_retries
        self._client: Optional[httpx.AsyncClient] = None
    
    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client
    
    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None
    
    def _format_embed(self, alert: EnrichedAlertData, tier: AlertTier) -> dict:
        """Format an alert as a Discord embed with full details.
        
        Args:
            alert: The enriched alert data to format.
            tier: The alert tier for formatting.
            
        Returns:
            Discord embed dictionary.
        """
        title, color, emoji = self.router.get_tier_display_info(tier)
        
        # Calculate shares
        shares = alert.trade.size
        
        embed = {
            "title": title,
            "color": color,
            "fields": [
                {
                    "name": "💰 Bet Size",
                    "value": f"**${alert.bet_usd:,.2f} USD**",
                    "inline": True,
                },
                {
                    "name": "💲 Price",
                    "value": f"${alert.trade.price:.2f}",
                    "inline": True,
                },
                {
                    "name": "📦 Shares",
                    "value": f"{shares:,.0f}",
                    "inline": True,
                },
                {
                    "name": "📊 Market",
                    "value": f"[{alert.market_title[:80]}]({alert.market_url})",
                    "inline": False,
                },
                {
                    "name": "🎲 Outcome",
                    "value": alert.outcome or "N/A",
                    "inline": True,
                },
                {
                    "name": "👤 Trader",
                    "value": f"[{alert.user_display_name}]({alert.user_profile_url})",
                    "inline": True,
                },
                {
                    "name": "📅 Account Age",
                    "value": f"{alert.account_age_days} days",
                    "inline": True,
                },
                {
                    "name": "📈 Lifetime Bets",
                    "value": str(alert.lifetime_bets),
                    "inline": True,
                },
            ],
            "footer": {
                "text": f"Rule: {tier.value} | Trade: {alert.trade.id[:16]}...",
            },
            "timestamp": alert.timestamp.isoformat(),
        }
        
        # Add market image if available
        if alert.icon:
            embed["thumbnail"] = {"url": alert.icon}
        
        return embed
    
    async def _send_to_webhook(
        self, 
        webhook_url: str, 
        embed: dict, 
        trade_id: str,
        tier: AlertTier,
        channel: int,
    ) -> bool:
        """Send an embed to a specific webhook with logging.
        
        Args:
            webhook_url: The Discord webhook URL.
            embed: The embed dictionary.
            trade_id: Trade ID for logging.
            tier: Alert tier for logging.
            channel: Channel number for logging.
            
        Returns:
            True if sent successfully.
        """
        if self.dry_run:
            logger.info(
                f"[DRY RUN] Would send alert: "
                f"trade_id={trade_id[:16]}... | "
                f"rule={tier.value} | "
                f"channel={channel} | "
                f"webhook={webhook_url[:50]}..."
            )
            return True
        
        payload = {"embeds": [embed]}
        client = await self._get_client()
        last_error: Optional[Exception] = None
        
        for attempt in range(self.max_retries):
            try:
                response = await client.post(webhook_url, json=payload)
                
                if response.status_code == 204:
                    logger.info(
                        f"✅ Alert sent: "
                        f"trade_id={trade_id[:16]}... | "
                        f"rule={tier.value} | "
                        f"channel={channel}"
                    )
                    return True
                
                if response.status_code == 429:
                    retry_after = response.json().get("retry_after", 2 ** attempt)
                    logger.warning(f"Discord rate limit, waiting {retry_after}s")
                    await asyncio.sleep(retry_after)
                    continue
                
                response.raise_for_status()
                return True
                
            except httpx.HTTPStatusError as e:
                last_error = e
                logger.warning(f"Discord webhook error (attempt {attempt + 1}): {e}")
                await asyncio.sleep(2 ** attempt)
                
            except httpx.RequestError as e:
                last_error = e
                logger.warning(f"Discord request error (attempt {attempt + 1}): {e}")
                await asyncio.sleep(2 ** attempt)
        
        logger.error(
            f"❌ Failed to send alert after {self.max_retries} attempts: "
            f"trade_id={trade_id[:16]}... | rule={tier.value} | error={last_error}"
        )
        return False
    
    async def send_enriched_alert(
        self, 
        alert: EnrichedAlertData,
        tiers: List[AlertTier],
    ) -> bool:
        """Send an enriched bet alert to the appropriate Discord channel(s).
        
        Each trade is sent to exactly the channel(s) determined by the router.
        
        Args:
            alert: The enriched alert data to send.
            tiers: List of tiers (usually 1, but 2 for 20c high-value).
            
        Returns:
            True if sent to at least one webhook successfully.
        """
        if not tiers:
            logger.warning(f"No tiers provided for trade {alert.trade.id[:16]}...")
            return False
        
        results = []
        
        for tier in tiers:
            channels = TIER_TO_CHANNELS.get(tier, [])
            
            for channel in channels:
                webhook_url = self.webhooks.get_channel(channel)
                
                if not webhook_url:
                    logger.warning(
                        f"No webhook configured for channel {channel} (tier={tier.value})"
                    )
                    continue
                
                embed = self._format_embed(alert, tier)
                success = await self._send_to_webhook(
                    webhook_url=webhook_url,
                    embed=embed,
                    trade_id=alert.trade.id,
                    tier=tier,
                    channel=channel,
                )
                results.append(success)
        
        return any(results) if results else False
    
    async def send_status(self, message: str) -> bool:
        """Send a simple status message to the status webhook.
        
        Args:
            message: The status message.
            
        Returns:
            True if sent successfully.
        """
        if not self.status_webhook:
            logger.warning("No status webhook configured")
            return False
        
        if self.dry_run:
            logger.info(f"[DRY RUN] Would send status: {message}")
            return True
        
        payload = {"content": message}
        
        try:
            client = await self._get_client()
            response = await client.post(self.status_webhook, json=payload)
            return response.status_code == 204
        except Exception as e:
            logger.error(f"Failed to send status message: {e}")
            return False


# Backwards compatibility alias
DiscordNotifier = TieredDiscordNotifier
