#!/usr/bin/env python3
"""
mtf_alignment.py — Multi-Timeframe Trend Alignment Engine
Adopted from: /home/mohit/Desktop/nifty-research/mtf_alignment.py

4 Timeframe alignment check:
  5m_micro / 15m_swing / 1h_structural / daily_macro

Works with nifty_scenario_engine's MarketDataSnapshot directly.
No CSV files needed — uses historical_iv_252d + EMA + spot.
"""

import numpy as np
import pandas as pd
from typing import Dict


def _trend_from_series(values: list, window: int) -> str:
    """Compute trend from last N values: BULLISH/BEARISH/NEUTRAL."""
    if len(values) < window + 2:
        return "NEUTRAL"
    arr   = np.array(values[-window - 2:], dtype=float)
    slope = (arr[-1] - arr[0]) / max(len(arr) - 1, 1)
    ema   = pd.Series(arr).ewm(span=max(2, window // 2), adjust=False).mean().iloc[-1]
    above = arr[-1] > ema

    if slope > 0.001 * arr[-1] / 100 and above:
        return "BULLISH"
    elif slope < -0.001 * arr[-1] / 100 and not above:
        return "BEARISH"
    return "NEUTRAL"


class MTFAlignment:
    """
    Multi-Timeframe Trend Alignment.

    Uses MarketDataSnapshot fields:
      - historical_iv_252d: proxy for price history (vol regime)
      - ema_short / ema_long: actual EMA values
      - spot_price: current spot
      - india_vix: current VIX

    Timeframe proxies (using vol history as momentum proxy):
      micro  (5m)   → last 3 bars of hist_iv
      swing  (15m)  → last 7 bars
      structural(1h)→ last 21 bars
      macro (daily) → ema_short vs ema_long + spot position
    """

    def compute(self, snapshot) -> Dict:
        """
        Args:
            snapshot: MarketDataSnapshot object

        Returns dict with:
            micro_trend, swing_trend, structural_trend, macro_trend
            aligned: bool
            alignment_score: 0-100
            bullish_count: int (0-4)
            recommendation: str
        """
        spot      = snapshot.spot_price
        ema_s     = snapshot.ema_short
        ema_l     = snapshot.ema_long
        vix       = snapshot.india_vix
        hist_iv   = list(snapshot.historical_iv_252d or [])

        # ── Macro Trend (Daily) — EMA crossover ────────────────────────────
        if ema_s > 0 and ema_l > 0:
            if ema_s > ema_l and spot > ema_s:
                macro = "BULLISH"
            elif ema_s < ema_l and spot < ema_s:
                macro = "BEARISH"
            else:
                macro = "NEUTRAL"
        else:
            macro = "NEUTRAL"

        # ── Structural Trend (1H) — 21-bar hist_iv slope ───────────────────
        if len(hist_iv) >= 25:
            # Declining IV in trend = volatility compression = trending
            iv_21   = hist_iv[-21:]
            iv_slope= (iv_21[-1] - iv_21[0]) / max(len(iv_21) - 1, 1)
            # If VIX low + EMA bullish → structural bullish
            vix_low = vix < 15
            if vix_low and macro == "BULLISH":
                structural = "BULLISH"
            elif vix > 20 and macro == "BEARISH":
                structural = "BEARISH"
            elif iv_slope < 0 and macro != "NEUTRAL":
                structural = macro  # compression supports existing trend
            else:
                structural = "NEUTRAL"
        else:
            structural = macro  # fallback

        # ── Swing Trend (15m) — 7-bar IV slope ─────────────────────────────
        if len(hist_iv) >= 10:
            iv_7 = hist_iv[-7:]
            slope= (iv_7[-1] - iv_7[0]) / max(len(iv_7) - 1, 1)
            spot_vs_ema = spot > ema_s if ema_s > 0 else True
            if slope <= 0 and spot_vs_ema:
                swing = "BULLISH"
            elif slope > 0.5 and not spot_vs_ema:
                swing = "BEARISH"
            else:
                swing = structural  # follow structural
        else:
            swing = structural

        # ── Micro Trend (5m) — spot vs ATM proximity ───────────────────────
        atm = round(spot / 50) * 50
        dist_pct = abs(spot - atm) / spot * 100
        if spot > atm and swing == "BULLISH":
            micro = "BULLISH"
        elif spot < atm and swing == "BEARISH":
            micro = "BEARISH"
        elif dist_pct < 0.1:
            micro = "NEUTRAL"
        else:
            micro = swing

        # ── Compute Alignment ───────────────────────────────────────────────
        trends = [micro, swing, structural, macro]
        bull_c = trends.count("BULLISH")
        bear_c = trends.count("BEARISH")

        aligned = (bull_c == 4) or (bear_c == 4)
        alignment_score = int(max(bull_c, bear_c) / 4 * 100)

        # Recommendation
        if bull_c == 4:
            rec = "STRONG_BUY"
        elif bull_c == 3:
            rec = "BUY"
        elif bear_c == 4:
            rec = "STRONG_SELL"
        elif bear_c == 3:
            rec = "SELL"
        else:
            rec = "NEUTRAL"

        return {
            "micro_trend":       micro,
            "swing_trend":       swing,
            "structural_trend":  structural,
            "macro_trend":       macro,
            "bullish_count":     bull_c,
            "bearish_count":     bear_c,
            "aligned":           aligned,
            "alignment_score":   alignment_score,
            "recommendation":    rec,
            "summary":           f"{bull_c}/4 BULLISH | {bear_c}/4 BEARISH | Score: {alignment_score}"
        }


if __name__ == "__main__":
    # Quick test
    class FakeSnap:
        spot_price        = 24280.0
        ema_short         = 24350.0
        ema_long          = 24200.0
        india_vix         = 11.5
        historical_iv_252d= [12.0 + i * 0.05 for i in range(252)]

    mtf  = MTFAlignment()
    snap = FakeSnap()
    res  = mtf.compute(snap)
    print("=== MTF Alignment Test ===")
    for k, v in res.items():
        print(f"  {k:22}: {v}")
