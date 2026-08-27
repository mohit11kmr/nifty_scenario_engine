#!/usr/bin/env python3
"""
oi_intelligence.py — OI (Open Interest) Intelligence Engine
Adopted from: /home/mohit/Desktop/nifty-research/oi_intel.py

Murarkar-style OI analysis:
- OI buildup/unwinding detection
- Institutional bias detection
- Max Pain, Call Wall, Put Wall
- OI Score -100 to +100
"""

from typing import Dict, List


class OIIntelligence:
    """
    Analyzes option chain OI patterns to detect institutional activity.

    Nitin Murarka (Murarkar) 4-Pattern OI Matrix:
    ┌────────────┬─────────────┬────────────────────────────────┐
    │ Price      │ OI          │ Interpretation                 │
    ├────────────┼─────────────┼────────────────────────────────┤
    │ UP         │ UP          │ Long Buildup (BULLISH)         │
    │ UP         │ DOWN        │ Short Covering (BULLISH)       │
    │ DOWN       │ UP          │ Short Buildup (BEARISH)        │
    │ DOWN       │ DOWN        │ Long Unwinding (BEARISH)       │
    └────────────┴─────────────┴────────────────────────────────┘
    """

    def analyze(self, option_chain: List[Dict], spot: float,
                prev_spot: float = 0.0) -> Dict:
        """
        Full OI analysis from live option chain.

        Args:
            option_chain: List of dicts with keys:
                strike, ce_oi, pe_oi, ce_volume, pe_volume,
                ce_chg_oi, pe_chg_oi, ce_ltp, pe_ltp, dte_days
            spot: Current Nifty spot price
            prev_spot: Previous spot (for Murarkar matrix), 0 = skip

        Returns: comprehensive OI analysis dict
        """
        if not option_chain:
            return self._empty()

        chain = sorted(option_chain, key=lambda x: x.get("strike", 0))

        # ── Max Pain Calculation ────────────────────────────────────────────
        min_loss  = float("inf")
        max_pain  = spot
        for row in chain:
            k    = float(row.get("strike", 0))
            loss = sum(
                max(float(s.get("strike", 0)) - k, 0) * int(s.get("ce_oi", 0) or 0)
                + max(k - float(s.get("strike", 0)), 0) * int(s.get("pe_oi", 0) or 0)
                for s in chain
            )
            if loss < min_loss:
                min_loss = loss
                max_pain = k

        # ── Call Wall / Put Wall ────────────────────────────────────────────
        above = [r for r in chain if float(r.get("strike", 0)) > spot]
        below = [r for r in chain if float(r.get("strike", 0)) < spot]

        call_wall = (max(above, key=lambda x: int(x.get("ce_oi", 0) or 0))["strike"]
                     if above else spot + 200)
        put_wall  = (max(below, key=lambda x: int(x.get("pe_oi", 0) or 0))["strike"]
                     if below else spot - 200)

        # ── PCR ─────────────────────────────────────────────────────────────
        total_ce = sum(int(r.get("ce_oi", 0) or 0) for r in chain)
        total_pe = sum(int(r.get("pe_oi", 0) or 0) for r in chain)
        pcr = round(total_pe / total_ce, 3) if total_ce > 0 else 1.0

        # ── OI Buildup / Unwinding ──────────────────────────────────────────
        sorted_ce_build = sorted(chain, key=lambda x: int(x.get("ce_chg_oi", 0) or 0), reverse=True)
        sorted_pe_build = sorted(chain, key=lambda x: int(x.get("pe_chg_oi", 0) or 0), reverse=True)
        sorted_ce_unwind= sorted(chain, key=lambda x: int(x.get("ce_chg_oi", 0) or 0))
        sorted_pe_unwind= sorted(chain, key=lambda x: int(x.get("pe_chg_oi", 0) or 0))

        def fmt(r):
            return {
                "strike":  int(r.get("strike", 0)),
                "ce_chg":  int(r.get("ce_chg_oi", 0) or 0),
                "pe_chg":  int(r.get("pe_chg_oi", 0) or 0),
                "ce_oi":   int(r.get("ce_oi", 0) or 0),
                "pe_oi":   int(r.get("pe_oi", 0) or 0),
            }

        ce_buildup  = [fmt(r) for r in sorted_ce_build[:3] if int(r.get("ce_chg_oi", 0) or 0) > 0]
        pe_buildup  = [fmt(r) for r in sorted_pe_build[:3] if int(r.get("pe_chg_oi", 0) or 0) > 0]
        ce_unwind   = [fmt(r) for r in sorted_ce_unwind[:3] if int(r.get("ce_chg_oi", 0) or 0) < 0]
        pe_unwind   = [fmt(r) for r in sorted_pe_unwind[:3] if int(r.get("pe_chg_oi", 0) or 0) < 0]

        # ── OI Score (-100 to +100) ─────────────────────────────────────────
        # PCR < 0.7 = bullish (too many puts = floor), > 1.3 = bearish
        pcr_score = 0.0
        if pcr < 0.5:    pcr_score = +80
        elif pcr < 0.7:  pcr_score = +40
        elif pcr < 0.9:  pcr_score = +20
        elif pcr < 1.1:  pcr_score = 0
        elif pcr < 1.3:  pcr_score = -30
        else:            pcr_score = -60

        # Max Pain vs Spot: spot > max_pain → bullish momentum
        mp_diff_pct = (spot - max_pain) / max(spot, 1) * 100
        mp_score    = max(-30, min(30, mp_diff_pct * 10))

        # Call Wall proximity: too close = resistance strong
        cw_dist_pct = (call_wall - spot) / max(spot, 1) * 100
        cw_score    = 20 if cw_dist_pct > 1.0 else -10  # far wall = room to rally

        oi_score = round(pcr_score * 0.5 + mp_score * 0.3 + cw_score * 0.2)
        oi_score = max(-100, min(100, int(oi_score)))

        # ── Dominant Bias ───────────────────────────────────────────────────
        if oi_score >= 30:
            bias = "BULLISH"
        elif oi_score <= -30:
            bias = "BEARISH"
        else:
            bias = "NEUTRAL"

        # ── Murarkar Matrix (if prev_spot given) ────────────────────────────
        murarkar = None
        if prev_spot > 0:
            price_up  = spot > prev_spot
            # Use net OI change as OI direction proxy
            net_chg = sum(int(r.get("ce_chg_oi", 0) or 0) + int(r.get("pe_chg_oi", 0) or 0)
                          for r in chain)
            oi_up = net_chg > 0
            if price_up and oi_up:
                murarkar = {"pattern": "LONG_BUILDUP",    "bias": "BULLISH", "icon": "🟢"}
            elif price_up and not oi_up:
                murarkar = {"pattern": "SHORT_COVERING",  "bias": "BULLISH", "icon": "🟡"}
            elif not price_up and oi_up:
                murarkar = {"pattern": "SHORT_BUILDUP",   "bias": "BEARISH", "icon": "🔴"}
            else:
                murarkar = {"pattern": "LONG_UNWINDING",  "bias": "BEARISH", "icon": "🟠"}

        # ── Interpretation string ────────────────────────────────────────────
        parts = []
        if bias == "BULLISH":
            parts.append(f"PCR {pcr} → bulls control market")
        elif bias == "BEARISH":
            parts.append(f"PCR {pcr} → bears dominant")
        else:
            parts.append(f"PCR {pcr} → sideways zone")

        parts.append(f"Max Pain ₹{max_pain:,.0f} | Call Wall ₹{call_wall:,.0f} | Put Wall ₹{put_wall:,.0f}")
        if ce_buildup:
            parts.append(f"CE buildup at {[x['strike'] for x in ce_buildup]} → resistance zones")
        if pe_buildup:
            parts.append(f"PE buildup at {[x['strike'] for x in pe_buildup]} → support zones")

        return {
            "bias":               bias,
            "oi_score":           oi_score,
            "pcr":                pcr,
            "max_pain":           float(max_pain),
            "call_wall":          float(call_wall),
            "put_wall":           float(put_wall),
            "ce_buildup":         ce_buildup,
            "pe_buildup":         pe_buildup,
            "ce_unwinding":       ce_unwind,
            "pe_unwinding":       pe_unwind,
            "murarkar":           murarkar,
            "interpretation":     " | ".join(parts),
            "total_ce_oi":        total_ce,
            "total_pe_oi":        total_pe,
        }

    def _empty(self) -> Dict:
        return {
            "bias": "NEUTRAL", "oi_score": 0, "pcr": 1.0,
            "max_pain": 0, "call_wall": 0, "put_wall": 0,
            "ce_buildup": [], "pe_buildup": [], "ce_unwinding": [],
            "pe_unwinding": [], "murarkar": None, "interpretation": "No chain data",
            "total_ce_oi": 0, "total_pe_oi": 0,
        }


if __name__ == "__main__":
    spot  = 24280.0
    chain = []
    for i in range(-6, 7):
        k = round(spot / 50) * 50 + i * 50
        chain.append({
            "strike":    k,
            "ce_oi":     max(5000, 200000 - abs(i) * 15000),
            "pe_oi":     max(5000, 180000 - abs(i) * 12000),
            "ce_chg_oi": (3 - i) * 2000 if i <= 2 else -1000,
            "pe_chg_oi": (i + 3) * 1500 if i >= -2 else -800,
            "ce_volume": 50000, "pe_volume": 45000,
            "ce_ltp": 80, "pe_ltp": 90, "dte_days": 3,
        })

    oi = OIIntelligence()
    res = oi.analyze(chain, spot, prev_spot=24250.0)
    print("=== OI Intelligence Test ===")
    print(f"  Bias        : {res['bias']} (score: {res['oi_score']})")
    print(f"  PCR         : {res['pcr']}")
    print(f"  Max Pain    : ₹{res['max_pain']:,.0f}")
    print(f"  Call Wall   : ₹{res['call_wall']:,.0f}")
    print(f"  Put Wall    : ₹{res['put_wall']:,.0f}")
    print(f"  CE Buildup  : {[x['strike'] for x in res['ce_buildup']]}")
    print(f"  PE Buildup  : {[x['strike'] for x in res['pe_buildup']]}")
    if res["murarkar"]:
        print(f"  Murarkar    : {res['murarkar']['icon']} {res['murarkar']['pattern']}")
    print(f"  Interpret   : {res['interpretation']}")
