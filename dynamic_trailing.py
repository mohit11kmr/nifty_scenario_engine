#!/usr/bin/env python3
"""
dynamic_trailing.py — ATR-Based Dynamic Profit Trailing Engine
Adopted from: /home/mohit/Desktop/nifty-research/dynamic_trailing.py

Rule: A WINNING TRADE MUST NEVER TURN INTO A LOSS!

3-Tier Trailing System:
  Tier 1: Initial risk management (Chandelier Exit at 2.5x ATR)
  Tier 2: At 1:1 RRR → Lock 50% profit
  Tier 3: At 1:2 RRR → Lock 150% profit (let winners run)
"""

from typing import Dict


def compute_trailing_stop(entry_price: float,
                          current_price: float,
                          initial_sl: float,
                          option_type: str = "CE",
                          atr_pct: float = 0.5) -> Dict:
    """
    Compute dynamic trailing stop-loss for an open option position.

    Args:
        entry_price: Option premium when trade was entered (₹)
        current_price: Current option premium (₹)
        initial_sl: Initial stop-loss premium (₹)
        option_type: "CE" (call) or "PE" (put)
        atr_pct: ATR as % of entry price (default 0.5% = 0.005)

    Returns:
        Dict with new_sl, tier, rrr, unrealized_pnl, action
    """
    if entry_price <= 0 or current_price <= 0:
        return {
            "new_sl": initial_sl, "tier": "TIER_0_INVALID",
            "rrr": 0, "unrealized_pts": 0, "action": "CHECK_PRICES"
        }

    atr            = entry_price * (atr_pct / 100.0)
    atr_multiplier = 2.5
    atr_stop_dist  = atr * atr_multiplier

    initial_risk   = abs(entry_price - initial_sl)
    current_gain   = current_price - entry_price

    if initial_risk <= 0:
        initial_risk = entry_price * 0.30  # 30% default

    rrr = current_gain / initial_risk

    # Chandelier Exit (ATR-based)
    chandelier_sl = entry_price + (current_gain - atr_stop_dist) if current_gain > 0 else initial_sl

    # ── 3-Tier Profit Lock System ────────────────────────────────────────────
    if rrr >= 2.0:
        # Tier 3: Lock 150% of initial risk as profit
        locked_sl = entry_price + (initial_risk * 1.5)
        tier      = "TIER_3_LOCK_150_PCT"
        action    = "🏆 OUTSTANDING! Trail aggressively — 1.5x profit locked"
    elif rrr >= 1.0:
        # Tier 2: Lock breakeven + 50% profit
        locked_sl = entry_price + (initial_risk * 0.5)
        tier      = "TIER_2_LOCK_50_PCT"
        action    = "✅ Move SL above entry — profit locked, risk-free trade!"
    elif rrr >= 0.5:
        # Tier 1.5: Move to breakeven
        locked_sl = entry_price
        tier      = "TIER_1_5_BREAKEVEN"
        action    = "↗️ Move SL to entry price — protect capital"
    else:
        # Tier 1: Initial risk, use Chandelier
        locked_sl = max(initial_sl, chandelier_sl)
        tier      = "TIER_1_INITIAL"
        action    = "⏳ Hold — trade needs more room to develop"

    # Ensure SL never moves down (only trail upward)
    effective_sl = max(locked_sl, initial_sl)
    effective_sl = max(0.05, effective_sl)  # min 5 paise

    # Should we exit?
    should_exit = current_price <= effective_sl
    exit_reason = "TRAILING_SL_HIT" if should_exit else None

    return {
        "entry_price":      entry_price,
        "current_price":    current_price,
        "initial_sl":       initial_sl,
        "new_sl":           round(effective_sl, 2),
        "chandelier_sl":    round(chandelier_sl, 2),
        "tier":             tier,
        "rrr":              round(rrr, 3),
        "unrealized_pts":   round(current_gain, 2),
        "unrealized_pct":   round(current_gain / entry_price * 100, 1),
        "should_exit":      should_exit,
        "exit_reason":      exit_reason,
        "action":           action,
        "rule":             "A WINNING TRADE MUST NEVER TURN INTO A LOSS!",
    }


class DynamicTrailingManager:
    """
    Manages trailing stops for all open paper trades.
    """

    def __init__(self, atr_pct: float = 0.5):
        self.atr_pct = atr_pct

    def check_trade(self, trade: dict, current_premium: float) -> Dict:
        """
        Check and update trailing stop for a single open trade.

        Args:
            trade: dict with entry_px, sl_px, opt_type, target_px
            current_premium: Current market premium for this option

        Returns:
            Updated trailing stop analysis
        """
        result = compute_trailing_stop(
            entry_price   = float(trade.get("entry_px", 0)),
            current_price = current_premium,
            initial_sl    = float(trade.get("sl_px", 0)),
            option_type   = trade.get("opt_type", "CE"),
            atr_pct       = self.atr_pct,
        )

        # Also check if target hit
        target = float(trade.get("target_px", float("inf")))
        if current_premium >= target:
            result["should_exit"]  = True
            result["exit_reason"]  = "TARGET_HIT"
            result["action"]       = "🎯 TARGET HIT — Take profit!"

        return result


if __name__ == "__main__":
    print("=== Dynamic Trailing Stop Test ===\n")

    # Test 1: Early stage (Tier 1)
    t1 = compute_trailing_stop(entry_price=150, current_price=165,
                               initial_sl=105, option_type="CE")
    print(f"Test 1 — RRR {t1['rrr']:.2f} | Tier: {t1['tier']}")
    print(f"  New SL: ₹{t1['new_sl']} | Action: {t1['action']}\n")

    # Test 2: Breakeven zone (Tier 1.5)
    t2 = compute_trailing_stop(entry_price=150, current_price=180,
                               initial_sl=105, option_type="CE")
    print(f"Test 2 — RRR {t2['rrr']:.2f} | Tier: {t2['tier']}")
    print(f"  New SL: ₹{t2['new_sl']} | Action: {t2['action']}\n")

    # Test 3: 1:1 RRR hit (Tier 2)
    t3 = compute_trailing_stop(entry_price=150, current_price=195,
                               initial_sl=105, option_type="CE")
    print(f"Test 3 — RRR {t3['rrr']:.2f} | Tier: {t3['tier']}")
    print(f"  New SL: ₹{t3['new_sl']} | Action: {t3['action']}\n")

    # Test 4: 2:1 RRR (Tier 3 — outstanding!)
    t4 = compute_trailing_stop(entry_price=150, current_price=240,
                               initial_sl=105, option_type="CE")
    print(f"Test 4 — RRR {t4['rrr']:.2f} | Tier: {t4['tier']}")
    print(f"  New SL: ₹{t4['new_sl']} | Action: {t4['action']}")
