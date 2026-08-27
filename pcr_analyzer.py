"""
pcr_analyzer.py — Put-Call Ratio (PCR) Institutional Analytics Module
Calculates OI PCR, Volume PCR, ATM PCR, and interprets overall sentiment.
"""
from dataclasses import dataclass
from typing import List, Optional, Tuple
import pandas as pd


@dataclass
class StrikeOI:
    """Strike-level Open Interest and Volume data."""
    strike: float
    ce_oi: float
    pe_oi: float
    ce_volume: float = 0.0
    pe_volume: float = 0.0


@dataclass
class PCRMetric:
    """Calculated PCR metrics summary."""
    oi_pcr: float
    volume_pcr: float
    atm_pcr: float
    interpretation: str
    trend: str = "NEUTRAL"


class PCRAnalyzer:
    """
    Institutional-grade PCR (Put-Call Ratio) analyzer for Nifty 50 options.
    Computes volume-based PCR, OI-based PCR, ATM PCR, and identifies sentiment trends.
    """

    def __init__(self, max_history: int = 10):
        self.max_history = max_history
        self.history: List[dict] = []

    def calculate_pcr(self, strikes: List[StrikeOI], spot_price: float,
                      atm_window_strikes: int = 4) -> PCRMetric:
        """
        Calculate total OI PCR, Volume PCR, and ATM window PCR.
        """
        if not strikes:
            return PCRMetric(oi_pcr=1.0, volume_pcr=1.0, atm_pcr=1.0, interpretation="NEUTRAL")

        total_ce_oi = sum(s.ce_oi for s in strikes)
        total_pe_oi = sum(s.pe_oi for s in strikes)
        total_ce_vol = sum(s.ce_volume for s in strikes)
        total_pe_vol = sum(s.pe_volume for s in strikes)

        oi_pcr = total_pe_oi / total_ce_oi if total_ce_oi > 0 else 1.0
        volume_pcr = total_pe_vol / total_ce_vol if total_ce_vol > 0 else 1.0

        # ATM Window Filtering (closest strikes around spot)
        sorted_strikes = sorted(strikes, key=lambda s: abs(s.strike - spot_price))
        atm_strikes = sorted_strikes[:atm_window_strikes]
        atm_ce_oi = sum(s.ce_oi for s in atm_strikes)
        atm_pe_oi = sum(s.pe_oi for s in atm_strikes)
        atm_pcr = atm_pe_oi / atm_ce_oi if atm_ce_oi > 0 else oi_pcr

        # Interpretation
        if oi_pcr > 1.3:
            interpretation = "BULLISH (Heavy Put Writing / Floor Support)"
        elif oi_pcr < 0.7:
            interpretation = "BEARISH (Heavy Call Writing / Ceiling Resistance)"
        elif oi_pcr > 1.1:
            interpretation = "MILDLY BULLISH"
        elif oi_pcr < 0.9:
            interpretation = "MILDLY BEARISH"
        else:
            interpretation = "NEUTRAL"

        return PCRMetric(
            oi_pcr=round(oi_pcr, 4),
            volume_pcr=round(volume_pcr, 4),
            atm_pcr=round(atm_pcr, 4),
            interpretation=interpretation
        )

    def update(self, options_data: pd.DataFrame, current_date: pd.Timestamp) -> None:
        """Legacy update method for DataFrame inputs."""
        puts = options_data[options_data['optionType'] == 'PE']
        calls = options_data[options_data['optionType'] == 'CE']

        vol_pe = puts['volume'].sum() if 'volume' in puts else 0
        vol_ce = calls['volume'].sum() if 'volume' in calls else 1
        oi_pe = puts['openInterest'].sum() if 'openInterest' in puts else 0
        oi_ce = calls['openInterest'].sum() if 'openInterest' in calls else 1

        pcr_volume = vol_pe / vol_ce if vol_ce > 0 else 1.0
        pcr_oi = oi_pe / oi_ce if oi_ce > 0 else 1.0

        self.history.append({
            'date': current_date,
            'pcr_volume': pcr_volume,
            'pcr_oi': pcr_oi
        })
        if len(self.history) > self.max_history:
            self.history.pop(0)

    def current_pcr(self) -> Tuple[float, float]:
        if not self.history:
            return 1.0, 1.0
        latest = self.history[-1]
        return latest['pcr_volume'], latest['pcr_oi']

    def trend_analysis(self, window: int = 5) -> Tuple[str, str]:
        if len(self.history) < window:
            return 'neutral', 'neutral'
        recent = self.history[-window:]
        vol_data = [d['pcr_volume'] for d in recent]
        oi_data = [d['pcr_oi'] for d in recent]

        def get_trend(data):
            if len(data) < 2:
                return 'neutral'
            half = len(data) // 2
            first_half = sum(data[:half]) / max(half, 1)
            second_half = sum(data[half:]) / max(len(data) - half, 1)
            change = (second_half - first_half) / first_half if first_half != 0 else 0
            if change > 0.05:
                return 'rising'
            elif change < -0.05:
                return 'falling'
            return 'neutral'

        return get_trend(vol_data), get_trend(oi_data)