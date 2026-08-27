#!/usr/bin/env python3
"""
capital_guard.py — Prop-Desk Capital Protection Suite
Adopted from: /home/mohit/Desktop/nifty-research/capital_guard.py

5 Prop-Desk Risk Protections:
1. Daily Loss Kill-Switch (3% max daily loss)
2. 0DTE Expiry Trap Guard (no naked buying after 13:30 on expiry day)
3. Event Risk IV Crush Guard
4. Account Drawdown De-risking Matrix
5. Strict 1% Fixed Fractional Position Sizer
"""

import datetime as dt
from typing import Dict, List, Optional


class CapitalGuard:
    """Proprietary Capital Protection Manager — Survival First."""

    LOT_SIZE = 50  # Nifty options lot size

    def __init__(self, capital: float = 100000,
                 max_daily_loss_pct: float = 3.0,
                 max_trade_risk_pct: float = 1.0):
        self.capital              = float(capital)
        self.max_daily_loss_pct   = float(max_daily_loss_pct)
        self.max_trade_risk_pct   = float(max_trade_risk_pct)
        self.max_daily_loss_amt   = self.capital * max_daily_loss_pct / 100
        self.max_trade_risk_amt   = self.capital * max_trade_risk_pct / 100

    # ── 1. Daily Kill-Switch ──────────────────────────────────────────────────
    def check_daily_kill_switch(self, daily_pnl: float = 0.0) -> Dict:
        """Block trading if daily loss exceeds 3% of capital."""
        loss     = abs(daily_pnl) if daily_pnl < 0 else 0.0
        breached = loss >= self.max_daily_loss_amt

        return {
            "status":              "BLOCKED" if breached else "OPEN",
            "daily_loss":          round(loss, 2),
            "max_allowed":         round(self.max_daily_loss_amt, 2),
            "kill_switch_active":  breached,
            "action":              "🛑 STOP TRADING — Revenge trading ki koshish mat karna!" if breached
                                   else "✅ Trading allowed",
        }

    # ── 2. Expiry 0DTE Trap ───────────────────────────────────────────────────
    def check_expiry_trap(self, is_expiry_day: bool = False,
                          time_str: str = None) -> Dict:
        """Block naked option buying after 13:30 on expiry day."""
        if not time_str:
            time_str = dt.datetime.now().strftime("%H:%M")

        if not is_expiry_day:
            return {
                "status": "SAFE", "allow_naked_buy": True,
                "note": "Not expiry day",
            }

        h, m  = map(int, time_str.split(":"))
        mins  = h * 60 + m
        cutoff= 13 * 60 + 30

        if mins >= cutoff:
            return {
                "status":        "EXPIRY_TRAP_ACTIVE",
                "allow_naked_buy": False,
                "note":          f"⚠️ After 13:30 on expiry — theta crush active!",
                "alternatives":  ["Iron Condor", "Defined-risk spreads", "Sit out"],
                "warning":       "95% of 0DTE options expire worthless after 13:30",
            }
        return {
            "status": "SAFE", "allow_naked_buy": True,
            "note":   f"Before 13:30 cutoff ({time_str})",
        }

    # ── 3. Event Risk Guard ───────────────────────────────────────────────────
    def check_event_risk(self, upcoming_events: List[Dict] = None) -> Dict:
        """Block buying before high-impact events (RBI, Budget, FED)."""
        if not upcoming_events:
            return {
                "status": "NO_EVENT_DATA",
                "allow_option_buying": True,
                "note":  "No event calendar — event risk not scanned",
            }
        high_impact = [e for e in upcoming_events if e.get("impact") == "HIGH"]
        if high_impact:
            return {
                "status":              "EVENT_RISK_ACTIVE",
                "allow_option_buying": False,
                "events":              high_impact,
                "warning":             "High-impact event — IV will crush 40% post-event. Use spreads or sit out.",
            }
        return {"status": "NO_EVENT_RISK", "allow_option_buying": True}

    # ── 4. Drawdown De-risking ────────────────────────────────────────────────
    def get_drawdown_multiplier(self, drawdown_pct: float = 0.0) -> Dict:
        """Reduce position size when account is in drawdown."""
        if drawdown_pct >= 10.0:
            mult = 0.25
            note = "🔴 Drawdown >10% — 75% size reduction"
        elif drawdown_pct >= 5.0:
            mult = 0.50
            note = "🟠 Drawdown >5% — 50% size reduction"
        elif drawdown_pct >= 2.0:
            mult = 0.75
            note = "🟡 Drawdown >2% — 25% size reduction"
        else:
            mult = 1.00
            note = "🟢 No drawdown — full size allowed"
        return {"multiplier": mult, "drawdown_pct": drawdown_pct, "note": note}

    # ── 5. Position Sizer ─────────────────────────────────────────────────────
    def compute_position_size(self, entry_price: float, stop_loss_price: float,
                              drawdown_pct: float = 0.0) -> Dict:
        """
        1% Fixed Fractional risk sizer.

        Risk per lot = (entry - SL) × LOT_SIZE
        Max lots = floor(capital × 1% / risk_per_lot)
        """
        if entry_price <= 0 or stop_loss_price <= 0 or stop_loss_price >= entry_price:
            return {
                "status":    "BLOCKED",
                "reason":    "Invalid stop loss (must be < entry and > 0)",
                "num_lots":  0,
                "risk_amt":  0,
            }

        risk_per_unit = entry_price - stop_loss_price
        risk_per_lot  = risk_per_unit * self.LOT_SIZE

        # Apply drawdown multiplier
        dd     = self.get_drawdown_multiplier(drawdown_pct)
        adj_cap= self.max_trade_risk_amt * dd["multiplier"]

        num_lots = int(adj_cap / risk_per_lot) if risk_per_lot > 0 else 0

        if num_lots <= 0:
            return {
                "status":    "BLOCKED",
                "reason":    f"Risk per lot ₹{risk_per_lot:.0f} exceeds 1% capital ₹{adj_cap:.0f}",
                "num_lots":  0,
                "risk_amt":  0,
            }

        actual_risk = round(num_lots * risk_per_lot, 2)
        return {
            "status":           "APPROVED",
            "num_lots":         num_lots,
            "risk_per_lot":     round(risk_per_lot, 2),
            "total_risk_amt":   actual_risk,
            "risk_pct":         round(actual_risk / self.capital * 100, 2),
            "adj_capital_cap":  round(adj_cap, 2),
            "dd_multiplier":    dd["multiplier"],
            "is_compliant":     actual_risk <= self.capital * 0.015,  # 1.5% buffer
        }

    # ── Full Safety Audit ─────────────────────────────────────────────────────
    def full_audit(self, daily_pnl: float = 0.0,
                   is_expiry_day: bool = False,
                   drawdown_pct: float = 0.0,
                   entry_price: float = 0.0,
                   stop_loss_price: float = 0.0,
                   upcoming_events: List = None) -> Dict:
        """Run all 5 safety checks. Returns TRADE_ALLOWED or reason why blocked."""

        kill   = self.check_daily_kill_switch(daily_pnl)
        expiry = self.check_expiry_trap(is_expiry_day)
        event  = self.check_event_risk(upcoming_events)
        sizing = (self.compute_position_size(entry_price, stop_loss_price, drawdown_pct)
                  if entry_price > 0 else {"status": "SKIP", "num_lots": 0})

        all_ok = (
            not kill["kill_switch_active"]
            and expiry["allow_naked_buy"]
            and event["allow_option_buying"]
        )

        blocks = []
        if kill["kill_switch_active"]:
            blocks.append(f"Daily loss limit hit: ₹{kill['daily_loss']:,.0f}")
        if not expiry["allow_naked_buy"]:
            blocks.append("Expiry 0DTE trap active")
        if not event["allow_option_buying"]:
            blocks.append("High-impact event risk")

        return {
            "trade_allowed":    all_ok and sizing.get("status") != "BLOCKED",
            "daily_kill_check": kill,
            "expiry_check":     expiry,
            "event_check":      event,
            "position_size":    sizing,
            "blocks":           blocks,
            "verdict":          "✅ TRADE ALLOWED" if all_ok else f"🛑 BLOCKED: {' | '.join(blocks)}",
        }


if __name__ == "__main__":
    cg = CapitalGuard(capital=100000)
    print("=== Capital Guard Test ===\n")

    # Normal trade
    res = cg.full_audit(
        daily_pnl=0, is_expiry_day=False, drawdown_pct=0,
        entry_price=150.0, stop_loss_price=105.0
    )
    print(f"Verdict    : {res['verdict']}")
    sz = res['position_size']
    if sz.get("num_lots"):
        print(f"Lots       : {sz['num_lots']}")
        print(f"Risk       : ₹{sz['total_risk_amt']:,} ({sz['risk_pct']}%)")

    # Kill switch test
    print("\n--- Kill Switch (daily loss ₹3200) ---")
    res2 = cg.full_audit(daily_pnl=-3200)
    print(f"Verdict    : {res2['verdict']}")
