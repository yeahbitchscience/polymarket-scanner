"""Market category filtering - excludes sports and crypto updown markets."""

import logging
import re
from typing import Set

logger = logging.getLogger(__name__)


# Sports market prefixes - markets with eventSlug starting with these are sports
SPORTS_PREFIXES: Set[str] = {
    # Major US Sports
    "nba-",      # NBA Basketball
    "nfl-",      # NFL Football
    "nhl-",      # NHL Hockey
    "mlb-",      # MLB Baseball
    "mls-",      # MLS Soccer
    
    # College Sports
    "cbb-",      # College Basketball
    "cfb-",      # College Football
    "ncaa-",     # NCAA general
    
    # Combat Sports
    "mma-",      # Mixed Martial Arts
    "ufc-",      # UFC
    "box-",      # Boxing
    "boxing-",   # Boxing (alternate)
    
    # Individual Sports
    "f1-",       # Formula 1
    "golf-",     # Golf
    "tennis-",   # Tennis
    "pga-",      # PGA Golf
    
    # Soccer/Football
    "soccer-",   # Soccer general
    "epl-",      # English Premier League
    "ucl-",      # UEFA Champions League
    "fifa-",     # FIFA
    "laliga-",   # La Liga
    "serie-a-",  # Serie A
    "bundesliga-",  # Bundesliga
    
    # Other Sports
    "nascar-",   # NASCAR
    "wnba-",     # WNBA
    "atp-",      # ATP Tennis
    "wta-",      # WTA Tennis
}

# Crypto updown market patterns - these are short-term price prediction markets
CRYPTO_UPDOWN_PREFIXES: Set[str] = {
    # Short format (token-updown-)
    "btc-updown-",   # Bitcoin updown
    "eth-updown-",   # Ethereum updown
    "sol-updown-",   # Solana updown
    "xrp-updown-",   # XRP updown
    "bnb-updown-",   # BNB updown
    "doge-updown-",  # Dogecoin updown
    "ada-updown-",   # Cardano updown
    "avax-updown-",  # Avalanche updown
    "matic-updown-", # Polygon updown
    "link-updown-",  # Chainlink updown
    
    # Full name format (tokenname-up-or-down-)
    "bitcoin-up-or-down-",    # Bitcoin (full name)
    "ethereum-up-or-down-",   # Ethereum (full name)
    "solana-up-or-down-",     # Solana (full name)
    "xrp-up-or-down-",        # XRP
    "bnb-up-or-down-",        # BNB
    "dogecoin-up-or-down-",   # Dogecoin
    "cardano-up-or-down-",    # Cardano
    "avalanche-up-or-down-",  # Avalanche
    "polygon-up-or-down-",    # Polygon
    "chainlink-up-or-down-",  # Chainlink
}

# Additional patterns that indicate crypto updown markets
CRYPTO_UPDOWN_PATTERN = re.compile(
    r"^[a-z]+-updown-\d+[mh]-\d+$",  # Matches: token-updown-15m-1234567890
    re.IGNORECASE
)

# Secondary pattern for "up-or-down" format
CRYPTO_UP_OR_DOWN_PATTERN = re.compile(
    r"^[a-z]+-up-or-down-",  # Matches: bitcoin-up-or-down-*
    re.IGNORECASE
)


class MarketCategoryFilter:
    """Filter markets by category (sports, crypto updown, etc.).
    
    This filter uses eventSlug prefixes to identify market categories
    without making additional API calls.
    """
    
    def __init__(
        self,
        exclude_sports: bool = True,
        exclude_crypto_updown: bool = True,
        additional_sports_prefixes: Set[str] | None = None,
        additional_crypto_prefixes: Set[str] | None = None,
    ):
        """Initialize the market category filter.
        
        Args:
            exclude_sports: If True, filter out sports markets.
            exclude_crypto_updown: If True, filter out crypto updown markets.
            additional_sports_prefixes: Extra prefixes to treat as sports.
            additional_crypto_prefixes: Extra prefixes to treat as crypto updown.
        """
        self.exclude_sports = exclude_sports
        self.exclude_crypto_updown = exclude_crypto_updown
        
        # Build prefix sets
        self.sports_prefixes = SPORTS_PREFIXES.copy()
        if additional_sports_prefixes:
            self.sports_prefixes.update(additional_sports_prefixes)
        
        self.crypto_prefixes = CRYPTO_UPDOWN_PREFIXES.copy()
        if additional_crypto_prefixes:
            self.crypto_prefixes.update(additional_crypto_prefixes)
    
    def is_sports_market(self, event_slug: str) -> bool:
        """Check if a market is sports-related.
        
        Args:
            event_slug: The event slug from trade data.
            
        Returns:
            True if this is a sports market.
        """
        if not event_slug:
            return False
        
        slug_lower = event_slug.lower()
        return any(slug_lower.startswith(prefix) for prefix in self.sports_prefixes)
    
    def is_crypto_updown_market(self, event_slug: str) -> bool:
        """Check if a market is a crypto updown (short-term price prediction).
        
        Args:
            event_slug: The event slug from trade data.
            
        Returns:
            True if this is a crypto updown market.
        """
        if not event_slug:
            return False
        
        slug_lower = event_slug.lower()
        
        # Check known prefixes (both "btc-updown-" and "bitcoin-up-or-down-" formats)
        if any(slug_lower.startswith(prefix) for prefix in self.crypto_prefixes):
            return True
        
        # Check pattern for any crypto updown format (token-updown-15m-1234567890)
        if CRYPTO_UPDOWN_PATTERN.match(slug_lower):
            return True
        
        # Check secondary pattern for "up-or-down" format (bitcoin-up-or-down-*)
        if CRYPTO_UP_OR_DOWN_PATTERN.match(slug_lower):
            return True
        
        return False
    
    def should_exclude(self, event_slug: str) -> tuple[bool, str]:
        """Check if a market should be excluded based on category.
        
        Args:
            event_slug: The event slug from trade data.
            
        Returns:
            Tuple of (should_exclude, reason).
        """
        if self.exclude_sports and self.is_sports_market(event_slug):
            return True, "sports"
        
        if self.exclude_crypto_updown and self.is_crypto_updown_market(event_slug):
            return True, "crypto_updown"
        
        return False, ""
    
    def passes_filter(self, event_slug: str) -> bool:
        """Check if a market passes the category filter.
        
        Args:
            event_slug: The event slug from trade data.
            
        Returns:
            True if the market should be processed (not excluded).
        """
        excluded, reason = self.should_exclude(event_slug)
        
        if excluded:
            logger.debug(f"Market excluded ({reason}): {event_slug[:50]}")
            return False
        
        return True
    
    def describe_criteria(self) -> str:
        """Get a human-readable description of the filter criteria."""
        exclusions = []
        if self.exclude_sports:
            exclusions.append("sports")
        if self.exclude_crypto_updown:
            exclusions.append("crypto updown")
        
        if exclusions:
            return f"Excluding: {', '.join(exclusions)}"
        return "No category exclusions"


# Convenience function for simple use
def is_excluded_market(
    event_slug: str,
    exclude_sports: bool = True,
    exclude_crypto_updown: bool = True,
) -> bool:
    """Quick check if a market should be excluded.
    
    Args:
        event_slug: The event slug from trade data.
        exclude_sports: Whether to exclude sports markets.
        exclude_crypto_updown: Whether to exclude crypto updown markets.
        
    Returns:
        True if the market should be excluded.
    """
    if not event_slug:
        return False
    
    slug_lower = event_slug.lower()
    
    # Check sports
    if exclude_sports:
        if any(slug_lower.startswith(prefix) for prefix in SPORTS_PREFIXES):
            return True
    
    # Check crypto updown
    if exclude_crypto_updown:
        if any(slug_lower.startswith(prefix) for prefix in CRYPTO_UPDOWN_PREFIXES):
            return True
        if CRYPTO_UPDOWN_PATTERN.match(slug_lower):
            return True
        if CRYPTO_UP_OR_DOWN_PATTERN.match(slug_lower):
            return True
    
    return False
