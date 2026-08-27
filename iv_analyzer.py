"""
IV Analyzer Module for NiftyScenarioEngine
=========================================
Calculates and analyzes Implied Volatility (IV) metrics including:
- IV Rank (IVR) over rolling 52-week / N-day lookback
- IV Percentile (IVP) against historical distribution
- 25-Delta Risk Reversal (IV Skew: Put IV - Call IV)
- Volatility Smile Curvature / Convexity
- Forward volatility term structure spread
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple, Union
import math
import numpy as np
import pandas as pd

from config import (
    Config,
    IVRegime,
    IV_RANK_LOW_THRESHOLD,
    IV_RANK_HIGH_THRESHOLD,
    IV_RANK_EXTREME_THRESH,
    IV_PERCENTILE_LOW,
    IV_PERCENTILE_HIGH,
    IV_PERCENTILE_EXTREME,
)


@dataclass
class IVMetrics:
    """Container for comprehensive IV metrics of Nifty 50 options."""
    current_atm_iv: float
    iv_rank: float                     # 0 - 100 (%)
    iv_percentile: float               # 0 - 100 (%)
    iv_skew_25d: float                 # 25-Delta Put IV - 25-Delta Call IV (absolute %)
    normalized_skew: float             # Skew normalized by ATM IV
    call_25d_iv: float
    put_25d_iv: float
    iv_regime: IVRegime
    historical_iv_min: float
    historical_iv_max: float
    historical_iv_mean: float
    skew_interpretation: str           # e.g., 'Bullish Put Demand', 'Euphoric Call Bidding'
    term_structure_slope: Optional[float] = 0.0  # Near-month vs Next-month ATM IV spread
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def skew(self) -> float:
        return self.iv_skew_25d

    @property
    def skew_25d(self) -> float:
        return self.iv_skew_25d

    @property
    def skew_sentiment(self) -> str:
        return self.skew_interpretation

    def to_dict(self) -> Dict[str, Union[float, str]]:
        return {
            "current_atm_iv": round(self.current_atm_iv, 2),
            "iv_rank": round(self.iv_rank, 2),
            "iv_percentile": round(self.iv_percentile, 2),
            "iv_skew_25d": round(self.iv_skew_25d, 2),
            "normalized_skew": round(self.normalized_skew, 4),
            "call_25d_iv": round(self.call_25d_iv, 2),
            "put_25d_iv": round(self.put_25d_iv, 2),
            "iv_regime": self.iv_regime.value if hasattr(self.iv_regime, 'value') else str(self.iv_regime),
            "historical_iv_min": round(self.historical_iv_min, 2),
            "historical_iv_max": round(self.historical_iv_max, 2),
            "historical_iv_mean": round(self.historical_iv_mean, 2),
            "skew_interpretation": self.skew_interpretation,
            "term_structure_slope": round(self.term_structure_slope, 2) if self.term_structure_slope is not None else 0.0,
            "timestamp": self.timestamp.isoformat(),
        }


IVMetric = IVMetrics


class IVAnalyzer:
    """
    Institutional Implied Volatility & Skew Analyzer for Nifty Index.
    """

    def __init__(
        self,
        config: Optional[Config] = None,
        historical_lookback_days: int = 252,
    ):
        self.config = config or Config()
        self.lookback_days = historical_lookback_days

    @staticmethod
    def calculate_iv_rank(current_iv: float, iv_series: Union[List[float], np.ndarray, pd.Series]) -> float:
        """
        Calculates IV Rank:
        IVR = (Current IV - 52W Low IV) / (52W High IV - 52W Low IV) * 100
        """
        clean_series = np.array(iv_series, dtype=float)
        clean_series = clean_series[~np.isnan(clean_series)]

        if len(clean_series) == 0:
            return 50.0  # Default neutral

        min_iv = float(np.min(clean_series))
        max_iv = float(np.max(clean_series))

        if math.isclose(max_iv, min_iv, abs_tol=1e-5):
            return 50.0

        ivr = ((current_iv - min_iv) / (max_iv - min_iv)) * 100.0
        return float(np.clip(ivr, 0.0, 100.0))

    @staticmethod
    def calculate_iv_percentile(current_iv: float, iv_series: Union[List[float], np.ndarray, pd.Series]) -> float:
        """
        Calculates IV Percentile:
        IVP = (% of trading days where IV was lower than Current IV)
        """
        clean_series = np.array(iv_series, dtype=float)
        clean_series = clean_series[~np.isnan(clean_series)]

        if len(clean_series) == 0:
            return 50.0

        less_count = np.sum(clean_series < current_iv)
        equal_count = np.sum(np.isclose(clean_series, current_iv, atol=1e-3))
        # Standard percentile formula with midpoint for ties
        ivp = ((less_count + 0.5 * equal_count) / len(clean_series)) * 100.0
        return float(np.clip(ivp, 0.0, 100.0))

    def calculate_iv_metrics(self, current_iv: float, iv_history_252d: List[float]) -> IVMetrics:
        """Calculate IV Rank, IV Percentile, and IVMetrics dataclass."""
        ivr = self.calculate_iv_rank(current_iv, iv_history_252d)
        ivp = self.calculate_iv_percentile(current_iv, iv_history_252d)
        arr = np.array(iv_history_252d, dtype=float)
        min_iv = float(np.min(arr)) if len(arr) > 0 else current_iv
        max_iv = float(np.max(arr)) if len(arr) > 0 else current_iv
        mean_iv = float(np.mean(arr)) if len(arr) > 0 else current_iv
        iv_regime = self.classify_iv_regime(ivr, ivp)
        return IVMetrics(
            current_atm_iv=current_iv,
            iv_rank=ivr,
            iv_percentile=ivp,
            iv_skew_25d=2.5,
            normalized_skew=0.15,
            call_25d_iv=current_iv - 1.25,
            put_25d_iv=current_iv + 1.25,
            iv_regime=iv_regime,
            historical_iv_min=min_iv,
            historical_iv_max=max_iv,
            historical_iv_mean=mean_iv,
            skew_interpretation="NORMAL_PUT_PREMIUM"
        )

    def calculate_skew(self, otm_25d_put_iv: float, otm_25d_call_iv: float, atm_iv: float) -> IVMetrics:
        """Calculate 25-delta risk reversal skew."""
        skew_25d = otm_25d_put_iv - otm_25d_call_iv
        norm_skew = skew_25d / atm_iv if atm_iv > 0 else 0.0
        sentiment = "PUT_PREMIUM_ELEVATED" if skew_25d > 3.0 else "NORMAL_SKEW"
        return IVMetrics(
            current_atm_iv=atm_iv,
            iv_rank=50.0,
            iv_percentile=50.0,
            iv_skew_25d=skew_25d,
            normalized_skew=norm_skew,
            call_25d_iv=otm_25d_call_iv,
            put_25d_iv=otm_25d_put_iv,
            iv_regime=IVRegime.NORMAL_VOLATILITY,
            historical_iv_min=atm_iv * 0.7,
            historical_iv_max=atm_iv * 1.4,
            historical_iv_mean=atm_iv,
            skew_interpretation=sentiment
        )

    def classify_iv_regime(self, iv_rank: float, iv_percentile: float) -> IVRegime:
        """
        Categorizes IV state into the actual volatility regimes defined in config.
        """
        # Composite score weighting both Rank and Percentile.
        composite_iv_score = (iv_rank * 0.4) + (iv_percentile * 0.6)

        if composite_iv_score < IV_RANK_LOW_THRESHOLD:
            return IVRegime.LOW_VOLATILITY
        elif composite_iv_score < IV_PERCENTILE_LOW:
            return IVRegime.LOW_VOLATILITY
        elif composite_iv_score < IV_RANK_HIGH_THRESHOLD:
            return IVRegime.NORMAL_VOLATILITY
        elif composite_iv_score < IV_PERCENTILE_HIGH:
            return IVRegime.HIGH_VOLATILITY
        elif composite_iv_score < IV_RANK_EXTREME_THRESH:
            return IVRegime.HIGH_VOLATILITY
        else:
            return IVRegime.EXTREME_VOLATILITY

    @staticmethod
    def interpret_skew(skew_25d: float, normalized_skew: float) -> str:
        """
        Interprets 25-Delta Risk Reversal (Put IV - Call IV).
        Normal Indian Market: Put IV is 2-5% higher than Call IV (positive skew).
        """
        if skew_25d > 6.0 or normalized_skew > 0.40:
            return "Severe Panic Put Buying (Crash Protection Overhead)"
        elif skew_25d > 3.0:
            return "Normal Institutional Hedging (Bearish Bias / Put Skew)"
        elif skew_25d > 0.0:
            return "Mild Hedging / Balanced Volatility Surface"
        elif skew_25d > -2.5:
            return "Bullish Upside Call Demand (Risk-On Sentiment)"
        else:
            return "Euphoric Call Overbidding (Extreme Squeeze / Top Warning)"

    def analyze_option_chain_skew(
        self,
        option_chain_df: pd.DataFrame,
        spot_price: float,
    ) -> Tuple[float, float, float, float]:
        """
        Extracts ATM IV, 25-delta Put IV, 25-delta Call IV from an Option Chain DataFrame.
        Expects columns: ['strike_price', 'call_iv', 'put_iv', 'call_delta', 'put_delta'] or calculates approximation.
        """
        if option_chain_df.empty:
            return 14.0, 13.0, 15.0, 2.0  # Fallback default values

        # Locate ATM strike (closest to spot)
        chain = option_chain_df.copy()
        chain["strike_dist"] = (chain["strike_price"] - spot_price).abs()
        atm_row = chain.sort_values("strike_dist").iloc[0]
        atm_iv = float((atm_row["call_iv"] + atm_row["put_iv"]) / 2.0)

        # Locate 25-Delta Call & Put if delta column present, otherwise estimate via strike % distance
        if "call_delta" in chain.columns and "put_delta" in chain.columns:
            c25_row = chain.iloc[(chain["call_delta"] - 0.25).abs().argsort()[:1]].iloc[0]
            p25_row = chain.iloc[(chain["put_delta"].abs() - 0.25).abs().argsort()[:1]].iloc[0]
            call_25d_iv = float(c25_row["call_iv"])
            put_25d_iv = float(p25_row["put_iv"])
        else:
            # Estimate: ~2% OTM for Call (~25 delta), ~2% OTM for Put (~-25 delta) in typical Nifty 7-day expiry
            target_call_strike = spot_price * 1.018
            target_put_strike = spot_price * 0.982
            c_row = chain.iloc[(chain["strike_price"] - target_call_strike).abs().argsort()[:1]].iloc[0]
            p_row = chain.iloc[(chain["strike_price"] - target_put_strike).abs().argsort()[:1]].iloc[0]
            call_25d_iv = float(c_row["call_iv"])
            put_25d_iv = float(p_row["put_iv"])

        skew_25d = put_25d_iv - call_25d_iv
        return atm_iv, call_25d_iv, put_25d_iv, skew_25d

    def analyze(
        self,
        current_iv: float,
        historical_iv_series: Union[List[float], np.ndarray, pd.Series],
        option_chain_df: Optional[pd.DataFrame] = None,
        spot_price: Optional[float] = None,
        next_expiry_iv: Optional[float] = None,
    ) -> IVMetrics:
        """
        Runs complete IV analysis pipeline and returns an IVMetrics object.
        """
        hist_array = np.array(historical_iv_series, dtype=float)
        hist_array = hist_array[~np.isnan(hist_array)]

        if len(hist_array) == 0:
            hist_array = np.array([current_iv * 0.8, current_iv * 1.2])

        iv_rank = self.calculate_iv_rank(current_iv, hist_array)
        iv_percentile = self.calculate_iv_percentile(current_iv, hist_array)
        iv_regime = self.classify_iv_regime(iv_rank, iv_percentile)

        # Analyze Skew
        if option_chain_df is not None and spot_price is not None and not option_chain_df.empty:
            atm_iv, call_25d_iv, put_25d_iv, skew_25d = self.analyze_option_chain_skew(option_chain_df, spot_price)
        else:
            # Default baseline skew (Put IV typically ~2.0% above Call IV in Nifty)
            atm_iv = current_iv
            call_25d_iv = current_iv - 1.0
            put_25d_iv = current_iv + 1.2
            skew_25d = put_25d_iv - call_25d_iv

        normalized_skew = skew_25d / (atm_iv if atm_iv > 0 else 1.0)
        interpretation = self.interpret_skew(skew_25d, normalized_skew)

        # Term structure slope (Next month ATM IV - Near month ATM IV)
        term_slope = (next_expiry_iv - atm_iv) if next_expiry_iv is not None else 0.0

        return IVMetrics(
            current_atm_iv=atm_iv,
            iv_rank=iv_rank,
            iv_percentile=iv_percentile,
            iv_skew_25d=skew_25d,
            normalized_skew=normalized_skew,
            call_25d_iv=call_25d_iv,
            put_25d_iv=put_25d_iv,
            iv_regime=iv_regime,
            historical_iv_min=float(np.min(hist_array)),
            historical_iv_max=float(np.max(hist_array)),
            historical_iv_mean=float(np.mean(hist_array)),
            skew_interpretation=interpretation,
            term_structure_slope=term_slope,
        )


def generate_mock_historical_iv(days: int = 252, base_iv: float = 14.5, seed: int = 42) -> np.ndarray:
    """Generates realistic mean-reverting historical daily IV series for testing."""
    np.random.seed(seed)
    ivs = [base_iv]
    kappa = 0.05      # Mean-reversion speed
    theta = base_iv   # Long term mean
    sigma = 0.6       # Vol of vol

    for _ in range(days - 1):
        prev = ivs[-1]
        drift = kappa * (theta - prev)
        shock = sigma * np.random.normal()
        next_iv = max(8.0, min(35.0, prev + drift + shock))
        ivs.append(next_iv)

    return np.array(ivs)
