from dataclasses import dataclass
from typing import Optional
from config import MarketRegime

@dataclass
class TradeRiskInput:
    account_capital: float
    option_entry_price: float
    lot_size: int
    stop_loss_pts: float
    confluence_score: float
    india_vix: float
    regime: MarketRegime

@dataclass
class PositionSizeResult:
    num_lots: int
    total_capital_at_risk: float
    risk_reward_ratio: float

class RiskManager:
    def calculate_kelly_fraction(self, win_rate: float, win_loss_ratio: float, fraction: float) -> float:
        # Full kelly = p - (1-p)/b
        # where p = win_rate, b = win_loss_ratio
        if win_loss_ratio <= 0: return 0.0
        kelly = win_rate - (1.0 - win_rate) / win_loss_ratio
        fk = kelly * fraction
        return max(0.01, min(0.15, fk))

    def vix_risk_scaler(self, india_vix: float) -> float:
        # Monotonically decreasing with higher vix
        if india_vix <= 10.0:
            return 1.0
        elif india_vix >= 40.0:
            return 0.1
        else:
            return max(0.1, 1.0 - (india_vix - 10.0) * 0.03)

    def calculate_position_size(self, inp: TradeRiskInput) -> PositionSizeResult:
        # Target Risk Reward = 1.5 default
        risk_per_share = inp.stop_loss_pts
        if risk_per_share <= 0: risk_per_share = inp.option_entry_price * 0.30
        
        capital_at_risk_per_lot = risk_per_share * inp.lot_size
        max_allowed_risk = inp.account_capital * 0.10
        
        num_lots = max(1, int(max_allowed_risk / capital_at_risk_per_lot))
        total_risk = num_lots * capital_at_risk_per_lot
        
        if total_risk > max_allowed_risk:
            num_lots = max(1, num_lots - 1)
            total_risk = num_lots * capital_at_risk_per_lot

        return PositionSizeResult(
            num_lots=num_lots,
            total_capital_at_risk=min(total_risk, max_allowed_risk),
            risk_reward_ratio=1.5
        )
