"""Bet filtering logic for base criteria."""

import logging
from typing import Optional

from ..models import Trade, UserInfo, EnrichedTrade

logger = logging.getLogger(__name__)


class BaseBetFilter:
    """Filter bets based on base criteria only.
    
    This filter checks mandatory requirements that ALL trades must pass:
    - Trade type: BUY only
    - Price: < max_price (default 0.70)
    - Bet amount: > min_bet_usd (default $999)
    
    Tier-specific routing is handled by the TierRouter.
    """
    
    def __init__(
        self,
        min_bet_usd: float = 999.0,
        max_price: float = 0.70,
    ):
        """Initialize the filter.
        
        Args:
            min_bet_usd: Minimum bet amount in USD (exclusive).
            max_price: Maximum price per share (exclusive).
        """
        self.min_bet_usd = min_bet_usd
        self.max_price = max_price
    
    def passes_trade_type(self, trade: EnrichedTrade) -> bool:
        """Check if trade is a BUY.
        
        Args:
            trade: The enriched trade to check.
            
        Returns:
            True if trade is a BUY.
        """
        is_buy = trade.side.upper() == "BUY"
        
        if not is_buy:
            logger.debug(f"Trade rejected: side={trade.side} (not BUY)")
        
        return is_buy
    
    def passes_bet_threshold(self, trade: EnrichedTrade) -> bool:
        """Check if trade amount exceeds the minimum threshold.
        
        Args:
            trade: The enriched trade to check.
            
        Returns:
            True if bet_usd > min_bet_usd.
        """
        bet_amount = trade.bet_usd
        passes = bet_amount > self.min_bet_usd
        
        if not passes:
            logger.debug(
                f"Trade rejected: bet ${bet_amount:.2f} <= ${self.min_bet_usd}"
            )
        
        return passes
    
    def passes_price_threshold(self, trade: EnrichedTrade) -> bool:
        """Check if trade price is below the maximum threshold.
        
        Args:
            trade: The enriched trade to check.
            
        Returns:
            True if price < max_price.
        """
        passes = trade.price < self.max_price
        
        if not passes:
            logger.debug(
                f"Trade rejected: price ${trade.price:.2f} >= ${self.max_price}"
            )
        
        return passes
    
    def passes_base_criteria(self, trade: EnrichedTrade) -> bool:
        """Check if a trade passes all base criteria.
        
        Base criteria:
        - Trade type = BUY
        - Price < max_price
        - Bet > min_bet_usd
        
        Args:
            trade: The enriched trade to evaluate.
            
        Returns:
            True if all base conditions are met.
        """
        if not self.passes_trade_type(trade):
            return False
        
        if not self.passes_price_threshold(trade):
            return False
        
        if not self.passes_bet_threshold(trade):
            return False
        
        return True
    
    def describe_criteria(self) -> str:
        """Get a human-readable description of the filter criteria."""
        return (
            f"BUY trades only, "
            f"Bet > ${self.min_bet_usd:.0f}, "
            f"Price < ${self.max_price:.2f}"
        )


# Legacy compatibility
class EnrichedBetFilter(BaseBetFilter):
    """Backwards-compatible filter class."""
    
    def __init__(
        self,
        min_bet_usd: float = 999.0,
        max_user_bets: int = 20,
        max_price: float = 0.70,
    ):
        super().__init__(min_bet_usd=min_bet_usd, max_price=max_price)
        self.max_user_bets = max_user_bets
    
    def passes_user_bet_count(self, trade_count: int) -> bool:
        """Check if user's bet count is within threshold.
        
        Note: This is now handled by TierRouter, kept for compatibility.
        """
        return trade_count <= self.max_user_bets


class BetFilter:
    """Legacy filter for Trade objects."""
    
    def __init__(
        self,
        min_bet_usd: float = 999.0,
        max_user_bets: int = 20,
    ):
        self.min_bet_usd = min_bet_usd
        self.max_user_bets = max_user_bets
    
    def passes_bet_threshold(self, trade: Trade) -> bool:
        bet_amount = trade.bet_usd
        return bet_amount > self.min_bet_usd
    
    def passes_user_bet_count(self, user: UserInfo) -> bool:
        return user.trade_count <= self.max_user_bets
    
    def should_alert(self, trade: Trade, user: Optional[UserInfo] = None) -> bool:
        if not self.passes_bet_threshold(trade):
            return False
        if user is None:
            return False
        if not self.passes_user_bet_count(user):
            return False
        return True
    
    def describe_criteria(self) -> str:
        return (
            f"Bet amount > ${self.min_bet_usd:.2f} USD AND "
            f"User lifetime bets ≤ {self.max_user_bets}"
        )


def validate_trade_data(trade: Trade) -> tuple[bool, Optional[str]]:
    """Validate that a trade has all required data."""
    if not trade.id:
        return False, "Missing trade ID"
    if not trade.taker:
        return False, "Missing taker address"
    if trade.size <= 0:
        return False, f"Invalid trade size: {trade.size}"
    if trade.price < 0 or trade.price > 1:
        return False, f"Invalid trade price: {trade.price}"
    return True, None


def validate_user_data(user: UserInfo) -> tuple[bool, Optional[str]]:
    """Validate that user data is complete."""
    if not user.address:
        return False, "Missing user address"
    if user.trade_count < 0:
        return False, f"Invalid trade count: {user.trade_count}"
    return True, None
