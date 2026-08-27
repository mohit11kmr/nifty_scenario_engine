"""
regime_classifier.py — 6-Regime Institutional Market Mood Classifier
Classifies market regime using VIX, PCR, OI PCR, Net GEX, and IV Skew.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from config import MarketRegime, SignalDirection


@dataclass
class MarketMetricsInput:
    """Input parameters for market regime classification."""
    spot_price: float
    ema_short: float
    ema_long: float
    india_vix: float
    vix_change_pct: float = 0.0
    oi_pcr: float = 1.0
    net_gex: float = 0.0
    iv_skew: float = 0.0


@dataclass
class RegimeResult:
    """Classification result from RegimeClassifier."""
    regime: MarketRegime
    signal_direction: SignalDirection
    confidence: float = 0.85
    risk_level: str = "MODERATE"
    strategy_recommendations: List[str] = field(default_factory=list)


class RegimeClassifier:
    """
    Classifies market state into one of 6 institutional regimes.
    """

    def classify(self, inp: MarketMetricsInput) -> RegimeResult:
        """Classify regime based on MarketMetricsInput."""
        spot = inp.spot_price
        ema_short = inp.ema_short
        ema_long = inp.ema_long
        vix = inp.india_vix
        pcr = inp.oi_pcr
        gex = inp.net_gex

        # 1. High Volatility Panic / Crash
        if vix > 22.0 and pcr < 0.7:
            regime = MarketRegime.BEARISH_BREAKDOWN
            direction = SignalDirection.BEARISH
            risk = "HIGH"

        # 2. Bullish Breakout
        elif spot > ema_short > ema_long and pcr > 1.2:
            regime = MarketRegime.BULLISH_BREAKOUT
            direction = SignalDirection.BULLISH
            risk = "MODERATE"

        # 3. Low Vol Rangebound
        elif vix < 12.0 and abs(spot - ema_short) < 50:
            regime = MarketRegime.LOW_VOL_RANGEBOUND
            direction = SignalDirection.NEUTRAL
            risk = "LOW"

        # 4. Bearish Momentum
        elif spot < ema_short < ema_long:
            regime = MarketRegime.BEARISH_MOMENTUM
            direction = SignalDirection.BEARISH
            risk = "MODERATE"

        # 5. Bullish Momentum
        elif spot > ema_short:
            regime = MarketRegime.BULLISH_MOMENTUM
            direction = SignalDirection.BULLISH
            risk = "MODERATE"

        # Default Neutral
        else:
            regime = MarketRegime.LOW_VOL_RANGEBOUND
            direction = SignalDirection.NEUTRAL
            risk = "LOW"

        return RegimeResult(
            regime=regime,
            signal_direction=direction,
            confidence=0.85,
            risk_level=risk,
            strategy_recommendations=["LONG_CALL", "BULL_CALL_SPREAD"] if direction == SignalDirection.BULLISH else ["LONG_PUT"]
        )

    @staticmethod
    def classify_regime(vix: float, pcr: float, oi_pcr: float, iv_skew: float) -> str:
        """Legacy helper static method."""
        if vix >= 20.0:
            return "HIGH_VOL_FEAR"
        elif vix <= 12.0:
            return "LOW_VOL_GREED"
        return "MODERATE_VOL_NEUTRAL"