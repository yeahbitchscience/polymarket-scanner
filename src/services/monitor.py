"""Main monitoring service that orchestrates the polling loop."""

import asyncio
import logging
from datetime import datetime
from typing import Any, Optional, List

from ..api import DataAPIClient, GammaAPIClient
from ..config import Config
from ..models import EnrichedTrade, EnrichedAlertData
from .cache import Cache, ProcessedTradesCache
from .discord import TieredDiscordNotifier
from .filter import BaseBetFilter
from .market_filter import MarketCategoryFilter
from .routing import TierRouter, AlertTier

logger = logging.getLogger(__name__)


class PolymarketMonitor:
    """Main monitoring service for Polymarket bets.
    
    Orchestrates:
    - Polling for new trades
    - Base filtering (BUY, price < 0.70, bet > $999)
    - Tiered routing to specific Discord channels
    - Optimized user lookup (skip when not needed)
    """
    
    def __init__(self, config: Config):
        """Initialize the monitor.
        
        Args:
            config: Application configuration.
        """
        self.config = config
        
        # API clients
        self.data_api = DataAPIClient(
            base_url=config.data_api_base_url,
            requests_per_second=config.requests_per_second,
        )
        self.gamma_api = GammaAPIClient(
            base_url=config.gamma_api_base_url,
            requests_per_second=config.requests_per_second,
        )
        
        # Base filter (BUY, price < 0.70, bet > $999)
        self.filter = BaseBetFilter(
            min_bet_usd=config.min_bet_usd,
            max_price=config.max_price,
        )
        
        # Tier router
        self.router = TierRouter(
            min_bet_usd=config.min_bet_usd,
            max_price=config.max_price,
            tier1_bet_threshold=config.tier1_bet_threshold,
            tier2_mid_bet_threshold=config.tier2_mid_bet_threshold,
            max_user_bets=config.max_user_bets,
            price_threshold_50=config.price_threshold_50,
            price_threshold_20=config.price_threshold_20,
            price_threshold_10=config.price_threshold_10,
        )
        
        # Market category filter (sports, crypto updown)
        self.market_filter = MarketCategoryFilter(
            exclude_sports=config.exclude_sports,
            exclude_crypto_updown=config.exclude_crypto_updown,
        )
        
        # Discord notifier
        self.notifier = TieredDiscordNotifier(
            webhooks=config.webhooks,
            router=self.router,
            status_webhook=config.discord_webhook_url,
            dry_run=config.dry_run,
        )
        
        # Caches
        self.processed_trades = ProcessedTradesCache(
            max_size=10000,
            ttl_hours=24,
        )
        self.user_trade_count_cache: Cache[int] = Cache(
            ttl_seconds=config.cache_ttl_seconds,
        )
        self.user_first_activity_cache: Cache[Optional[datetime]] = Cache(
            ttl_seconds=config.cache_ttl_seconds,
        )
        
        # State
        self._running = False
        self._stats = {
            "trades_seen": 0,
            "trades_filtered": 0,
            "markets_excluded": 0,
            "sports_excluded": 0,
            "crypto_updown_excluded": 0,
            "alerts_sent": 0,
            "user_lookups": 0,
            "user_lookups_skipped": 0,
            "errors": 0,
        }
    
    async def start(self) -> None:
        """Start the monitoring loop."""
        logger.info("Starting Polymarket Monitor")
        logger.info(f"Base filter: {self.filter.describe_criteria()}")
        logger.info(f"Market filter: {self.market_filter.describe_criteria()}")
        logger.info(f"Tier 1 threshold: bet > ${self.config.tier1_bet_threshold}")
        logger.info(f"Tier 2 user limit: ≤ {self.config.max_user_bets} bets")
        logger.info(f"Poll interval: {self.config.poll_interval_seconds}s")
        logger.info(f"Dry run: {self.config.dry_run}")
        
        self._running = True
        
        # Send startup notification
        await self.notifier.send_status(
            f"🚀 Polymarket Monitor started\n"
            f"Base filter: {self.filter.describe_criteria()}\n"
            f"Market filter: {self.market_filter.describe_criteria()}\n"
            f"Tier 1: bet > ${self.config.tier1_bet_threshold:,.0f}\n"
            f"Tier 2: user bets ≤ {self.config.max_user_bets}"
        )
        
        try:
            while self._running:
                try:
                    await self._poll_cycle()
                except Exception as e:
                    self._stats["errors"] += 1
                    logger.error(f"Error in poll cycle: {e}", exc_info=True)
                
                await asyncio.sleep(self.config.poll_interval_seconds)
                
        except asyncio.CancelledError:
            logger.info("Monitor stopped by cancellation")
        finally:
            await self.stop()
    
    async def stop(self) -> None:
        """Stop the monitoring loop and cleanup."""
        self._running = False
        logger.info("Stopping Polymarket Monitor")
        
        # Close API clients
        await self.data_api.close()
        await self.gamma_api.close()
        await self.notifier.close()
        
        # Log final stats
        logger.info(
            f"Final stats: "
            f"trades_seen={self._stats['trades_seen']}, "
            f"alerts_sent={self._stats['alerts_sent']}, "
            f"markets_excluded={self._stats['markets_excluded']} "
            f"(sports={self._stats['sports_excluded']}, crypto={self._stats['crypto_updown_excluded']}), "
            f"user_lookups={self._stats['user_lookups']}, "
            f"errors={self._stats['errors']}"
        )
    
    async def _poll_cycle(self) -> None:
        """Execute a single polling cycle."""
        logger.debug("Starting poll cycle")
        
        # Fetch recent BUY trades with server-side filtering
        trades_data = await self.data_api.get_recent_trades(
            limit=self.config.trades_per_fetch,
            min_bet_usd=self.config.min_bet_usd,
            side="BUY",
        )
        
        if not trades_data:
            logger.debug("No trades returned from API")
            return
        
        logger.debug(f"Fetched {len(trades_data)} BUY trades (>${self.config.min_bet_usd})")
        
        for trade_data in trades_data:
            await self._process_trade(trade_data)
    
    async def _process_trade(self, trade_data: dict[str, Any]) -> None:
        """Process a single trade through the routing pipeline.
        
        Pipeline:
        1. Parse trade data
        2. Check deduplication
        3. Apply base filter (BUY, price, bet amount)
        4. Determine if user lookup is needed
        5. Route to appropriate tier
        6. Send alert
        
        Args:
            trade_data: Raw trade data from API.
        """
        try:
            # Parse the enriched trade
            trade = EnrichedTrade.from_api_response(trade_data)
            self._stats["trades_seen"] += 1
            
            # Basic validation
            if not trade.id or not trade.proxy_wallet:
                logger.debug("Invalid trade data: missing id or wallet")
                return
            
            # Check for duplicate
            if self.processed_trades.is_processed(trade.id):
                return
            
            # Apply base filter
            if not self.filter.passes_base_criteria(trade):
                self._stats["trades_filtered"] += 1
                return
            
            # Apply market category filter (sports, crypto updown)
            excluded, reason = self.market_filter.should_exclude(trade.event_slug)
            if excluded:
                self._stats["markets_excluded"] += 1
                if reason == "sports":
                    self._stats["sports_excluded"] += 1
                    logger.debug(f"Excluded sports market: {trade.event_slug[:50]}")
                elif reason == "crypto_updown":
                    self._stats["crypto_updown_excluded"] += 1
                    logger.debug(f"Excluded crypto updown market: {trade.event_slug[:50]}")
                return
            
            # Log potential match
            logger.info(
                f"🔍 Potential match: ${trade.bet_usd:.2f} at ${trade.price:.2f} "
                f"by {trade.display_name} on '{trade.title[:40]}...'"
            )

            
            # Determine if user lookup is needed for ROUTING
            needs_user_for_routing = self.router.requires_user_lookup(trade.price, trade.bet_usd)
            
            # Always fetch user data for DISPLAY purposes
            # (account age and lifetime bets should show in all alerts)
            user_bet_count = await self._get_user_trade_count(trade.proxy_wallet)
            first_activity = await self._get_user_first_activity(trade.proxy_wallet)
            self._stats["user_lookups"] += 1
            
            logger.debug(
                f"User lookup: {trade.display_name} has {user_bet_count} bets"
            )
            
            # Route to tier
            tiers = self.router.determine_tier(
                price=trade.price,
                bet_usd=trade.bet_usd,
                user_bet_count=user_bet_count,
            )
            
            if not tiers:
                # Doesn't match any tier
                self._stats["trades_filtered"] += 1
                self.processed_trades.mark_processed(trade.id)
                logger.info(
                    f"❌ No tier match: ${trade.bet_usd:.2f} at ${trade.price:.2f}, "
                    f"user_bets={user_bet_count}"
                )
                return
            
            # Create alert data
            alert = EnrichedAlertData(
                trade=trade,
                trade_count=user_bet_count or 0,
                first_activity=first_activity,
            )
            
            # Log routing decision
            tier_names = [t.value for t in tiers]
            channels = self.router.get_channels_for_tiers(tiers)
            logger.info(
                f"📤 Routing alert: ${alert.bet_usd:.2f} at ${alert.trade.price:.2f} "
                f"→ {tier_names} → channels {channels}"
            )
            
            # Send notification
            success = await self.notifier.send_enriched_alert(alert, tiers)
            
            if success:
                self._stats["alerts_sent"] += 1
                logger.info(
                    f"✅ Alert sent: trade_id={trade.id[:16]}... | "
                    f"rules={tier_names} | channels={channels}"
                )
            else:
                logger.error(
                    f"❌ Failed to send alert: trade_id={trade.id[:16]}... | "
                    f"rules={tier_names}"
                )
            
            # Mark as processed regardless of send success
            self.processed_trades.mark_processed(trade.id)
            
        except Exception as e:
            self._stats["errors"] += 1
            logger.error(f"Error processing trade: {e}", exc_info=True)
    
    async def _get_user_trade_count(self, address: str) -> int:
        """Get user trade count, using cache when available.
        
        Args:
            address: User wallet address.
            
        Returns:
            Number of markets the user has traded.
        """
        # Check cache first
        cached = self.user_trade_count_cache.get(address)
        if cached is not None:
            logger.debug(f"Trade count from cache for {address[:10]}...: {cached}")
            return cached
        
        try:
            trade_count = await self.data_api.get_user_trade_count(address)
            logger.debug(f"Trade count from API for {address[:10]}...: {trade_count}")
            self.user_trade_count_cache.set(address, trade_count)
            return trade_count
        except Exception as e:
            logger.error(f"Error fetching trade count for {address}: {e}")
            return 0
    
    async def _get_user_first_activity(self, address: str) -> Optional[datetime]:
        """Get user's first activity timestamp, using cache when available.
        
        Args:
            address: User wallet address.
            
        Returns:
            Datetime of first activity or None.
        """
        # Check cache first
        cached = self.user_first_activity_cache.get(address)
        if cached is not None:
            return cached
        
        try:
            first_activity = await self.data_api.get_user_first_activity(address)
            self.user_first_activity_cache.set(address, first_activity)
            return first_activity
        except Exception as e:
            logger.error(f"Error fetching first activity for {address}: {e}")
            return None
    
    @property
    def stats(self) -> dict[str, int]:
        """Get current monitoring statistics."""
        return self._stats.copy()
    
    @property
    def is_running(self) -> bool:
        """Check if the monitor is currently running."""
        return self._running
