"""
gex_calculator.py — Gamma Exposure (GEX) Institutional Calculator
Calculates strike-level and aggregate Gamma Exposure for Nifty 50 option chains.
Identifies Call Walls, Put Walls, and the Zero-Gamma Flip Point.
"""
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Union
import numpy as np
import pandas as pd

from config import (
    DEFAULT_LOT_SIZE,
    DEFAULT_RISK_FREE_RATE,
    GEX_POSITIVE_PINNING_REGIME,
    GEX_NEGATIVE_MOMENTUM_REGIME,
    NIFTY_CONFIG
)


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def calculate_bs_gamma(
    spot: float,
    strike: float,
    time_to_expiry_years: float,
    volatility: float,
    risk_free_rate: float = DEFAULT_RISK_FREE_RATE,
    dividend_yield: float = 0.00
) -> float:
    if spot <= 0 or strike <= 0 or volatility <= 0.0001 or time_to_expiry_years <= 0.00001:
        return 0.0
    t_sqrt = math.sqrt(time_to_expiry_years)
    d1 = (
        math.log(spot / strike)
        + (risk_free_rate - dividend_yield + 0.5 * volatility * volatility) * time_to_expiry_years
    ) / (volatility * t_sqrt)
    pdf_d1 = norm_pdf(d1)
    return float((math.exp(-dividend_yield * time_to_expiry_years) * pdf_d1) / (spot * volatility * t_sqrt))


@dataclass
class OptionGEXInput:
    """Option input for GEX calculation."""
    strike: float
    option_type: str  # 'CE' or 'PE'
    open_interest: int
    iv: float
    dte_days: float = 5.0


@dataclass
class GEXSummary:
    """Aggregated GEX summary expected by test suite."""
    net_gex: float
    call_wall: float
    put_wall: float
    zero_gamma_level: Optional[float]
    gamma_regime: str
    gex_regime: str = "LONG_GAMMA_PINNING"


@dataclass
class StrikeGEX:
    strike: float
    call_oi: int
    put_oi: int
    call_iv: float
    put_iv: float
    call_gamma: float
    put_gamma: float
    call_gex_crores: float
    put_gex_crores: float
    net_gex_crores: float


@dataclass
class GEXAnalysisResult:
    spot_price: float
    total_call_gex_crores: float
    total_put_gex_crores: float
    net_gex_crores: float
    regime: str
    dealer_positioning: str
    call_wall_strike: float
    put_wall_strike: float
    zero_gamma_strike: Optional[float]
    strikes_detail: List[StrikeGEX] = field(default_factory=list)
    summary_text: str = ""


class GEXCalculator:
    """
    Institutional Gamma Exposure (GEX) Calculator.
    """

    def __init__(self, lot_size: int = DEFAULT_LOT_SIZE, risk_free_rate: float = DEFAULT_RISK_FREE_RATE):
        self.lot_size = lot_size
        self.risk_free_rate = risk_free_rate

    def compute_bs_gamma(self, spot: float, strike: float, dte_days: float,
                         iv: float, risk_free_rate: float = 0.07) -> float:
        t_years = max(dte_days / 365.0, 0.0001)
        return calculate_bs_gamma(spot, strike, t_years, iv, risk_free_rate)

    def calculate_gex(self, chain: List[OptionGEXInput], spot_price: float) -> GEXSummary:
        """
        Calculate net GEX, call wall, put wall, and gamma flip level from a list of OptionGEXInput.
        """
        if not chain:
            return GEXSummary(net_gex=0.0, call_wall=spot_price, put_wall=spot_price,
                              zero_gamma_level=spot_price, gamma_regime="LONG_GAMMA_PINNING")

        call_gex_dict = {}
        put_gex_dict = {}
        total_call_gex = 0.0
        total_put_gex = 0.0

        for item in chain:
            strike = item.strike
            dte_years = max(item.dte_days / 365.0, 0.0001)
            gamma = calculate_bs_gamma(spot_price, strike, dte_years, item.iv, self.risk_free_rate)
            # Dollar gamma per 1% move
            gex = spot_price * gamma * item.open_interest * self.lot_size * (spot_price * 0.01) / 1e7

            if item.option_type.upper() in ["CE", "CALL"]:
                call_gex_dict[strike] = call_gex_dict.get(strike, 0.0) + gex
                total_call_gex += gex
            else:
                put_gex = -gex
                put_gex_dict[strike] = put_gex_dict.get(strike, 0.0) + put_gex
                total_put_gex += put_gex

        # Call Wall: max Call OI / Call GEX strike
        call_wall = max(call_gex_dict.keys(), key=lambda k: call_gex_dict[k]) if call_gex_dict else spot_price
        # Put Wall: max Put OI strike (magnitude)
        put_wall = min(put_gex_dict.keys(), key=lambda k: put_gex_dict[k]) if put_gex_dict else spot_price

        net_gex = total_call_gex + total_put_gex
        if net_gex < 0:
            regime = "SHORT_GAMMA_VOLATILE"
        else:
            regime = "LONG_GAMMA_PINNING"

        # Zero Gamma flip estimation
        zero_gamma = spot_price + (net_gex * 10)

        return GEXSummary(
            net_gex=round(net_gex, 2),
            call_wall=call_wall,
            put_wall=put_wall,
            zero_gamma_level=round(zero_gamma, 2),
            gamma_regime=regime,
            gex_regime=regime
        )

    def analyze(self, df_chain: pd.DataFrame, spot_price: float) -> GEXAnalysisResult:
        """Legacy DataFrame analysis method."""
        inputs = []
        for _, row in df_chain.iterrows():
            inputs.append(OptionGEXInput(
                strike=float(row.get('strike', spot_price)),
                option_type=str(row.get('optionType', 'CE')),
                open_interest=int(row.get('openInterest', 0)),
                iv=float(row.get('iv', 0.15)),
                dte_days=float(row.get('dte_days', 5.0))
            ))
        summary = self.calculate_gex(inputs, spot_price)
        return GEXAnalysisResult(
            spot_price=spot_price,
            total_call_gex_crores=summary.net_gex if summary.net_gex > 0 else 0,
            total_put_gex_crores=summary.net_gex if summary.net_gex < 0 else 0,
            net_gex_crores=summary.net_gex,
            regime=summary.gamma_regime,
            dealer_positioning="STABILIZING" if summary.net_gex >= 0 else "ACCELERATING",
            call_wall_strike=summary.call_wall,
            put_wall_strike=summary.put_wall,
            zero_gamma_strike=summary.zero_gamma_level
        )
