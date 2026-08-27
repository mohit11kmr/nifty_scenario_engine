"""
config.py - NiftyScenarioEngine Institutional Configuration Module
Contains all global constants, market regime enums, strategy types, risk parameters,
and threshold configurations for the Nifty 50 Scenario Engine.
"""

from enum import Enum
from dataclasses import dataclass
from typing import Dict, Any, List


class MarketRegime(str, Enum):
    """Core market regimes based on VIX, PCR, OI, and IV Skew."""
    STRONG_BULLISH = "STRONG_BULLISH"
    BULLISH_MOMENTUM = "BULLISH_MOMENTUM"
    BULLISH_BREAKOUT = "BULLISH_BREAKOUT"
    BULLISH_TRENDING = "BULLISH_TRENDING"
    LOW_VOL_RANGEBOUND = "LOW_VOL_RANGEBOUND"
    RANGE_BOUND_LOW_IV = "RANGE_BOUND_LOW_IV"
    RANGE_BOUND_HIGH_IV = "RANGE_BOUND_HIGH_IV"
    BEARISH_MOMENTUM = "BEARISH_MOMENTUM"
    BEARISH_BREAKDOWN = "BEARISH_BREAKDOWN"
    STRONG_BEARISH = "STRONG_BEARISH"
    HIGH_VOL_CRASH = "HIGH_VOL_CRASH"


class SignalDirection(str, Enum):
    """Signal direction for trades."""
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    NO_TRADE = "NO_TRADE"


class TrendDirection(str, Enum):
    """Trend Directional bias."""
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class StrategyType(str, Enum):
    """Institutional Option Strategy archetypes."""
    LONG_CALL = "LONG_CALL"
    LONG_CALL_ATM = "LONG_CALL_ATM"
    LONG_CALL_OTM_MOMENTUM = "LONG_CALL_OTM_MOMENTUM"
    LONG_PUT = "LONG_PUT"
    LONG_PUT_ATM = "LONG_PUT_ATM"
    LONG_STRADDLE = "LONG_STRADDLE"
    LONG_STRANGLE = "LONG_STRANGLE"
    BULL_CALL_SPREAD = "BULL_CALL_SPREAD"
    BEAR_PUT_SPREAD = "BEAR_PUT_SPREAD"
    SHORT_STRADDLE = "SHORT_STRADDLE"
    SHORT_STRANGLE = "SHORT_STRANGLE"
    IRON_CONDOR = "IRON_CONDOR"
    IRON_FLY = "IRON_FLY"
    CALL_CALENDAR = "CALL_CALENDAR"
    PUT_CALENDAR = "PUT_CALENDAR"
    CALL_RATIO_SPREAD = "CALL_RATIO_SPREAD"
    PUT_RATIO_SPREAD = "PUT_RATIO_SPREAD"
    NO_TRADE = "NO_TRADE"


class OptionType(str, Enum):
    """Option Contract Types."""
    CE = "CE"
    PE = "PE"
    CALL = "CE"
    PUT = "PE"


class ConfluenceTier(str, Enum):
    """Confluence conviction tiers."""
    VERY_HIGH = "VERY_HIGH"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    WEAK = "WEAK"


class IVRegime(str, Enum):
    """Implied Volatility Regime types."""
    LOW_VOLATILITY = "LOW_VOLATILITY"
    NORMAL_VOLATILITY = "NORMAL_VOLATILITY"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    EXTREME_VOLATILITY = "EXTREME_VOLATILITY"


# Nifty 50 Instrument Constants
NIFTY_LOT_SIZE: int = 50
DEFAULT_LOT_SIZE: int = NIFTY_LOT_SIZE
NIFTY_STRIKE_STEP: int = 50
RISK_FREE_RATE: float = 0.07  # RBI benchmark 10Y approx ~ 7%
DEFAULT_RISK_FREE_RATE: float = RISK_FREE_RATE
TRADING_DAYS_PER_YEAR: int = 252

GEX_POSITIVE_PINNING_REGIME: str = "LONG_GAMMA_PINNING"
GEX_NEGATIVE_MOMENTUM_REGIME: str = "SHORT_GAMMA_VOLATILE"
NIFTY_CONFIG: Dict[str, Any] = {
    "lot_size": NIFTY_LOT_SIZE,
    "strike_step": NIFTY_STRIKE_STEP,
    "risk_free_rate": RISK_FREE_RATE,
}

# Regime Classification Thresholds
PCR_OVERBOUGHT: float = 1.35
PCR_BULLISH_MIN: float = 1.10
PCR_NEUTRAL_MIN: float = 0.85
PCR_BEARISH_MAX: float = 0.85
PCR_OVERSOLD: float = 0.60

VIX_LOW_THRESHOLD: float = 12.5
VIX_NORMAL_MIN: float = 12.5
VIX_NORMAL_MAX: float = 17.5
VIX_HIGH_THRESHOLD: float = 17.5
VIX_EXTREME_THRESHOLD: float = 24.0

IV_PERCENTILE_LOW: float = 25.0
IV_PERCENTILE_HIGH: float = 70.0
IV_PERCENTILE_EXTREME: float = 85.0

# Confluence Scoring Thresholds
MIN_CONFLUENCE_BUY: float = 75.0
CONFLUENCE_HIGH_CONVICTION: float = 75.0
CONFLUENCE_MEDIUM_CONVICTION: float = 55.0
CONFLUENCE_LOW_CONVICTION: float = 40.0

PCR_BULLISH_THRESHOLD: float = 1.10
PCR_BEARISH_THRESHOLD: float = 0.85

IV_RANK_CHEAP: float = 25.0
IV_RANK_EXPENSIVE: float = 70.0
IV_RANK_LOW_THRESH: float = 20.0
IV_RANK_HIGH_THRESH: float = 60.0
IV_RANK_EXTREME_THRESH: float = 80.0

INDIA_VIX_LOW: float = 12.5
INDIA_VIX_HIGH: float = 17.5
INDIA_VIX_PANIC: float = 24.0

STOP_LOSS_PCT_DEFAULT: float = 0.30
TARGET_PCT_DEFAULT: float = 0.60
CONFLUENCE_BUY_THRESHOLD: float = 55.0
CONFLUENCE_HIGH_CONFIDENCE_THRESHOLD: float = 75.0
IV_RANK_LOW_THRESHOLD: float = 25.0
IV_RANK_HIGH_THRESHOLD: float = 70.0

# Risk Management Constants
DEFAULT_MAX_PORTFOLIO_HEAT: float = 0.06  # Max 6% portfolio risk at any time
MAX_SINGLE_TRADE_RISK: float = 0.02       # Max 2% capital per trade
KELLY_FRACTION: float = 0.5               # Half Kelly for institutional safety
MIN_RISK_REWARD_RATIO: float = 1.5        # Minimum R:R for option buying
SLIPPAGE_TOLERANCE_PCT: float = 0.005     # 0.5% slippage allowance


@dataclass
class TradingConfig:
    """Master configuration dataclass for scenario engine execution."""
    nifty_lot_size: int = NIFTY_LOT_SIZE
    lot_size: int = NIFTY_LOT_SIZE
    strike_step: int = NIFTY_STRIKE_STEP
    risk_free_rate: float = RISK_FREE_RATE
    capital: float = 100_000.0
    max_portfolio_heat: float = DEFAULT_MAX_PORTFOLIO_HEAT
    max_single_risk: float = MAX_SINGLE_TRADE_RISK
    kelly_fraction: float = KELLY_FRACTION
    min_rr: float = MIN_RISK_REWARD_RATIO
    pcr_overbought: float = PCR_OVERBOUGHT
    pcr_oversold: float = PCR_OVERSOLD
    vix_low: float = VIX_LOW_THRESHOLD
    vix_high: float = VIX_HIGH_THRESHOLD


@dataclass(frozen=True)
class OptionBuyingFilter:
    """Filter criteria for option buying."""
    min_delta: float = 0.40
    max_delta: float = 0.55
    max_theta_decay_pct: float = 0.05
    min_dte: int = 1


@dataclass(frozen=True)
class RiskParameters:
    """Institutional risk parameters."""
    max_portfolio_heat: float = DEFAULT_MAX_PORTFOLIO_HEAT
    max_trade_risk_pct: float = MAX_SINGLE_TRADE_RISK
    kelly_fraction: float = KELLY_FRACTION
    min_rr_ratio: float = MIN_RISK_REWARD_RATIO


@dataclass
class EngineConfig:
    """Legacy EngineConfig alias for TradingConfig."""
    nifty_lot_size: int = NIFTY_LOT_SIZE
    lot_size: int = NIFTY_LOT_SIZE
    strike_step: int = NIFTY_STRIKE_STEP
    risk_free_rate: float = RISK_FREE_RATE
    capital: float = 100_000.0
    max_portfolio_heat: float = DEFAULT_MAX_PORTFOLIO_HEAT
    max_single_risk: float = MAX_SINGLE_TRADE_RISK
    kelly_fraction: float = KELLY_FRACTION
    min_rr: float = MIN_RISK_REWARD_RATIO
    pcr_overbought: float = PCR_OVERBOUGHT
    pcr_oversold: float = PCR_OVERSOLD
    vix_low: float = VIX_LOW_THRESHOLD
    vix_high: float = VIX_HIGH_THRESHOLD


DEFAULT_CONFIG = TradingConfig()
Config = TradingConfig

# Dict Configurations for all Regimes
REGIME_CONFIGS: Dict[MarketRegime, Dict[str, Any]] = {
    MarketRegime.STRONG_BULLISH: {
        "primary_strategy": StrategyType.LONG_CALL,
        "risk_multiplier": 1.25,
        "description": "High directional bullish momentum."
    },
    MarketRegime.BULLISH_BREAKOUT: {
        "primary_strategy": StrategyType.LONG_CALL_ATM,
        "risk_multiplier": 1.25,
        "description": "Explosive bullish breakout regime."
    },
    MarketRegime.BULLISH_TRENDING: {
        "primary_strategy": StrategyType.BULL_CALL_SPREAD,
        "risk_multiplier": 1.0,
        "description": "Steady upward trend."
    },
    MarketRegime.BULLISH_MOMENTUM: {
        "primary_strategy": StrategyType.BULL_CALL_SPREAD,
        "risk_multiplier": 1.0,
        "description": "Steady upward trend with controlled IV."
    },
    MarketRegime.LOW_VOL_RANGEBOUND: {
        "primary_strategy": StrategyType.NO_TRADE,
        "risk_multiplier": 0.5,
        "description": "Low volatility chop."
    },
    MarketRegime.RANGE_BOUND_LOW_IV: {
        "primary_strategy": StrategyType.LONG_STRADDLE,
        "risk_multiplier": 0.75,
        "description": "Low volatility compression."
    },
    MarketRegime.RANGE_BOUND_HIGH_IV: {
        "primary_strategy": StrategyType.IRON_CONDOR,
        "risk_multiplier": 0.5,
        "description": "High IV rangebound regime."
    },
    MarketRegime.BEARISH_MOMENTUM: {
        "primary_strategy": StrategyType.BEAR_PUT_SPREAD,
        "risk_multiplier": 1.0,
        "description": "Steady downward trend."
    },
    MarketRegime.BEARISH_BREAKDOWN: {
        "primary_strategy": StrategyType.LONG_PUT_ATM,
        "risk_multiplier": 1.25,
        "description": "High VIX bearish breakdown."
    },
    MarketRegime.STRONG_BEARISH: {
        "primary_strategy": StrategyType.LONG_PUT,
        "risk_multiplier": 1.25,
        "description": "Panic sell-off regime."
    },
    MarketRegime.HIGH_VOL_CRASH: {
        "primary_strategy": StrategyType.LONG_PUT_ATM,
        "risk_multiplier": 1.5,
        "description": "Tail risk crash regime."
    },
}

GEX_CONFIG: Dict[str, Any] = {
    "strike_range_multiplier": 0.05,
    "gamma_threshold": 100000.0,
    "zero_gamma_tolerance": 50.0,
}

PCR_CONFIG: Dict[str, Any] = {
    "overbought": PCR_OVERBOUGHT,
    "oversold": PCR_OVERSOLD,
    "bullish_min": PCR_BULLISH_MIN,
    "bearish_max": PCR_BEARISH_MAX,
}

IV_CONFIG: Dict[str, Any] = {
    "percentile_low": IV_PERCENTILE_LOW,
    "percentile_high": IV_PERCENTILE_HIGH,
    "percentile_extreme": IV_PERCENTILE_EXTREME,
}

CONFLUENCE_WEIGHTS: Dict[str, float] = {
    "macro_trend": 0.35,
    "tactical_momentum": 0.30,
    "pcr_sentiment": 0.15,
    "gex_structure": 0.10,
    "iv_skew": 0.10,
}
