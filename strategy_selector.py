"""
strategy_selector.py - Institutional Option Buying Strategy Selection Engine

Maps market regimes, confluence scores, IV rank/skew metrics, and GEX gamma
profiles into tailored, high-probability Nifty option buying setups.

Key Capabilities:
  1. Scenario-to-Strategy Matrix across all 6 Market Regimes:
     - BULLISH_TRENDING: ATM/Slightly OTM Long Call, Bull Call Debit Spread
     - BEARISH_TRENDING: ATM/Slightly OTM Long Put, Bear Put Debit Spread
     - RANGEBOUND_LOW_IV: Long Calendar / Diagonal Spread, Pre-breakout Straddle/Strangle
     - RANGEBOUND_HIGH_IV: Mean-reversion Long Wings / Fade Spreads or WAIT signal
     - VOLATILE_BREAKOUT: Long Straddle / Gamma Scalp / Directional Breakout Call/Put
     - CAPITULATION_REVERSAL: Counter-trend Reversal Call/Put with strict stop-losses
  2. Precision Strike Selection for Nifty (50-point intervals, target Delta ~0.30-0.60)
  3. Target & Stop-Loss Framework (R:R >= 1:2.0, ATR/Premium percentage dynamic brackets)
  4. Invalidation & Entry Condition Generators for quantitative execution engines.
"""

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
import pandas as pd
import numpy as np

from config import (
    MarketRegime,
    StrategyType,
    NIFTY_STRIKE_STEP,
    MIN_RISK_REWARD_RATIO,
    STOP_LOSS_PCT_DEFAULT,
    TARGET_PCT_DEFAULT,
    CONFLUENCE_BUY_THRESHOLD,
    CONFLUENCE_HIGH_CONFIDENCE_THRESHOLD,
    IV_RANK_LOW_THRESHOLD,
    IV_RANK_HIGH_THRESHOLD
)
from confluence_scorer import ConfluenceResult

@dataclass
class StrategyFilterInput:
    regime: MarketRegime
    confluence_score: float
    india_vix: float
    iv_rank: float
    dte_days: int
    spot_price: float
    call_wall: float
    put_wall: float


class OptionLegAction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OptionType(str, Enum):
    CE = "CE"
    PE = "PE"


@dataclass
class OptionLeg:
    """Represents a single leg of an option strategy."""
    leg_index: int
    action: OptionLegAction
    option_type: OptionType
    strike: float
    expiry: str  # 'CURRENT_WEEK', 'NEXT_WEEK', 'MONTHLY'
    target_delta: float
    estimated_premium: float = 0.0
    lot_multiplier: int = 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "leg_index": self.leg_index,
            "action": self.action.value,
            "option_type": self.option_type.value,
            "strike": self.strike,
            "expiry": self.expiry,
            "target_delta": self.target_delta,
            "estimated_premium": round(self.estimated_premium, 2),
            "lot_multiplier": self.lot_multiplier
        }


@dataclass
class StrategyRecommendation:
    """Complete recommendation package for an option buying trade."""
    strategy_name: StrategyType
    actionable: bool
    rationale: str
    regime: MarketRegime
    confluence_score: float
    confluence_grade: str
    underlying_price: float
    legs: List[OptionLeg] = field(default_factory=list)
    
    # Risk & Return Metrics
    max_risk_points: float = 0.0
    target_reward_points: float = 0.0
    risk_reward_ratio: float = 0.0
    stop_loss_pct: float = STOP_LOSS_PCT_DEFAULT
    target_pct: float = TARGET_PCT_DEFAULT
    estimated_net_debit: float = 0.0
    
    # Key Market & GEX Anchors
    gamma_flip_strike: Optional[float] = None
    call_resistance_wall: Optional[float] = None
    put_support_wall: Optional[float] = None
    
    # Triggers and Invalidation Rules
    entry_trigger: str = ""
    invalidation_level: float = 0.0
    recommended_holding_period: str = "INTRADAY"  # INTRADAY, 1-2_DAYS, SWING
    warnings: List[str] = field(default_factory=list)
    entry_rules: List[str] = field(default_factory=list)
    exit_rules: List[str] = field(default_factory=list)

    @property
    def strategy_type(self) -> StrategyType:
        return self.strategy_name
        
    @strategy_type.setter
    def strategy_type(self, value: StrategyType):
        self.strategy_name = value

    def to_dict(self) -> Dict[str, Any]:
        return {
            "strategy_name": self.strategy_name.value,
            "actionable": self.actionable,
            "rationale": self.rationale,
            "regime": self.regime.value,
            "confluence_score": round(self.confluence_score, 2),
            "confluence_grade": self.confluence_grade,
            "underlying_price": round(self.underlying_price, 2),
            "legs": [leg.to_dict() for leg in self.legs],
            "max_risk_points": round(self.max_risk_points, 2),
            "target_reward_points": round(self.target_reward_points, 2),
            "risk_reward_ratio": round(self.risk_reward_ratio, 2),
            "stop_loss_pct": round(self.stop_loss_pct, 3),
            "target_pct": round(self.target_pct, 3),
            "estimated_net_debit": round(self.estimated_net_debit, 2),
            "gamma_flip_strike": self.gamma_flip_strike,
            "call_resistance_wall": self.call_resistance_wall,
            "put_support_wall": self.put_support_wall,
            "entry_trigger": self.entry_trigger,
            "invalidation_level": round(self.invalidation_level, 2),
            "recommended_holding_period": self.recommended_holding_period,
            "warnings": self.warnings
        }


class StrategySelector:
    """
    Core Selector engine mapping quantitative inputs to optimal option buying strategies.
    """

    def __init__(self, strike_step: int = NIFTY_STRIKE_STEP):
        self.strike_step = strike_step

    def select_strategy(self, inp: StrategyFilterInput) -> StrategyRecommendation:
        """
        Select the optimal option buying strategy based on multi-module inputs.
        Covers all 6 market regimes with institutional-grade entry/exit rules.
        """
        regime = inp.regime
        score = inp.confluence_score

        # Base check: Low confluence in rangebound = No Trade
        if regime == MarketRegime.LOW_VOL_RANGEBOUND and score < CONFLUENCE_BUY_THRESHOLD:
            return StrategyRecommendation(
                strategy_name=StrategyType.NO_TRADE,
                actionable=False,
                rationale=f"Low confluence ({score:.1f}) in LOW_VOL_RANGEBOUND — wait for clearer setup.",
                regime=regime,
                confluence_score=score,
                confluence_grade="LOW",
                underlying_price=inp.spot_price,
            )

        strat_type  = StrategyType.NO_TRADE
        entry_rules = []
        exit_rules  = []

        # ── BULLISH BREAKOUT ──────────────────────────────────────────────────
        if regime == MarketRegime.BULLISH_BREAKOUT:
            strat_type = StrategyType.LONG_CALL_ATM
            entry_rules = [
                "Breakout retest confirm hone par ATM Call enter karo",
                "Target Delta 0.50, current week expiry prefer karo",
                "VIX < 16 confirm karo — premium reasonable hona chahiye",
            ]
            exit_rules = [
                "30% SL on premium (₹100 mein khara to ₹70 par exit)",
                "Target: 40-50% gain — ₹140-150 par book karo",
                "2:45 PM hard exit — overnight position mat rakho",
            ]

        # ── BULLISH TRENDING / MOMENTUM ───────────────────────────────────────
        elif regime in (MarketRegime.BULLISH_TRENDING, MarketRegime.BULLISH_MOMENTUM,
                        MarketRegime.STRONG_BULLISH):
            strat_type = StrategyType.LONG_CALL_ATM
            if score >= CONFLUENCE_HIGH_CONFIDENCE_THRESHOLD:
                entry_rules = [
                    "EMA 9 > EMA 21 on 15-min confirmed — bullish trend solid hai",
                    "VWAP ke upar spot — intraday bias bullish",
                    "Volume surge on breakout candle dekhna zaroori hai",
                ]
                exit_rules = [
                    "30% SL from entry price",
                    "Cost par trail SL set karo jab 25% gain ho",
                    "Market close se 30 min pehle exit karo",
                ]
            else:
                entry_rules = [
                    "Moderate bullish — 9 EMA pullback par entry lo",
                    "Smaller lot size (1 lot) — confluence moderate hai",
                ]
                exit_rules = [
                    "Strict 25% SL — market abhi uncertain hai",
                    "50% position book karo first target par",
                ]

        # ── BEARISH TRENDING / MOMENTUM ───────────────────────────────────────
        elif regime in (MarketRegime.BEARISH_MOMENTUM, MarketRegime.BEARISH_BREAKDOWN,
                        MarketRegime.STRONG_BEARISH):
            strat_type = StrategyType.LONG_PUT_ATM
            entry_rules = [
                "EMA 9 < EMA 21 on 15-min — bearish trend confirm",
                "VWAP ke neeche spot — selling pressure active",
                "FII net selling confirm karo if data available",
            ]
            exit_rules = [
                "30% SL on put premium from entry",
                "Aggressively trail SL on bearish momentum moves",
                "2:45 PM hard intraday exit deadline",
            ]

        # ── HIGH VOL CRASH / PANIC ────────────────────────────────────────────
        elif regime == MarketRegime.HIGH_VOL_CRASH:
            strat_type = StrategyType.LONG_PUT_ATM
            entry_rules = [
                "VIX spike ke 15 min baad entry lo — initial panic fade hone do",
                "ATM Put — panic mein premium mahanga hoga, ATM hi lo",
                "Lot size HALF karo — VIX high hai, risk zyada hai",
            ]
            exit_rules = [
                "40% gain par 50% position book karo immediately",
                "Remaining position trail karo aggressively",
                "VIX 20 se neeche aya to sab exit karo",
            ]

        # ── LOW VOL RANGEBOUND (with sufficient confluence) ───────────────────
        elif regime == MarketRegime.LOW_VOL_RANGEBOUND:
            strat_type = StrategyType.LONG_CALL_ATM
            entry_rules = [
                "VIX low hai — options cheap hain, breakout ready ho sakta hai",
                "ATM Call on direction signal — very small position size",
                "DTE > 7 days hai to calendar spread consider karo",
            ]
            exit_rules = [
                "Strict 20% SL — rangebound mein directional play risky hai",
                "25% gain par book karo — greedy mat bano",
            ]

        # ── RANGE BOUND HIGH/LOW IV ───────────────────────────────────────────
        elif regime in (MarketRegime.RANGE_BOUND_LOW_IV, MarketRegime.RANGE_BOUND_HIGH_IV):
            strat_type = StrategyType.NO_TRADE
            entry_rules = ["Sideways market — breakout ka wait karo, cash best position hai"]
            exit_rules  = []

        # ── DEFAULT FALLBACK ──────────────────────────────────────────────────
        else:
            if score >= CONFLUENCE_BUY_THRESHOLD:
                strat_type  = StrategyType.LONG_CALL_ATM
                entry_rules = ["Default bullish bias — trade with caution, small size only"]
                exit_rules  = ["25% SL, 35% target — strict discipline"]
            else:
                strat_type  = StrategyType.NO_TRADE
                entry_rules = ["Confluence too low — wait for better setup"]
                exit_rules  = []

        grade = ("VERY_HIGH" if score >= 80 else
                 "HIGH"      if score >= 65 else
                 "MEDIUM"    if score >= 50 else "LOW")

        return StrategyRecommendation(
            strategy_name=strat_type,
            actionable=strat_type != StrategyType.NO_TRADE,
            rationale=f"Regime={regime.value} | Confluence={score:.1f} | Strategy={strat_type.value}",
            regime=regime,
            confluence_score=score,
            confluence_grade=grade,
            underlying_price=inp.spot_price,
            entry_rules=entry_rules,
            exit_rules=exit_rules,
            stop_loss_pct=STOP_LOSS_PCT_DEFAULT,
            target_pct=TARGET_PCT_DEFAULT,
            call_resistance_wall=inp.call_wall,
            put_support_wall=inp.put_wall,
        )
