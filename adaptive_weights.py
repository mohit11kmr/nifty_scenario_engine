#!/usr/bin/env python3
"""
adaptive_weights.py — Q-Learning Adaptive Signal Weight Optimizer
Adopted from: /home/mohit/Desktop/nifty-research/adaptive_weights.py

Self-learning confluence scorer:
- Tracks which signals led to profitable trades
- Increases weight of accurate signals
- Decreases weight of misleading signals
- Persists weights to disk between sessions
"""

import json
import os
from datetime import datetime
from typing import Dict, Optional

WEIGHTS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "data", "adaptive_weights.json"
)

# Default balanced starting weights
DEFAULT_WEIGHTS = {
    "vix_regime":     1.20,   # VIX level signal
    "ema_cross":      1.00,   # EMA 9/21 crossover
    "pcr":            1.20,   # Put-Call Ratio
    "oi_score":       1.10,   # OI Intelligence score
    "iv_rank":        0.90,   # IV Rank
    "mtf_alignment":  1.30,   # Multi-timeframe alignment
    "anti_spoof":     0.80,   # Anti-spoof trust score
    "gex":            1.00,   # Gamma exposure
    "learning_rate":  0.05,
    "total_updates":  0,
    "last_updated":   datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "version":        "1.0"
}


class AdaptiveWeights:
    """
    Q-Learning based adaptive indicator weight manager.

    How it works:
    1. Each signal (vix, ema, pcr, etc.) has a weight (default ~1.0)
    2. After each trade closes, we update weights:
       - If trade was profitable: signals that agreed get +lr bonus
       - If trade was a loss: signals that agreed get -lr penalty
    3. Weights are clipped to [0.3, 2.5] to prevent extremes
    4. Persisted to data/adaptive_weights.json between sessions
    """

    WEIGHT_MIN = 0.30
    WEIGHT_MAX = 2.50
    SIGNAL_KEYS = [
        "vix_regime", "ema_cross", "pcr", "oi_score",
        "iv_rank", "mtf_alignment", "anti_spoof", "gex"
    ]

    def __init__(self):
        os.makedirs(os.path.dirname(WEIGHTS_FILE), exist_ok=True)
        self._weights = self.load()

    def load(self) -> Dict:
        """Load weights from disk, or return defaults."""
        if os.path.exists(WEIGHTS_FILE):
            try:
                with open(WEIGHTS_FILE) as f:
                    data = json.load(f)
                # Ensure all keys exist
                for k, v in DEFAULT_WEIGHTS.items():
                    data.setdefault(k, v)
                return data
            except Exception:
                pass
        return dict(DEFAULT_WEIGHTS)

    def save(self):
        """Persist current weights to disk."""
        self._weights["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        os.makedirs(os.path.dirname(WEIGHTS_FILE), exist_ok=True)
        with open(WEIGHTS_FILE, "w") as f:
            json.dump(self._weights, f, indent=2)

    def get(self) -> Dict:
        """Return current weights dict."""
        return {k: self._weights[k] for k in self.SIGNAL_KEYS}

    def get_weighted_score(self, signals: Dict) -> float:
        """
        Compute weighted confluence score.

        Args:
            signals: dict mapping signal_name -> normalized value (0-100)
                     e.g. {"vix_regime": 70, "ema_cross": 80, "pcr": 60, ...}

        Returns:
            Weighted score 0-100
        """
        total_weight = 0.0
        weighted_sum = 0.0

        for key in self.SIGNAL_KEYS:
            if key in signals:
                w = float(self._weights.get(key, 1.0))
                v = float(signals[key])
                weighted_sum += w * v
                total_weight += w

        if total_weight == 0:
            return 50.0
        return round(min(100.0, max(0.0, weighted_sum / total_weight)), 2)

    def update(self, trade_result: Dict) -> Dict:
        """
        Q-Learning weight update after a trade closes.

        Args:
            trade_result: {
                "pnl": float,               # positive = profit, negative = loss
                "signals_used": {           # signal values at trade entry
                    "vix_regime": 70,
                    "ema_cross": 80,
                    ...
                }
            }

        Returns:
            Updated weights dict
        """
        pnl          = float(trade_result.get("pnl", 0))
        signals_used = trade_result.get("signals_used", {})

        if not signals_used:
            return self.get()

        lr     = float(self._weights.get("learning_rate", 0.05))
        profit = pnl > 0

        for key in self.SIGNAL_KEYS:
            if key not in signals_used:
                continue

            signal_val = float(signals_used[key])
            # Signal was "positive" if > 50 (bullish agreement)
            signal_positive = signal_val > 50

            # Q-learning update:
            # If trade profitable AND signal was positive → reward (+lr)
            # If trade loss AND signal was positive → penalize (-lr)
            # If trade profitable AND signal was negative → penalize (-lr * 0.5)
            # If trade loss AND signal was negative → reward (+lr * 0.5)
            current = float(self._weights.get(key, 1.0))

            if profit and signal_positive:
                delta = +lr
            elif not profit and signal_positive:
                delta = -lr
            elif profit and not signal_positive:
                delta = -lr * 0.5
            else:  # loss + negative signal = signal was right to warn
                delta = +lr * 0.5

            new_w = current + delta
            self._weights[key] = round(max(self.WEIGHT_MIN, min(self.WEIGHT_MAX, new_w)), 4)

        self._weights["total_updates"] = int(self._weights.get("total_updates", 0)) + 1
        self.save()

        return self.get()

    def reset(self):
        """Reset to default weights."""
        self._weights = dict(DEFAULT_WEIGHTS)
        self.save()
        print("✅ Adaptive weights reset to defaults")

    def summary(self) -> str:
        """Human-readable weight summary."""
        lines = ["📊 Adaptive Signal Weights:"]
        for k in self.SIGNAL_KEYS:
            w   = self._weights.get(k, 1.0)
            bar = "█" * int(w * 5) + "░" * max(0, 15 - int(w * 5))
            lines.append(f"  {k:15}: {w:.3f} {bar}")
        lines.append(f"  Total updates: {self._weights.get('total_updates', 0)}")
        lines.append(f"  Last updated : {self._weights.get('last_updated', 'never')}")
        return "\n".join(lines)


if __name__ == "__main__":
    aw = AdaptiveWeights()
    print("=== Adaptive Weights Test ===\n")
    print(aw.summary())

    # Test weighted score
    signals = {
        "vix_regime": 75, "ema_cross": 80, "pcr": 65,
        "oi_score": 70, "iv_rank": 60, "mtf_alignment": 85,
        "anti_spoof": 90, "gex": 70
    }
    score = aw.get_weighted_score(signals)
    print(f"\nWeighted Score: {score:.1f}/100")

    # Simulate a profitable trade → update weights
    print("\nSimulating profitable trade...")
    aw.update({"pnl": 5000, "signals_used": signals})
    print(aw.summary())

    # Simulate a losing trade
    print("\nSimulating losing trade...")
    aw.update({"pnl": -2000, "signals_used": signals})
    print(aw.summary())
