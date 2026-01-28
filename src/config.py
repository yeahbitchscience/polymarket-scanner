"""Configuration management for Polymarket Monitor Bot."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Dict
from dotenv import load_dotenv


@dataclass
class WebhookConfig:
    """Webhook configuration for all 10 alert channels."""
    
    # Tier 1: High-Value Bets (bet > $9,999, no user history check)
    channel_1: Optional[str] = None  # HIGHVAL_70C: price < 0.70
    channel_2: Optional[str] = None  # HIGHVAL_50C: price < 0.50
    channel_3: Optional[str] = None  # HIGHVAL_20C_A: price < 0.20
    channel_4: Optional[str] = None  # HIGHVAL_20C_B: price < 0.20 (duplicate)
    channel_5: Optional[str] = None  # HIGHVAL_10C: price < 0.10
    
    # Tier 2: Low-Activity Wallets (user bets ≤ 20)
    channel_6: Optional[str] = None  # LOW_ACT_20C_1K: price < 0.20, bet > $999
    channel_7: Optional[str] = None  # LOW_ACT_10C_1K: price < 0.10, bet > $999
    channel_8: Optional[str] = None  # LOW_ACT_20C_5K: price < 0.20, bet > $4,999
    channel_9: Optional[str] = None  # LOW_ACT_20C_10K: price < 0.20, bet > $9,999
    channel_10: Optional[str] = None  # LOW_ACT_10C_10K: price < 0.10, bet > $9,999
    
    def get_channel(self, channel_num: int) -> Optional[str]:
        """Get webhook URL for a specific channel number (1-10)."""
        return getattr(self, f"channel_{channel_num}", None)
    
    def has_any_configured(self) -> bool:
        """Check if at least one webhook is configured."""
        return any([
            self.channel_1, self.channel_2, self.channel_3, self.channel_4,
            self.channel_5, self.channel_6, self.channel_7, self.channel_8,
            self.channel_9, self.channel_10
        ])


@dataclass
class Config:
    """Application configuration loaded from environment variables."""
    
    # Discord webhooks (10 channels)
    webhooks: WebhookConfig = field(default_factory=WebhookConfig)
    
    # Legacy webhook for status messages and fallback
    discord_webhook_url: Optional[str] = None
    
    # Base filtering thresholds
    min_bet_usd: float = 999.0  # Base threshold for all alerts
    max_price: float = 0.70  # Maximum price for base filter
    
    # User history threshold (for Tier 2 only)
    max_user_bets: int = 20
    
    # Tier-specific thresholds
    tier1_bet_threshold: float = 9999.0  # Bet threshold for Tier 1 (High-Value)
    tier2_mid_bet_threshold: float = 4999.0  # Mid-tier for Tier 2
    
    # Price thresholds
    price_threshold_50: float = 0.50
    price_threshold_20: float = 0.20
    price_threshold_10: float = 0.10
    
    # Polling
    poll_interval_seconds: int = 5
    trades_per_fetch: int = 500
    cache_ttl_seconds: int = 300
    
    # Logging
    log_level: str = "INFO"
    
    # Mode
    dry_run: bool = False
    
    # API Base URLs
    data_api_base_url: str = "https://data-api.polymarket.com"
    gamma_api_base_url: str = "https://gamma-api.polymarket.com"
    
    # Market category filtering
    exclude_sports: bool = True
    exclude_crypto_updown: bool = True
    
    # Rate limiting
    requests_per_second: float = 10.0
    
    @classmethod
    def from_env(cls, env_file: str | None = None) -> "Config":
        """Load configuration from environment variables.
        
        Args:
            env_file: Optional path to .env file. If None, looks for .env in current dir.
            
        Returns:
            Config instance with loaded values.
            
        Raises:
            ValueError: If no webhooks are configured.
        """
        # Load .env file if it exists
        if env_file:
            load_dotenv(env_file)
        else:
            # Look for .env in the project root
            project_root = Path(__file__).parent.parent
            env_path = project_root / ".env"
            if env_path.exists():
                load_dotenv(env_path)
            else:
                load_dotenv()  # Try default locations
        
        # Load webhook configuration
        webhooks = WebhookConfig(
            channel_1=os.getenv("WEBHOOK_CHANNEL_1"),
            channel_2=os.getenv("WEBHOOK_CHANNEL_2"),
            channel_3=os.getenv("WEBHOOK_CHANNEL_3"),
            channel_4=os.getenv("WEBHOOK_CHANNEL_4"),
            channel_5=os.getenv("WEBHOOK_CHANNEL_5"),
            channel_6=os.getenv("WEBHOOK_CHANNEL_6"),
            channel_7=os.getenv("WEBHOOK_CHANNEL_7"),
            channel_8=os.getenv("WEBHOOK_CHANNEL_8"),
            channel_9=os.getenv("WEBHOOK_CHANNEL_9"),
            channel_10=os.getenv("WEBHOOK_CHANNEL_10"),
        )
        
        # Legacy/fallback webhook
        discord_webhook_url = os.getenv("DISCORD_WEBHOOK_URL")
        
        # Validate at least one webhook is configured
        if not webhooks.has_any_configured() and not discord_webhook_url:
            raise ValueError(
                "At least one webhook must be configured. "
                "Set WEBHOOK_CHANNEL_1 through WEBHOOK_CHANNEL_10 or DISCORD_WEBHOOK_URL."
            )
        
        return cls(
            # Webhooks
            webhooks=webhooks,
            discord_webhook_url=discord_webhook_url,
            
            # Filtering thresholds
            min_bet_usd=float(os.getenv("MIN_BET_USD", "999.0")),
            max_user_bets=int(os.getenv("MAX_USER_BETS", "20")),
            max_price=float(os.getenv("MAX_PRICE", "0.70")),
            
            # Tier thresholds
            tier1_bet_threshold=float(os.getenv("TIER1_BET_THRESHOLD", "9999.0")),
            tier2_mid_bet_threshold=float(os.getenv("TIER2_MID_BET_THRESHOLD", "4999.0")),
            
            # Price thresholds
            price_threshold_50=float(os.getenv("PRICE_THRESHOLD_50", "0.50")),
            price_threshold_20=float(os.getenv("PRICE_THRESHOLD_20", "0.20")),
            price_threshold_10=float(os.getenv("PRICE_THRESHOLD_10", "0.10")),
            
            # Polling
            poll_interval_seconds=int(os.getenv("POLL_INTERVAL_SECONDS", "5")),
            trades_per_fetch=int(os.getenv("TRADES_PER_FETCH", "500")),
            cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "300")),
            
            # Other
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            dry_run=os.getenv("DRY_RUN", "false").lower() in ("true", "1", "yes"),
            
            # Market category filtering
            exclude_sports=os.getenv("EXCLUDE_SPORTS", "true").lower() in ("true", "1", "yes"),
            exclude_crypto_updown=os.getenv("EXCLUDE_CRYPTO_UPDOWN", "true").lower() in ("true", "1", "yes"),
        )


def get_config() -> Config:
    """Get the application configuration.
    
    This is a convenience function that loads config from environment.
    
    Returns:
        Config instance.
    """
    return Config.from_env()
