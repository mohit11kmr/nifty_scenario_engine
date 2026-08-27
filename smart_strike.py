#!/usr/bin/env python3
"""
smart_strike.py — Optimal Option Strike Selector
Adopted from: /home/mohit/Desktop/nifty-research/smart_strike_selector.py

Delta 0.30-0.55 Sweet Spot + OI Liquidity Filter + Black-Scholes pricing
Input: option_chain list from live_data.py
Output: Best strike to buy with full reasoning
"""

import math
from typing import Dict, List, Optional

LOT_SIZE = 50   # Nifty options lot size
R = 0.065       # Risk-free rate (approx RBI repo)


# ── Black-Scholes Greeks ──────────────────────────────────────────────────────
def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_delta(spot: float, strike: float, T: float, sigma: float,
             r: float = R, option_type: str = "CE") -> float:
    """Black-Scholes Delta for CE or PE."""
    if T <= 0 or sigma <= 0 or spot <= 0 or strike <= 0:
        return 0.5 if option_type == "CE" else -0.5
    try:
        d1 = (math.log(spot / strike) + (r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))
        if option_type.upper() in ("CE", "CALL"):
            return round(_norm_cdf(d1), 4)
        else:  # PE
            return round(_norm_cdf(d1) - 1.0, 4)
    except Exception:
        return 0.5 if option_type == "CE" else -0.5


def bs_price(spot: float, strike: float, T: float, sigma: float,
             r: float = R, option_type: str = "CE") -> float:
    """Black-Scholes option price."""
    if T <= 0 or sigma <= 0:
        return max(0.0, spot - strike) if option_type == "CE" else max(0.0, strike - spot)
    try:
        d1 = (math.log(spot / strike) + (r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))
        d2 = d1 - sigma * math.sqrt(T)
        if option_type.upper() in ("CE", "CALL"):
            price = spot * _norm_cdf(d1) - strike * math.exp(-r * T) * _norm_cdf(d2)
        else:
            price = strike * math.exp(-r * T) * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
        return round(max(0.0, price), 2)
    except Exception:
        return 0.0


# ── Smart Strike Selector ─────────────────────────────────────────────────────
class SmartStrikeSelector:
    """
    Selects the statistically optimal option strike to buy.

    Filters:
    1. Delta 0.30 - 0.55 (sweet spot: not too OTM, not too deep ITM)
    2. OI >= min_oi (liquidity check)
    3. Premium <= max_premium_pct % of spot (avoid overpriced options)

    Ranking: composite score = delta_score * oi_score * premium_score
    """

    def __init__(self,
                 delta_min: float = 0.30,
                 delta_max: float = 0.55,
                 min_oi: int = 5000,
                 max_premium_pct: float = 2.0):
        self.delta_min = delta_min
        self.delta_max = delta_max
        self.min_oi = min_oi
        self.max_premium_pct = max_premium_pct

    def select_best_strike(self, spot: float, option_chain: List[Dict],
                           direction: str = "CE") -> Dict:
        """
        Select the best strike from the live option chain.

        Args:
            spot: Current Nifty spot price
            option_chain: List of dicts from live_data.py
                          Each dict has: strike, ce_oi, pe_oi, ce_iv, pe_iv,
                                        ce_ltp, pe_ltp, dte_days
            direction: 'CE' for bullish (call buying), 'PE' for bearish (put buying)

        Returns:
            dict with: strike, delta, premium, oi, iv, score, reason, all_candidates
        """
        direction = direction.upper()
        T = max(1, option_chain[0].get("dte_days", 3) if option_chain else 3) / 365.0

        candidates = []
        for row in option_chain:
            try:
                strike = float(row["strike"])
                if direction == "CE":
                    oi      = int(row.get("ce_oi", 0) or 0)
                    ltp     = float(row.get("ce_ltp", 0) or 0)
                    iv_raw  = float(row.get("ce_iv", 0) or 0)
                else:
                    oi      = int(row.get("pe_oi", 0) or 0)
                    ltp     = float(row.get("pe_ltp", 0) or 0)
                    iv_raw  = float(row.get("pe_iv", 0) or 0)

                # IV: live_data stores as fraction (0.12 = 12%) or already %?
                # If iv_raw > 1: it's already in % → divide by 100
                sigma = iv_raw / 100.0 if iv_raw > 1 else iv_raw
                if sigma <= 0:
                    sigma = 0.15  # default fallback

                delta = bs_delta(spot, strike, T, sigma, option_type=direction)
                delta_abs = abs(delta)

                # Use LTP if available, else BS price
                premium = ltp if ltp > 0.5 else bs_price(spot, strike, T, sigma, option_type=direction)

                candidates.append({
                    "strike":    strike,
                    "delta":     delta_abs,
                    "premium":   premium,
                    "oi":        oi,
                    "iv_pct":    round(sigma * 100, 2),
                    "ltp":       ltp,
                })
            except Exception:
                continue

        if not candidates:
            return self._no_trade(direction, "No valid candidates in chain")

        # ── Apply Filters ─────────────────────────────────────────────────────
        filtered = [
            c for c in candidates
            if self.delta_min <= c["delta"] <= self.delta_max
            and c["oi"] >= self.min_oi
            and c["premium"] > 0
            and c["premium"] <= spot * self.max_premium_pct / 100
        ]

        if not filtered:
            # Relax OI filter
            filtered = [
                c for c in candidates
                if self.delta_min <= c["delta"] <= self.delta_max
                and c["premium"] > 0
            ]

        if not filtered:
            # Pick closest to 0.4 delta (ATM-ish) from all candidates
            filtered = sorted(candidates, key=lambda x: abs(x["delta"] - 0.40))[:3]

        # ── Rank by composite score ───────────────────────────────────────────
        max_oi = max(c["oi"] for c in filtered) or 1

        for c in filtered:
            delta_score   = 1.0 - abs(c["delta"] - 0.42) * 4     # peak at 0.42
            oi_score      = c["oi"] / max_oi                       # relative liquidity
            premium_score = 1.0 - (c["premium"] / (spot * 0.02))  # prefer cheaper
            c["score"] = round(max(0.0, delta_score) * 0.4
                               + oi_score * 0.4
                               + max(0.0, premium_score) * 0.2, 4)

        best = max(filtered, key=lambda x: x["score"])

        reason_parts = [
            f"Delta {best['delta']:.2f} (sweet spot 0.30-0.55)",
            f"OI {best['oi']:,} (liquidity ok)",
            f"Premium ₹{best['premium']:.1f} ({best['premium']/spot*100:.2f}% of spot)",
            f"IV {best['iv_pct']:.1f}%",
        ]

        return {
            "direction":       direction,
            "strike":          int(best["strike"]),
            "delta":           best["delta"],
            "premium":         best["premium"],
            "oi":              best["oi"],
            "iv_pct":          best["iv_pct"],
            "score":           best["score"],
            "reason":          " | ".join(reason_parts),
            "all_candidates":  sorted(filtered, key=lambda x: -x["score"])[:5],
            "status":          "OK",
        }

    def _no_trade(self, direction: str, reason: str) -> Dict:
        return {
            "direction": direction, "strike": None, "delta": None,
            "premium": None, "oi": 0, "score": 0,
            "reason": reason, "status": "NO_TRADE",
        }


# ── Standalone Test ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    import json

    # Sample chain (like what live_data.py returns)
    spot = 24280.0
    chain = []
    for i in range(-8, 9):
        k = round(spot / 50) * 50 + i * 50
        chain.append({
            "strike": k,
            "ce_oi":  max(5000, 200000 - abs(i) * 15000),
            "pe_oi":  max(5000, 180000 - abs(i) * 12000),
            "ce_ltp": max(0.5, 150 - i * 25) if i <= 2 else 0.5,
            "pe_ltp": max(0.5, 150 + i * 25) if i >= -2 else 0.5,
            "ce_iv":  12.0 + abs(i) * 0.5,
            "pe_iv":  12.5 + abs(i) * 0.6,
            "dte_days": 3,
        })

    selector = SmartStrikeSelector()

    print("\n=== SmartStrikeSelector Test ===")
    print(f"Spot: ₹{spot:,.0f}\n")

    ce = selector.select_best_strike(spot, chain, "CE")
    print(f"Best CE Strike : ₹{ce['strike']}")
    print(f"Delta          : {ce['delta']:.3f}")
    print(f"Premium        : ₹{ce['premium']:.1f}")
    print(f"OI             : {ce['oi']:,}")
    print(f"Score          : {ce['score']:.4f}")
    print(f"Reason         : {ce['reason']}")

    print()
    pe = selector.select_best_strike(spot, chain, "PE")
    print(f"Best PE Strike : ₹{pe['strike']}")
    print(f"Delta          : {pe['delta']:.3f}")
    print(f"Premium        : ₹{pe['premium']:.1f}")
    print(f"Reason         : {pe['reason']}")
