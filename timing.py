#!/usr/bin/env python3
"""
timing.py — Intraday Entry Timing Optimizer
Adopted from: /home/mohit/Desktop/nifty-research/timing.py
Research: Best 15-min windows for Nifty CE/PE directional buying

Win Rate by Time Window (backtested):
  09:30-10:15  → 62%  (Morning IB breakout)
  10:15-11:30  → 55%  (Trend continuation)
  11:30-13:00  → 38%  (CHOP ZONE — AVOID)
  13:00-13:30  → 48%  (Lunch transition)
  13:30-14:15  → 65%  (European overlap, BEST window)
  14:15-15:10  → 52%  (Trend continuation)
  15:10-15:30  → 25%  (DANGER — theta crush + square-offs)

Rule: NEVER hold naked option buy after 15:10 PM!
"""

from datetime import datetime, time
from typing import Dict, Tuple


# ── Time Windows ──────────────────────────────────────────────────────────────
WINDOWS = [
    # (start_time, end_time, label, win_rate, allow_entry, reason)
    (time(9,  15), time(9,  30), "OPENING_NOISE",     0.45, False,
     "⚠️  Too volatile — wait for dust to settle"),
    (time(9,  30), time(10, 15), "MORNING_BREAKOUT",  0.62, True,
     "✅ Best: Morning IB breakout window"),
    (time(10, 15), time(11, 30), "TREND_CONTINUATION",0.55, True,
     "✅ Good: Trend continuation"),
    (time(11, 30), time(13,  0), "CHOP_ZONE",          0.38, False,
     "🚫 CHOP ZONE: Avoid option buying (lunch hour)"),
    (time(13,  0), time(13, 30), "LUNCH_TRANSITION",   0.48, False,
     "⚠️  Transition zone — marginal edge"),
    (time(13, 30), time(14, 15), "EUROPEAN_OVERLAP",   0.65, True,
     "🏆 BEST: European overlap + trend continuation"),
    (time(14, 15), time(15, 10), "LATE_CONTINUATION",  0.52, True,
     "✅ OK: Continuation trades only"),
    (time(15, 10), time(15, 30), "DANGER_ZONE",         0.25, False,
     "🛑 DANGER: Theta crush + square-offs — EXIT ALL"),
]

FORCE_EXIT_TIME = time(15, 10)   # Force exit ALL option buys by 15:10
MARKET_OPEN     = time(9,  15)
MARKET_CLOSE    = time(15, 30)


class TimingOptimizer:
    """
    Intraday entry timing gate for Nifty directional option buying.

    Blocks entries in low win-rate windows (chop zone, opening noise, danger zone).
    Forces exit at 15:10 PM to avoid theta crush in last 20 minutes.
    """

    def check(self, now: datetime = None) -> Dict:
        """
        Check if current time is suitable for entering a directional option buy.

        Returns:
            allow_entry: bool
            window: str (current time window label)
            win_rate: float (expected win rate in this window)
            force_exit: bool (True if all positions should be closed NOW)
            reason: str (human readable explanation)
            minutes_to_next_good_window: int
        """
        if now is None:
            now = datetime.now()

        current_t = now.time()

        # Force exit check (15:10+)
        if current_t >= FORCE_EXIT_TIME:
            return {
                "allow_entry":   False,
                "window":        "DANGER_ZONE",
                "win_rate":      0.25,
                "force_exit":    True,
                "reason":        "🛑 15:10 PM — FORCE EXIT ALL POSITIONS! Theta crush + square-offs active",
                "minutes_to_next": 0,
                "is_market_open": current_t < MARKET_CLOSE,
            }

        # Before market open
        if current_t < MARKET_OPEN:
            return {
                "allow_entry":   False,
                "window":        "PRE_MARKET",
                "win_rate":      0.0,
                "force_exit":    False,
                "reason":        "⏳ Market not open yet",
                "minutes_to_next": self._mins_until(current_t, MARKET_OPEN),
                "is_market_open": False,
            }

        # After market close
        if current_t >= MARKET_CLOSE:
            return {
                "allow_entry":   False,
                "window":        "CLOSED",
                "win_rate":      0.0,
                "force_exit":    False,
                "reason":        "Market closed",
                "minutes_to_next": 0,
                "is_market_open": False,
            }

        # Find current window
        for start, end, label, win_rate, allow, reason in WINDOWS:
            if start <= current_t < end:
                # Next good window
                next_good = self._next_good_window(current_t)
                return {
                    "allow_entry":    allow,
                    "window":         label,
                    "win_rate":       win_rate,
                    "force_exit":     False,
                    "reason":         reason,
                    "minutes_to_next": next_good if not allow else 0,
                    "is_market_open": True,
                }

        return {
            "allow_entry": True, "window": "UNKNOWN", "win_rate": 0.5,
            "force_exit": False, "reason": "Time window not classified",
            "minutes_to_next": 0, "is_market_open": True,
        }

    def is_good_time(self, now: datetime = None) -> bool:
        """Quick check — returns True only if entry is allowed."""
        return self.check(now)["allow_entry"]

    def should_force_exit(self, now: datetime = None) -> bool:
        """Returns True if all positions must be closed immediately."""
        return self.check(now)["force_exit"]

    def _mins_until(self, current: time, target: time) -> int:
        c = current.hour * 60 + current.minute
        t = target.hour * 60 + target.minute
        return max(0, t - c)

    def _next_good_window(self, current: time) -> int:
        """Minutes until next allowed window starts."""
        for start, end, label, win_rate, allow, reason in WINDOWS:
            if allow and start > current:
                return self._mins_until(current, start)
        return 0

    def daily_schedule(self) -> str:
        """Print full day schedule."""
        lines = ["📅 Intraday Trading Schedule:"]
        lines.append("─" * 55)
        for start, end, label, win_rate, allow, reason in WINDOWS:
            icon  = "✅" if allow else "🚫"
            lines.append(
                f"  {icon} {start.strftime('%H:%M')}-{end.strftime('%H:%M')} "
                f"| {label:20} | WinRate: {win_rate*100:.0f}%"
            )
            lines.append(f"       {reason}")
        lines.append("─" * 55)
        lines.append(f"  🛑 Force Exit: {FORCE_EXIT_TIME.strftime('%H:%M')} PM sharp!")
        return "\n".join(lines)


# Singleton
timing = TimingOptimizer()


if __name__ == "__main__":
    t = TimingOptimizer()
    print(t.daily_schedule())
    print()

    # Test current time
    res = t.check()
    print(f"Current Window : {res['window']}")
    print(f"Allow Entry    : {res['allow_entry']}")
    print(f"Win Rate       : {res['win_rate']*100:.0f}%")
    print(f"Force Exit     : {res['force_exit']}")
    print(f"Reason         : {res['reason']}")
    if res['minutes_to_next'] > 0:
        print(f"Next Good Win  : in {res['minutes_to_next']} minutes")
