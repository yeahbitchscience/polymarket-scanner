"""Tiered routing engine for alert classification and webhook selection."""

import logging
from enum import Enum
from typing import Optional, List, Tuple

logger = logging.getLogger(__name__)


class AlertTier(Enum):
    """All possible alert tiers with their rule labels.
    
    Tier 1 (High-Value): No user history check required
    Tier 2 (Low-Activity): Requires user_bet_count ≤ 20
    """
    
    # Tier 1: High-Value Bets (bet > $9,999)
    HIGHVAL_70C = "HIGHVAL_70C"      # Channel 1: price < 0.70
    HIGHVAL_50C = "HIGHVAL_50C"      # Channel 2: price < 0.50
    HIGHVAL_20C_A = "HIGHVAL_20C_A"  # Channel 3: price < 0.20
    HIGHVAL_20C_B = "HIGHVAL_20C_B"  # Channel 4: price < 0.20 (duplicate)
    HIGHVAL_10C = "HIGHVAL_10C"      # Channel 5: price < 0.10
    
    # Tier 2: Low-Activity Wallets (user bets ≤ 20)
    LOW_ACT_20C_1K = "LOW_ACT_20C_1K"    # Channel 6: price < 0.20, bet > $999
    LOW_ACT_10C_1K = "LOW_ACT_10C_1K"    # Channel 7: price < 0.10, bet > $999
    LOW_ACT_20C_5K = "LOW_ACT_20C_5K"    # Channel 8: price < 0.20, bet > $4,999
    LOW_ACT_20C_10K = "LOW_ACT_20C_10K"  # Channel 9: price < 0.20, bet > $9,999
    LOW_ACT_10C_10K = "LOW_ACT_10C_10K"  # Channel 10: price < 0.10, bet > $9,999


# Mapping from tier to channel number(s)
TIER_TO_CHANNELS: dict[AlertTier, List[int]] = {
    # Tier 1
    AlertTier.HIGHVAL_70C: [1],
    AlertTier.HIGHVAL_50C: [2],
    AlertTier.HIGHVAL_20C_A: [3],
    AlertTier.HIGHVAL_20C_B: [4],
    AlertTier.HIGHVAL_10C: [5],
    # Tier 2
    AlertTier.LOW_ACT_20C_1K: [6],
    AlertTier.LOW_ACT_10C_1K: [7],
    AlertTier.LOW_ACT_20C_5K: [8],
    AlertTier.LOW_ACT_20C_10K: [9],
    AlertTier.LOW_ACT_10C_10K: [10],
}


class TierRouter:
    """Routes trades to the single most specific tier.
    
    Decision logic:
    1. Check base criteria (price < 0.70, bet > $999)
    2. If bet > $9,999 → Tier 1 (no user history needed)
    3. Else if user_bet_count ≤ 20 → Tier 2
    4. Within each tier, select the MOST SPECIFIC rule (lowest price wins)
    """
    
    def __init__(
        self,
        min_bet_usd: float = 999.0,
        max_price: float = 0.70,
        tier1_bet_threshold: float = 9999.0,
        tier2_mid_bet_threshold: float = 4999.0,
        max_user_bets: int = 20,
        price_threshold_50: float = 0.50,
        price_threshold_20: float = 0.20,
        price_threshold_10: float = 0.10,
    ):
        """Initialize the tier router.
        
        Args:
            min_bet_usd: Minimum bet amount (exclusive) for any alert.
            max_price: Maximum price (exclusive) for any alert.
            tier1_bet_threshold: Minimum bet for Tier 1 (exclusive).
            tier2_mid_bet_threshold: Mid-tier bet threshold for Tier 2 (exclusive).
            max_user_bets: Maximum user lifetime bets for Tier 2 (inclusive).
            price_threshold_50: Price threshold for 50c tier.
            price_threshold_20: Price threshold for 20c tier.
            price_threshold_10: Price threshold for 10c tier.
        """
        self.min_bet_usd = min_bet_usd
        self.max_price = max_price
        self.tier1_bet_threshold = tier1_bet_threshold
        self.tier2_mid_bet_threshold = tier2_mid_bet_threshold
        self.max_user_bets = max_user_bets
        self.price_threshold_50 = price_threshold_50
        self.price_threshold_20 = price_threshold_20
        self.price_threshold_10 = price_threshold_10
    
    def passes_base_criteria(self, price: float, bet_usd: float) -> bool:
        """Check if trade passes base filtering criteria.
        
        Args:
            price: Trade price (0-1 range).
            bet_usd: Bet amount in USD.
            
        Returns:
            True if passes base criteria.
        """
        if price >= self.max_price:
            logger.debug(f"Base criteria failed: price {price:.2f} >= {self.max_price}")
            return False
        
        if bet_usd <= self.min_bet_usd:
            logger.debug(f"Base criteria failed: bet ${bet_usd:.2f} <= ${self.min_bet_usd}")
            return False
        
        return True
    
    def requires_user_lookup(self, price: float, bet_usd: float) -> bool:
        """Determine if user lookup is required for routing.
        
        User lookup is NOT required if:
        - bet > $9,999 AND price >= 0.20 (guaranteed Tier 1)
        
        User lookup IS required if:
        - bet <= $9,999 (needs Tier 2 check)
        - bet > $9,999 AND price < 0.20 (could be either tier, but Tier 1 wins)
        
        Args:
            price: Trade price.
            bet_usd: Bet amount in USD.
            
        Returns:
            True if user bet count is needed for routing.
        """
        # Tier 1 high-value bets don't need user lookup
        if bet_usd > self.tier1_bet_threshold:
            return False
        
        # Tier 2 always needs user lookup
        return True
    
    def determine_tier(
        self,
        price: float,
        bet_usd: float,
        user_bet_count: Optional[int] = None,
    ) -> Optional[List[AlertTier]]:
        """Determine which tier(s) a trade belongs to.
        
        Returns the most specific matching tier(s). For the HIGHVAL_20C case,
        returns both A and B channels as specified in requirements.
        
        Args:
            price: Trade price (0-1 range).
            bet_usd: Bet amount in USD.
            user_bet_count: User's lifetime bet count (optional for Tier 1).
            
        Returns:
            List of matching AlertTiers (usually 1, but 2 for 20c high-value),
            or None if trade doesn't qualify.
        """
        # Check base criteria
        if not self.passes_base_criteria(price, bet_usd):
            return None
        
        # Tier 1: High-Value Bets (bet > $9,999)
        if bet_usd > self.tier1_bet_threshold:
            tier = self._determine_tier1(price)
            if tier:
                logger.info(
                    f"Tier 1 match: price=${price:.2f}, bet=${bet_usd:.2f} → {[t.value for t in tier]}"
                )
                return tier
        
        # Tier 2: Low-Activity Wallets (requires user_bet_count)
        if user_bet_count is not None and user_bet_count <= self.max_user_bets:
            tier = self._determine_tier2(price, bet_usd)
            if tier:
                logger.info(
                    f"Tier 2 match: price=${price:.2f}, bet=${bet_usd:.2f}, "
                    f"user_bets={user_bet_count} → {[t.value for t in tier]}"
                )
                return tier
        elif user_bet_count is not None:
            logger.debug(
                f"Tier 2 rejected: user_bets={user_bet_count} > {self.max_user_bets}"
            )
        
        return None
    
    def _determine_tier1(self, price: float) -> Optional[List[AlertTier]]:
        """Determine Tier 1 (High-Value) sub-tier based on price.
        
        Most specific tier wins (lowest price threshold).
        
        Args:
            price: Trade price.
            
        Returns:
            List of AlertTiers or None.
        """
        if price < self.price_threshold_10:
            return [AlertTier.HIGHVAL_10C]
        elif price < self.price_threshold_20:
            # Both channels 3 and 4 fire for 20c high-value
            return [AlertTier.HIGHVAL_20C_A, AlertTier.HIGHVAL_20C_B]
        elif price < self.price_threshold_50:
            return [AlertTier.HIGHVAL_50C]
        else:  # price < 0.70 (already checked in base criteria)
            return [AlertTier.HIGHVAL_70C]
    
    def _determine_tier2(self, price: float, bet_usd: float) -> Optional[List[AlertTier]]:
        """Determine Tier 2 (Low-Activity) sub-tier.
        
        Most specific tier wins (lowest price + highest bet).
        Rules checked in order of specificity:
        1. price < 0.10 AND bet > $9,999 → LOW_ACT_10C_10K
        2. price < 0.20 AND bet > $9,999 → LOW_ACT_20C_10K
        3. price < 0.20 AND bet > $4,999 → LOW_ACT_20C_5K
        4. price < 0.10 AND bet > $999 → LOW_ACT_10C_1K
        5. price < 0.20 AND bet > $999 → LOW_ACT_20C_1K
        
        Args:
            price: Trade price.
            bet_usd: Bet amount in USD.
            
        Returns:
            List with single AlertTier or None.
        """
        # Check in order of specificity (most specific first)
        
        # 10c + 10K (most specific)
        if price < self.price_threshold_10 and bet_usd > self.tier1_bet_threshold:
            return [AlertTier.LOW_ACT_10C_10K]
        
        # 20c + 10K
        if price < self.price_threshold_20 and bet_usd > self.tier1_bet_threshold:
            return [AlertTier.LOW_ACT_20C_10K]
        
        # 20c + 5K
        if price < self.price_threshold_20 and bet_usd > self.tier2_mid_bet_threshold:
            return [AlertTier.LOW_ACT_20C_5K]
        
        # 10c + 1K
        if price < self.price_threshold_10 and bet_usd > self.min_bet_usd:
            return [AlertTier.LOW_ACT_10C_1K]
        
        # 20c + 1K (least specific Tier 2)
        if price < self.price_threshold_20 and bet_usd > self.min_bet_usd:
            return [AlertTier.LOW_ACT_20C_1K]
        
        return None
    
    def get_channels_for_tiers(self, tiers: List[AlertTier]) -> List[int]:
        """Get channel numbers for the given tiers.
        
        Args:
            tiers: List of AlertTiers.
            
        Returns:
            List of channel numbers (1-10).
        """
        channels = []
        for tier in tiers:
            channels.extend(TIER_TO_CHANNELS.get(tier, []))
        return channels
    
    def get_tier_display_info(self, tier: AlertTier) -> Tuple[str, int, str]:
        """Get display information for a tier.
        
        Args:
            tier: The alert tier.
            
        Returns:
            Tuple of (title, color, emoji).
        """
        # Tier 1: High-Value
        if tier in (AlertTier.HIGHVAL_70C, AlertTier.HIGHVAL_50C, 
                    AlertTier.HIGHVAL_20C_A, AlertTier.HIGHVAL_20C_B, 
                    AlertTier.HIGHVAL_10C):
            if tier == AlertTier.HIGHVAL_10C:
                return ("🐋💎 ULTRA HIGH-VALUE ALERT!", 0xFF0000, "🐋💎")
            elif tier in (AlertTier.HIGHVAL_20C_A, AlertTier.HIGHVAL_20C_B):
                return ("🐋🎯 HIGH-VALUE + HIGH CONFIDENCE!", 0xFF4500, "🐋🎯")
            elif tier == AlertTier.HIGHVAL_50C:
                return ("🐋 HIGH-VALUE WHALE ALERT!", 0xFF6600, "🐋")
            else:
                return ("🐋 WHALE ALERT!", 0xFF8C00, "🐋")
        
        # Tier 2: Low-Activity
        if tier == AlertTier.LOW_ACT_10C_10K:
            return ("🔥💎 INSIDER MEGA ALERT!", 0x9400D3, "🔥💎")
        elif tier == AlertTier.LOW_ACT_20C_10K:
            return ("🔥🐋 INSIDER WHALE ALERT!", 0x8B00FF, "🔥🐋")
        elif tier == AlertTier.LOW_ACT_20C_5K:
            return ("🔥🎯 INSIDER HIGH-CONFIDENCE!", 0x9932CC, "🔥🎯")
        elif tier == AlertTier.LOW_ACT_10C_1K:
            return ("💎 LOW-ACTIVITY PRECISION!", 0xBA55D3, "💎")
        else:  # LOW_ACT_20C_1K
            return ("🎯 LOW-ACTIVITY SIGNAL!", 0xDA70D6, "🎯")
