"""
confluence_scorer.py - Institutional-Grade Multi-Factor Confluence Engine
=========================================================================
Calculates a robust 0-100 confluence score across Technical, Derivatives,
Volatility, and Multi-Timeframe dimensions for Nifty 50 option trading.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import numpy as np

from config import (
    CONFLUENCE_WEIGHTS,
    MIN_CONFLUENCE_BUY,
    PCR_BULLISH_THRESHOLD,
    PCR_BEARISH_THRESHOLD,
    IV_RANK_EXPENSIVE,
    IV_RANK_CHEAP,
    INDIA_VIX_HIGH,
    INDIA_VIX_PANIC,
    INDIA_VIX_LOW,
    ConfluenceTier,
)


@dataclass
class TimeframeSignal:
    """Represents directional trend & momentum on a specific timeframe."""
    timeframe: str           # e.g., '5m', '15m', '1h', '1d'
    ema_trend: int           # +1 (bullish), -1 (bearish), 0 (neutral)
    rsi_value: float         # 0 - 100
    vwap_position: int       # +1 (above VWAP), -1 (below VWAP), 0 (at VWAP)
    supertrend_dir: int = 0  # +1 (bullish), -1 (bearish)
    price_action_structure: str = "SIDEWAYS" # 'HH_HL', 'LH_LL', 'SIDEWAYS'


@dataclass
class ConfluenceFactor:
    """Individual factor input for confluence scoring."""
    name: str
    weight: float
    score: float
    description: str = ""


@dataclass
class ConfluenceSubScores:
    """Breakdown of individual component scores (each normalized 0-100)."""
    derivatives_positioning_score: float  # PCR, OI build-up, GEX posture
    volatility_premium_score: float       # IV Rank, IV Skew, VIX dynamics
    multi_timeframe_score: float          # Alignment across 5m, 15m, 1h, 1D
    orderflow_microstructure_score: float # VWAP, Gamma Flip distance, Wall support/resist


@dataclass
class ConfluenceResult:
    """Final output structure of the Confluence Scoring Engine."""
    total_score: float                     # Composite score: 0.0 to 100.0
    directional_bias: str                  # 'BULLISH', 'BEARISH', 'NEUTRAL'
    conviction_level: str                  # 'VERY_HIGH', 'HIGH', 'MODERATE', 'LOW'
    trade_permission: str                  # 'ALLOWED_BUY', 'ALLOWED_SPREAD', 'FORBIDDEN'
    sub_scores: Optional[ConfluenceSubScores] = None
    factor_contributions: Dict[str, float] = field(default_factory=dict)
    bullish_evidence: List[str] = field(default_factory=list)
    bearish_evidence: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def composite_score(self) -> float:
        return self.total_score

    @property
    def tier(self) -> str:
        return self.conviction_level

    @property
    def direction(self) -> str:
        return self.directional_bias

    @property
    def is_actionable(self) -> bool:
        return self.total_score >= 55.0


class ConfluenceScorer:
    """
    Evaluates overall quantitative confluence to filter low-probability setups
    and size option buying/selling opportunities.
    """

    def __init__(self, custom_weights: Optional[Dict[str, float]] = None):
        """
        Initialize Confluence Scorer with weights from config or custom overrides.
        """
        self.weights = custom_weights or CONFLUENCE_WEIGHTS
        # Normalize weights to sum to 1.0
        total_w = sum(self.weights.values())
        if total_w > 0:
            self.weights = {k: v / total_w for k, v in self.weights.items()}

    def evaluate_derivatives_confluence(
        self,
        pcr_val: float,
        pcr_momentum: float,
        spot_price: float,
        call_wall: float,
        put_wall: float,
        gamma_flip_level: float,
        is_positive_gamma: bool,
    ) -> tuple[float, str, List[str], List[str]]:
        """
        Scores derivatives positioning (PCR, OI Walls, Gamma Flip).
        Returns: (score_0_100, directional_bias, bullish_notes, bearish_notes)
        """
        score = 50.0
        bullish_notes = []
        bearish_notes = []
        bias_points = 0.0  # > 0 bullish, < 0 bearish

        # 1. PCR Level Evaluation
        if pcr_val >= PCR_BULLISH_THRESHOLD:
            score += 15.0
            bias_points += 2.0
            bullish_notes.append(f"PCR is elevated ({pcr_val:.2f}) indicating heavy put writing support.")
        elif pcr_val <= PCR_BEARISH_THRESHOLD:
            score += 15.0
            bias_points -= 2.0
            bearish_notes.append(f"PCR is depressed ({pcr_val:.2f}) indicating call resistance.")
        else:
            score += 5.0  # Neutral zone

        # 2. PCR Momentum / Trend
        if pcr_momentum > 0.05:
            score += 10.0
            bias_points += 1.5
            bullish_notes.append(f"PCR 5-period slope is bullish (+{pcr_momentum:.2f})")
        elif pcr_momentum < -0.05:
            score += 10.0
            bias_points -= 1.5
            bearish_notes.append(f"PCR 5-period slope is bearish ({pcr_momentum:.2f})")

        # 3. Gamma Flip Proximity & Regime
        dist_to_flip = (spot_price - gamma_flip_level) / spot_price if spot_price > 0 else 0.0
        if is_positive_gamma:
            # Mean reverting market, lower directional follow-through
            if dist_to_flip > 0.005:
                bullish_notes.append("Trading well above Gamma Flip in stable positive gamma zone.")
                bias_points += 0.5
            else:
                bearish_notes.append("Approaching Gamma Flip level from above; watch for volatility expansion.")
        else:
            # Negative gamma / Volatility accelerator
            score += 10.0  # Favorable for option buyers due to momentum expansion
            if dist_to_flip < 0:
                bias_points -= 1.5
                bearish_notes.append("Trading in negative gamma regime below flip: downside acceleration likely.")
            else:
                bias_points += 1.5
                bullish_notes.append("Short gamma squeeze territory above flip.")

        # 4. Proximity to OI Walls
        dist_to_call_wall = (call_wall - spot_price) / spot_price if spot_price > 0 else 0.0
        dist_to_put_wall = (spot_price - put_wall) / spot_price if spot_price > 0 else 0.0

        if 0 < dist_to_call_wall < 0.004:
            bearish_notes.append(f"Near major Call Wall resistance @ {call_wall:.0f} (capped upside).")
            bias_points -= 1.0
        elif 0 < dist_to_put_wall < 0.004:
            bullish_notes.append(f"Near major Put Wall support @ {put_wall:.0f} (cushioned downside).")
            bias_points += 1.0

        # Determine directional bias
        if bias_points >= 1.5:
            derivatives_bias = "BULLISH"
        elif bias_points <= -1.5:
            derivatives_bias = "BEARISH"
        else:
            derivatives_bias = "NEUTRAL"

        final_subscore = max(10.0, min(100.0, score))
        return final_subscore, derivatives_bias, bullish_notes, bearish_notes

    def evaluate_volatility_confluence(
        self,
        vix: float,
        iv_rank: float,
        iv_percentile: float,
        iv_skew_25d: float,
    ) -> tuple[float, str, List[str], List[str]]:
        """
        Scores IV and VIX environment for option buying suitability.
        """
        score = 50.0
        bullish_notes = []
        bearish_notes = []
        bias_points = 0.0

        # 1. IV Rank scoring for option buyers (Lower IV rank = Cheaper options = Higher score for buyers)
        if iv_rank < IV_RANK_CHEAP:
            score += 25.0  # Great for pure option buying (cheap gamma/vega)
            bullish_notes.append(f"IV Rank is low ({iv_rank:.1f}%), option premiums are structurally cheap.")
        elif iv_rank > IV_RANK_EXPENSIVE:
            score -= 15.0  # Options are overpriced, IV crush risk
            bearish_notes.append(f"IV Rank is elevated ({iv_rank:.1f}%), high risk of IV crush for naked buyers.")
        else:
            score += 10.0  # Fair value

        # 2. VIX Regime context
        if vix < INDIA_VIX_LOW:
            score += 10.0
            bullish_notes.append(f"India VIX is low ({vix:.2f}); range expansion / breakout explosive potential.")
        elif vix > INDIA_VIX_PANIC:
            score += 15.0  # High gamma velocity, but spreads preferred
            bearish_notes.append(f"India VIX in extreme panic zone ({vix:.2f}); naked buying vulnerable to sudden crush.")
        elif vix > INDIA_VIX_HIGH:
            score += 5.0

        # 3. IV Skew (25-delta Put IV - Call IV)
        if iv_skew_25d > 3.0:
            # High put skew -> Panic / protective hedging or heavy downside bet
            bias_points -= 1.0
            bearish_notes.append(f"25D Put IV Skew is steep (+{iv_skew_25d:.2f}%), market pricing heavy downside risk.")
        elif iv_skew_25d < -1.0:
            # Call skew -> Aggressive upside speculative demand
            bias_points += 1.0
            bullish_notes.append(f"Call IV Skew is rich ({iv_skew_25d:.2f}%), upside FOMO call buying active.")

        bias = "BULLISH" if bias_points > 0.5 else ("BEARISH" if bias_points < -0.5 else "NEUTRAL")
        final_subscore = max(10.0, min(100.0, score))
        return final_subscore, bias, bullish_notes, bearish_notes

    def evaluate_multi_timeframe_alignment(
        self, timeframes: List[TimeframeSignal]
        ) -> tuple[float, str, List[str], List[str]]:
        """
        Assesses trend alignment across multiple timeframes (e.g. 5m, 15m, 1h, Daily).
        """
        if not timeframes:
            return 50.0, "NEUTRAL", [], ["No timeframe signals supplied."]

        bullish_count = 0
        bearish_count = 0
        bullish_notes = []
        bearish_notes = []

        for tf in timeframes:
            tf_bias = 0
            if tf.ema_trend > 0:
                tf_bias += 1
            elif tf.ema_trend < 0:
                tf_bias -= 1

            if tf.vwap_position > 0:
                tf_bias += 1
            elif tf.vwap_position < 0:
                tf_bias -= 1

            if tf.rsi_value > 55.0:
                tf_bias += 1
            elif tf.rsi_value < 45.0:
                tf_bias -= 1

            if tf.supertrend_dir > 0:
                tf_bias += 1
            elif tf.supertrend_dir < 0:
                tf_bias -= 1

            if tf.price_action_structure == "HH_HL":
                tf_bias += 1
            elif tf.price_action_structure == "LH_LL":
                tf_bias -= 1

            if tf_bias >= 2:
                bullish_count += 1
                bullish_notes.append(f"{tf.timeframe} alignment is Bullish (RSI: {tf.rsi_value:.1f}, VWAP: +{tf.vwap_position})")
            elif tf_bias <= -2:
                bearish_count += 1
                bearish_notes.append(f"{tf.timeframe} alignment is Bearish (RSI: {tf.rsi_value:.1f}, VWAP: {tf.vwap_position})")

        total_tfs = len(timeframes)
        agreement_ratio = max(bullish_count, bearish_count) / total_tfs
        score = agreement_ratio * 100.0

        if bullish_count > bearish_count and bullish_count >= 2:
            overall_bias = "BULLISH"
        elif bearish_count > bullish_count and bearish_count >= 2:
            overall_bias = "BEARISH"
        else:
            overall_bias = "NEUTRAL"

        return float(np.clip(score, 10.0, 100.0)), overall_bias, bullish_notes, bearish_notes

    def evaluate_orderflow_microstructure(
        self,
        spot_price: float,
        vwap: float,
        opening_range_high: float,
        opening_range_low: float,
        cumulative_delta: float = 0.0,
    ) -> tuple[float, str, List[str], List[str]]:
        """
        Scores intraday microstructure: VWAP proximity, Opening Range breakouts, Delta.
        """
        score = 50.0
        bullish_notes = []
        bearish_notes = []
        bias_points = 0.0

        # 1. VWAP relationship
        if spot_price > vwap:
            dist_vwap_pct = (spot_price - vwap) / vwap * 100.0
            score += 15.0
            bias_points += 1.5
            bullish_notes.append(f"Trading {dist_vwap_pct:.2f}% above Intraday VWAP (Buyers in control).")
        elif spot_price < vwap:
            dist_vwap_pct = (vwap - spot_price) / vwap * 100.0
            score += 15.0
            bias_points -= 1.5
            bearish_notes.append(f"Trading {dist_vwap_pct:.2f}% below Intraday VWAP (Sellers in control).")

        # 2. Opening Range Breakout (ORB)
        if spot_price > opening_range_high:
            score += 15.0
            bias_points += 1.5
            bullish_notes.append(f"Breakout above Initial Balance High ({opening_range_high:.0f}).")
        elif spot_price < opening_range_low:
            score += 15.0
            bias_points -= 1.5
            bearish_notes.append(f"Breakdown below Initial Balance Low ({opening_range_low:.0f}).")
        else:
            score -= 5.0  # Inside opening range (chop)

        # 3. Cumulative Delta confirmation
        if cumulative_delta > 0:
            bias_points += 0.5
            bullish_notes.append("Positive cumulative bid-ask delta.")
        elif cumulative_delta < 0:
            bias_points -= 0.5
            bearish_notes.append("Negative cumulative bid-ask delta.")

        bias = "BULLISH" if bias_points >= 1.0 else ("BEARISH" if bias_points <= -1.0 else "NEUTRAL")
        final_subscore = max(10.0, min(100.0, score))
        return final_subscore, bias, bullish_notes, bearish_notes

    def calculate_confluence_score(
        self,
        spot_price: float,
        pcr_val: float,
        pcr_momentum: float,
        call_wall: float,
        put_wall: float,
        gamma_flip_level: float,
        is_positive_gamma: bool,
        vix: float,
        iv_rank: float,
        iv_percentile: float,
        iv_skew_25d: float,
        timeframes: List[TimeframeSignal],
        vwap: float,
        opening_range_high: float,
        opening_range_low: float,
        cumulative_delta: float = 0.0,
    ) -> ConfluenceResult:
        """
        Aggregates all sub-modules into a final institutional ConfluenceResult.
        """
        warnings = []

        # Sub-score evaluations
        deriv_score, deriv_bias, deriv_bull, deriv_bear = self.evaluate_derivatives_confluence(
            pcr_val=pcr_val,
            pcr_momentum=pcr_momentum,
            spot_price=spot_price,
            call_wall=call_wall,
            put_wall=put_wall,
            gamma_flip_level=gamma_flip_level,
            is_positive_gamma=is_positive_gamma,
        )

        vol_score, vol_bias, vol_bull, vol_bear = self.evaluate_volatility_confluence(
            vix=vix,
            iv_rank=iv_rank,
            iv_percentile=iv_percentile,
            iv_skew_25d=iv_skew_25d,
        )

        mtf_score, mtf_bias, mtf_bull, mtf_bear = self.evaluate_multi_timeframe_alignment(
            timeframes=timeframes
        )

        micro_score, micro_bias, micro_bull, micro_bear = self.evaluate_orderflow_microstructure(
            spot_price=spot_price,
            vwap=vwap,
            opening_range_high=opening_range_high,
            opening_range_low=opening_range_low,
            cumulative_delta=cumulative_delta,
        )

        # Weighted Composite Score
        w_deriv = self.weights.get("derivatives_positioning", 0.35)
        w_mtf = self.weights.get("multi_timeframe", 0.30)
        w_vol = self.weights.get("volatility_regime", 0.20)
        w_micro = self.weights.get("orderflow_microstructure", 0.15)

        composite = (
            (deriv_score * w_deriv)
            + (mtf_score * w_mtf)
            + (vol_score * w_vol)
            + (micro_score * w_micro)
        )
        composite = round(float(np.clip(composite, 0.0, 100.0)), 2)

        # Aggregate bias votes
        biases = [deriv_bias, mtf_bias, micro_bias]
        bull_votes = biases.count("BULLISH")
        bear_votes = biases.count("BEARISH")

        if bull_votes > bear_votes and bull_votes >= 2:
            overall_bias = "BULLISH"
        elif bear_votes > bull_votes and bear_votes >= 2:
            overall_bias = "BEARISH"
        else:
            overall_bias = "NEUTRAL"

        # Check for conflicting signals
        if deriv_bias != "NEUTRAL" and mtf_bias != "NEUTRAL" and deriv_bias != mtf_bias:
            warnings.append(f"Conflict: Derivatives bias is {deriv_bias} while Multi-Timeframe is {mtf_bias}.")
            composite = max(0.0, composite - 15.0)  # Penalize contradictory data

        if iv_rank > IV_RANK_EXPENSIVE:
            warnings.append(f"Caution: High IV Rank ({iv_rank:.1f}%) warrants Debit Spreads over naked single-leg buys.")

        # Conviction rating
        if composite >= 80.0:
            conviction = "VERY_HIGH"
        elif composite >= 65.0:
            conviction = "HIGH"
        elif composite >= 50.0:
            conviction = "MODERATE"
        else:
            conviction = "LOW"

        # Trade Permission Decision
        if composite >= MIN_CONFLUENCE_BUY and overall_bias != "NEUTRAL":
            if iv_rank > IV_RANK_EXPENSIVE:
                trade_perm = "ALLOWED_SPREAD"
            else:
                trade_perm = "ALLOWED_BUY"
        elif composite >= 50.0:
            trade_perm = "ALLOWED_SPREAD"
        else:
            trade_perm = "FORBIDDEN"

        sub_scores = ConfluenceSubScores(
            derivatives_positioning_score=round(deriv_score, 2),
            volatility_premium_score=round(vol_score, 2),
            multi_timeframe_score=round(mtf_score, 2),
            orderflow_microstructure_score=round(micro_score, 2),
        )

        contributions = {
            "derivatives_positioning": round(deriv_score * w_deriv, 2),
            "multi_timeframe": round(mtf_score * w_mtf, 2),
            "volatility_regime": round(vol_score * w_vol, 2),
            "orderflow_microstructure": round(micro_score * w_micro, 2),
        }

        all_bullish = deriv_bull + vol_bull + mtf_bull + micro_bull
        all_bearish = deriv_bear + vol_bear + mtf_bear + micro_bear

        return ConfluenceResult(
            total_score=composite,
            directional_bias=overall_bias,
            conviction_level=conviction,
            trade_permission=trade_perm,
            sub_scores=sub_scores,
            factor_contributions=contributions,
            bullish_evidence=all_bullish,
            bearish_evidence=all_bearish,
            warnings=warnings,
        )

    def calculate_score(self, factors: List[ConfluenceFactor]) -> ConfluenceResult:
        """
        Calculate score from a list of ConfluenceFactors for testing.
        """
        total_weight = sum(f.weight for f in factors)
        score = 0.0
        if total_weight > 0:
            score = sum((f.score * f.weight) for f in factors) / total_weight
        else:
            score = sum(f.score for f in factors) / len(factors) if factors else 0.0
            
        if score >= 80.0:
            tier = ConfluenceTier.VERY_HIGH
        elif score >= 65.0:
            tier = ConfluenceTier.HIGH
        elif score >= 50.0:
            tier = ConfluenceTier.MEDIUM
        else:
            tier = ConfluenceTier.LOW
            
        return ConfluenceResult(
            total_score=score,
            directional_bias="BULLISH" if score >= 50 else "BEARISH",
            conviction_level=tier,
            trade_permission="ALLOWED_BUY" if score >= 55 else "FORBIDDEN"
        )
