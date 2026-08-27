#!/usr/bin/env python3
"""
anti_spoof.py — Anti-Spoofing & Fake Wall Detection Engine
Adopted from: /home/mohit/Desktop/nifty-research/anti_spoofing.py

Detects institutional manipulation:
1. Fake OI walls (large OI that disappears = spoofing)
2. Pulled liquidity detection
3. Trust score for signal reliability
"""

from typing import Dict, List


class AntiSpoof:
    """
    Detects adversarial market manipulation via option chain OI patterns.

    Spoofing = Large OI placed at a strike → then suddenly pulled (negative chg_oi)
    This creates fake support/resistance walls to trap retail traders.
    """

    def __init__(self, spoof_threshold_pct: float = -15.0,
                 wall_oi_min: int = 50000):
        """
        Args:
            spoof_threshold_pct: OI % drop that triggers spoof alert (default -15%)
            wall_oi_min: Minimum OI to be considered a "wall" (default 50k)
        """
        self.spoof_thresh = spoof_threshold_pct
        self.wall_oi_min  = wall_oi_min

    def detect(self, option_chain: List[Dict], spot: float) -> Dict:
        """
        Analyze option chain for spoofing / fake walls.

        Args:
            option_chain: List of dicts with ce_oi, pe_oi, ce_chg_oi,
                          pe_chg_oi, ce_pct_chg (optional), pe_pct_chg (optional)
            spot: Current Nifty spot

        Returns:
            spoof_detected, spoof_risk, ce_wall_suspicious, pe_wall_suspicious,
            pulled_liquidity_strikes, trust_score (0-100), alert
        """
        if not option_chain:
            return self._clean("No chain data")

        chain = sorted(option_chain, key=lambda x: float(x.get("strike", 0)))

        # ── Find Call & Put Walls ───────────────────────────────────────────
        above = [r for r in chain if float(r.get("strike", 0)) > spot]
        below = [r for r in chain if float(r.get("strike", 0)) < spot]

        ce_wall_row = (max(above, key=lambda x: int(x.get("ce_oi", 0) or 0))
                       if above else None)
        pe_wall_row = (max(below, key=lambda x: int(x.get("pe_oi", 0) or 0))
                       if below else None)

        # ── Check if Walls Are Suspicious (OI dropping at wall strike) ──────
        ce_wall_suspicious = False
        pe_wall_suspicious = False
        ce_wall_note       = "OK"
        pe_wall_note       = "OK"
        pulled_strikes     = []
        alerts             = []

        if ce_wall_row:
            ce_chg     = int(ce_wall_row.get("ce_chg_oi", 0) or 0)
            ce_oi      = int(ce_wall_row.get("ce_oi", 0) or 0)
            ce_pct_chg = (ce_chg / max(ce_oi, 1)) * 100 if ce_oi > 0 else 0

            if ce_oi >= self.wall_oi_min and ce_pct_chg <= self.spoof_thresh:
                ce_wall_suspicious = True
                pulled_strikes.append(int(ce_wall_row.get("strike", 0)))
                ce_wall_note = f"⚠️ CE wall ₹{ce_wall_row['strike']:,} OI dropping {ce_pct_chg:.1f}% — FAKE RESISTANCE"
                alerts.append(ce_wall_note)

        if pe_wall_row:
            pe_chg     = int(pe_wall_row.get("pe_chg_oi", 0) or 0)
            pe_oi      = int(pe_wall_row.get("pe_oi", 0) or 0)
            pe_pct_chg = (pe_chg / max(pe_oi, 1)) * 100 if pe_oi > 0 else 0

            if pe_oi >= self.wall_oi_min and pe_pct_chg <= self.spoof_thresh:
                pe_wall_suspicious = True
                pulled_strikes.append(int(pe_wall_row.get("strike", 0)))
                pe_wall_note = f"⚠️ PE wall ₹{pe_wall_row['strike']:,} OI dropping {pe_pct_chg:.1f}% — FAKE SUPPORT"
                alerts.append(pe_wall_note)

        # ── Scan ALL strikes for sudden OI pulls ────────────────────────────
        for row in chain:
            s      = int(row.get("strike", 0))
            ce_oi  = int(row.get("ce_oi", 0) or 0)
            pe_oi  = int(row.get("pe_oi", 0) or 0)
            ce_chg = int(row.get("ce_chg_oi", 0) or 0)
            pe_chg = int(row.get("pe_chg_oi", 0) or 0)

            if ce_oi > 20000 and ce_chg < 0:
                pct = ce_chg / ce_oi * 100
                if pct <= self.spoof_thresh and s not in pulled_strikes:
                    pulled_strikes.append(s)

            if pe_oi > 20000 and pe_chg < 0:
                pct = pe_chg / pe_oi * 100
                if pct <= self.spoof_thresh and s not in pulled_strikes:
                    pulled_strikes.append(s)

        # ── Spoof Risk Level ─────────────────────────────────────────────────
        spoof_detected = ce_wall_suspicious or pe_wall_suspicious or len(pulled_strikes) >= 3

        if ce_wall_suspicious and pe_wall_suspicious:
            spoof_risk = "HIGH"
        elif ce_wall_suspicious or pe_wall_suspicious:
            spoof_risk = "MEDIUM"
        elif len(pulled_strikes) >= 2:
            spoof_risk = "MEDIUM"
        else:
            spoof_risk = "LOW"

        # ── Trust Score (0-100) ─────────────────────────────────────────────
        deductions = 0
        deductions += 40 if spoof_risk == "HIGH"   else 0
        deductions += 20 if spoof_risk == "MEDIUM" else 0
        deductions += len(pulled_strikes) * 5
        trust_score = max(0, min(100, 100 - deductions))

        # ── Final Alert Message ──────────────────────────────────────────────
        if spoof_risk == "HIGH":
            final_alert = "🚨 HIGH SPOOF RISK: Both call & put walls appear fake — market manipulation detected!"
        elif spoof_risk == "MEDIUM":
            final_alert = "⚠️ MEDIUM SPOOF RISK: " + " | ".join(alerts) if alerts else "Suspicious OI pattern detected"
        else:
            final_alert = "✅ Market data looks authentic — no major spoofing detected"

        return {
            "spoof_detected":       spoof_detected,
            "spoof_risk":           spoof_risk,
            "ce_wall_suspicious":   ce_wall_suspicious,
            "pe_wall_suspicious":   pe_wall_suspicious,
            "pulled_liquidity_strikes": pulled_strikes,
            "trust_score":          trust_score,
            "alert":                final_alert,
            "ce_wall_note":         ce_wall_note,
            "pe_wall_note":         pe_wall_note,
        }

    def _clean(self, reason: str = "") -> Dict:
        return {
            "spoof_detected": False, "spoof_risk": "LOW",
            "ce_wall_suspicious": False, "pe_wall_suspicious": False,
            "pulled_liquidity_strikes": [],
            "trust_score": 75, "alert": reason,
            "ce_wall_note": "OK", "pe_wall_note": "OK",
        }


if __name__ == "__main__":
    spot  = 24280.0
    chain = []
    for i in range(-6, 7):
        k = round(spot / 50) * 50 + i * 50
        # Simulate CE wall at +200 with OI being pulled (spoof!)
        is_ce_wall = (k == round(spot / 50) * 50 + 200)
        chain.append({
            "strike":    k,
            "ce_oi":     300000 if is_ce_wall else max(5000, 150000 - abs(i) * 10000),
            "pe_oi":     max(5000, 140000 - abs(i) * 9000),
            "ce_chg_oi": -60000 if is_ce_wall else 2000,  # Wall being pulled!
            "pe_chg_oi": 1500,
        })

    detector = AntiSpoof()
    res = detector.detect(chain, spot)
    print("=== Anti-Spoof Detection Test ===")
    print(f"  Spoof Detected : {res['spoof_detected']}")
    print(f"  Spoof Risk     : {res['spoof_risk']}")
    print(f"  CE Wall Suspicious: {res['ce_wall_suspicious']}")
    print(f"  PE Wall Suspicious: {res['pe_wall_suspicious']}")
    print(f"  Pulled Strikes : {res['pulled_liquidity_strikes']}")
    print(f"  Trust Score    : {res['trust_score']}/100")
    print(f"  Alert          : {res['alert']}")
