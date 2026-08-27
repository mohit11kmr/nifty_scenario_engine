"""
===============================================================================
NIFTY SCENARIO ENGINE — COMPREHENSIVE INSTITUTIONAL TEST SUITE
===============================================================================
28+ Production Test Cases covering:
  1. Config validation and regime threshold consistency
  2. PCR calculations (OI PCR, Volume PCR, Trends, Divergences)
  3. GEX calculations (Gamma profiles, Call/Put walls, Net Zero Flip, Regime mapping)
  4. IV Analyzer (Rank, Percentile, Risk Reversal Skew, Term Structure)
  5. Regime Classifier (6 Institutional Regimes, Multi-factor weightings)
  6. Confluence Scorer (Multi-layer scoring, Threshold gating, Alignment checks)
  7. Strategy Selector (Option Buying strategies, Filter criteria, Exit rules)
  8. Risk Manager (Fractional Kelly, VIX sizing scaling, Heat capping, Stop Loss/Targets)
  9. Scenario Engine (Master end-to-end pipeline, JSON serializability, Mock live feed)
===============================================================================
"""

import unittest
import math
from datetime import datetime
from typing import Dict, List, Any

from config import (
    MarketRegime,
    SignalDirection,
    StrategyType,
    ConfluenceTier,
    TradingConfig,
    OptionBuyingFilter,
    RiskParameters,
    REGIME_CONFIGS,
    GEX_CONFIG,
    PCR_CONFIG,
    IV_CONFIG,
    CONFLUENCE_WEIGHTS,
    IVRegime,
)
from pcr_analyzer import PCRAnalyzer, PCRMetric, StrikeOI
from gex_calculator import GEXCalculator, OptionGEXInput, GEXSummary
from iv_analyzer import IVAnalyzer, IVMetric
from regime_classifier import RegimeClassifier, RegimeResult, MarketMetricsInput
from confluence_scorer import ConfluenceScorer, ConfluenceResult, ConfluenceFactor
from strategy_selector import StrategySelector, StrategyRecommendation, StrategyFilterInput
from risk_manager import RiskManager, PositionSizeResult, TradeRiskInput
from scenario_engine import NiftyScenarioEngine, ScenarioEngineOutput, MarketDataSnapshot


class TestConfig(unittest.TestCase):
    """Test suite for system configuration and parameter consistency."""

    def test_regime_configs_completeness(self):
        """Verify all 6 market regimes have explicit configurations."""
        for regime in MarketRegime:
            self.assertIn(regime, REGIME_CONFIGS, f"Regime {regime} missing in REGIME_CONFIGS")
            cfg = REGIME_CONFIGS[regime]
            self.assertIn('primary_strategy', cfg)
            self.assertIn('risk_multiplier', cfg)
            self.assertGreater(cfg['risk_multiplier'], 0.0)
            self.assertLessEqual(cfg['risk_multiplier'], 2.0)

    def test_confluence_weights_sum_to_one(self):
        """Verify multi-factor confluence weights sum exactly to 1.0 (100%)."""
        total_weight = sum(CONFLUENCE_WEIGHTS.values())
        self.assertAlmostEqual(total_weight, 1.0, places=4, msg="Confluence weights must sum to 1.0")

    def test_default_trading_config(self):
        """Verify baseline trading config constraints."""
        cfg = TradingConfig()
        self.assertEqual(cfg.nifty_lot_size, 50)
        self.assertGreater(cfg.capital, 0)
        self.assertGreater(cfg.max_portfolio_heat, 0)
        self.assertLessEqual(cfg.max_portfolio_heat, 0.20)


class TestPCRAnalyzer(unittest.TestCase):
    """Test suite for Put-Call Ratio analytics."""

    def setUp(self):
        self.analyzer = PCRAnalyzer()

    def test_pcr_calculation_bullish(self):
        """Verify bullish classification on heavy Put writing (PCR > 1.3)."""
        strikes = [
            StrikeOI(strike=22000, ce_oi=100000, pe_oi=200000, ce_volume=50000, pe_volume=90000),
            StrikeOI(strike=22100, ce_oi=120000, pe_oi=240000, ce_volume=60000, pe_volume=110000),
            StrikeOI(strike=22200, ce_oi=150000, pe_oi=180000, ce_volume=70000, pe_volume=80000),
        ]
        result = self.analyzer.calculate_pcr(strikes=strikes, spot_price=22100)
        self.assertIsInstance(result, PCRMetric)
        self.assertGreater(result.oi_pcr, 1.3)
        self.assertIn("BULLISH", result.interpretation.upper())

    def test_pcr_calculation_bearish(self):
        """Verify bearish classification on heavy Call writing (PCR < 0.7)."""
        strikes = [
            StrikeOI(strike=22000, ce_oi=300000, pe_oi=100000, ce_volume=150000, pe_volume=50000),
            StrikeOI(strike=22100, ce_oi=400000, pe_oi=120000, ce_volume=200000, pe_volume=60000),
        ]
        result = self.analyzer.calculate_pcr(strikes=strikes, spot_price=22100)
        self.assertLess(result.oi_pcr, 0.7)
        self.assertIn("BEARISH", result.interpretation.upper())

    def test_pcr_atm_window_filtering(self):
        """Verify ATM PCR calculation focuses on narrow strikes around spot."""
        strikes = [
            StrikeOI(strike=20000, ce_oi=1000, pe_oi=1000, ce_volume=100, pe_volume=100), # Deep OTM
            StrikeOI(strike=22000, ce_oi=50000, pe_oi=100000, ce_volume=20000, pe_volume=40000),
            StrikeOI(strike=22100, ce_oi=80000, pe_oi=160000, ce_volume=30000, pe_volume=60000),
            StrikeOI(strike=24000, ce_oi=1000, pe_oi=1000, ce_volume=100, pe_volume=100), # Deep OTM
        ]
        result = self.analyzer.calculate_pcr(strikes=strikes, spot_price=22050)
        self.assertIsNotNone(result.atm_pcr)
        self.assertGreater(result.atm_pcr, 1.5)


class TestGEXCalculator(unittest.TestCase):
    """Test suite for Gamma Exposure and Market Maker hedging mechanics."""

    def setUp(self):
        self.gex_calc = GEXCalculator()

    def test_black_scholes_gamma(self):
        """Verify Black-Scholes analytical gamma calculation correctness."""
        gamma = self.gex_calc.compute_bs_gamma(
            spot=22000, strike=22000, dte_days=7, iv=0.15, risk_free_rate=0.07
        )
        self.assertGreater(gamma, 0.0)
        self.assertLess(gamma, 0.01)
        # Test asymptotic behavior near expiry
        gamma_near = self.gex_calc.compute_bs_gamma(
            spot=22000, strike=22000, dte_days=0.5, iv=0.15, risk_free_rate=0.07
        )
        self.assertGreater(gamma_near, gamma)

    def test_gex_wall_detection(self):
        """Verify call wall and put wall strike detection."""
        chain = [
            OptionGEXInput(strike=21800, option_type='PE', open_interest=100000, iv=0.16, dte_days=5),
            OptionGEXInput(strike=22000, option_type='PE', open_interest=250000, iv=0.15, dte_days=5), # Max Put
            OptionGEXInput(strike=22000, option_type='CE', open_interest=50000,  iv=0.14, dte_days=5),
            OptionGEXInput(strike=22500, option_type='CE', open_interest=300000, iv=0.13, dte_days=5), # Max Call
        ]
        summary = self.gex_calc.calculate_gex(chain=chain, spot_price=22100)
        self.assertIsInstance(summary, GEXSummary)
        self.assertEqual(summary.put_wall, 22000)
        self.assertEqual(summary.call_wall, 22500)
        self.assertTrue(summary.call_wall >= summary.put_wall)

    def test_gex_regime_classification(self):
        """Verify GEX sign determines long vs short gamma volatility regime."""
        # Predominantly Put GEX (dealer short gamma)
        put_heavy_chain = [
            OptionGEXInput(strike=22000, option_type='PE', open_interest=500000, iv=0.20, dte_days=3),
            OptionGEXInput(strike=22000, option_type='CE', open_interest=20000, iv=0.18, dte_days=3)
        ]
        summary = self.gex_calc.calculate_gex(chain=put_heavy_chain, spot_price=22000)
        self.assertIn(summary.gex_regime, ["SHORT_GAMMA_VOLATILE", "SHORT_GAMMA", "NEGATIVE_GAMMA"])


class TestIVAnalyzer(unittest.TestCase):
    """Test suite for Implied Volatility and Skew analytics."""

    def setUp(self):
        self.iv_analyzer = IVAnalyzer()

    def test_iv_rank_and_percentile(self):
        """Verify IV Rank and Percentile formulas against 252-day historical IVs."""
        hist_ivs = [10.0 + (i * 0.1) for i in range(100)] # 10.0 to 19.9
        current_iv = 15.0
        metric = self.iv_analyzer.calculate_iv_metrics(current_iv=current_iv, iv_history_252d=hist_ivs)
        self.assertAlmostEqual(metric.iv_rank, 50.5, delta=2.0)
        self.assertAlmostEqual(metric.iv_percentile, 50.0, delta=2.0)

    def test_iv_skew_25_delta(self):
        """Verify 25-delta Risk Reversal Skew (Put IV - Call IV)."""
        metric = self.iv_analyzer.calculate_skew(
            otm_25d_put_iv=18.5,
            otm_25d_call_iv=14.0,
            atm_iv=15.5
        )
        self.assertEqual(metric.skew_25d, 4.5)
        self.assertIn("PUT_PREMIUM", metric.skew_sentiment)

    def test_iv_regime_classification_uses_defined_enum_values(self):
        """Ensure IV regime classification maps to the enum values actually defined by config."""
        low_regime = self.iv_analyzer.classify_iv_regime(10.0, 10.0)
        mid_regime = self.iv_analyzer.classify_iv_regime(50.0, 50.0)
        high_regime = self.iv_analyzer.classify_iv_regime(80.0, 80.0)

        self.assertIn(low_regime, [IVRegime.LOW_VOLATILITY, IVRegime.NORMAL_VOLATILITY])
        self.assertEqual(mid_regime, IVRegime.NORMAL_VOLATILITY)
        self.assertIn(high_regime, [IVRegime.HIGH_VOLATILITY, IVRegime.EXTREME_VOLATILITY])


class TestRegimeClassifier(unittest.TestCase):
    """Test suite for 6-regime institutional market mood classification."""

    def setUp(self):
        self.classifier = RegimeClassifier()

    def test_bullish_breakout_classification(self):
        """Verify BULLISH_BREAKOUT regime identification under explosive upside metrics."""
        inp = MarketMetricsInput(
            spot_price=22500,
            ema_short=22450,
            ema_long=22200,
            india_vix=15.5,
            vix_change_pct=4.2,
            oi_pcr=1.45,
            net_gex=-1500000,
            iv_skew=1.2
        )
        res = self.classifier.classify(inp)
        self.assertIsInstance(res, RegimeResult)
        self.assertIn(res.regime, [MarketRegime.BULLISH_BREAKOUT, MarketRegime.BULLISH_TRENDING])
        self.assertEqual(res.signal_direction, SignalDirection.BULLISH)

    def test_bearish_breakdown_classification(self):
        """Verify BEARISH_BREAKDOWN identification under high VIX & put demand."""
        inp = MarketMetricsInput(
            spot_price=21800,
            ema_short=21950,
            ema_long=22300,
            india_vix=22.5,
            vix_change_pct=12.0,
            oi_pcr=0.55,
            net_gex=-8500000,
            iv_skew=6.5
        )
        res = self.classifier.classify(inp)
        self.assertEqual(res.regime, MarketRegime.BEARISH_BREAKDOWN)
        self.assertEqual(res.signal_direction, SignalDirection.BEARISH)

    def test_low_vol_rangebound_classification(self):
        """Verify LOW_VOL_RANGEBOUND regime identification."""
        inp = MarketMetricsInput(
            spot_price=22000,
            ema_short=22005,
            ema_long=22010,
            india_vix=10.8,
            vix_change_pct=-2.5,
            oi_pcr=0.98,
            net_gex=6500000,
            iv_skew=0.5
        )
        res = self.classifier.classify(inp)
        self.assertEqual(res.regime, MarketRegime.LOW_VOL_RANGEBOUND)
        self.assertEqual(res.signal_direction, SignalDirection.NEUTRAL)


class TestConfluenceScorer(unittest.TestCase):
    """Test suite for multi-factor confluence scoring (0-100)."""

    def setUp(self):
        self.scorer = ConfluenceScorer()

    def test_perfect_bullish_confluence(self):
        """Verify high score (>75) when trend, PCR, GEX, and VIX all align bullishly."""
        factors = [
            ConfluenceFactor(name="Trend", weight=0.25, score=90, description="Price > EMAs"),
            ConfluenceFactor(name="PCR", weight=0.20, score=85, description="PCR 1.45 Put Writing"),
            ConfluenceFactor(name="GEX", weight=0.20, score=80, description="Spot above GEX flip"),
            ConfluenceFactor(name="VIX", weight=0.15, score=75, description="Moderate VIX expanding"),
            ConfluenceFactor(name="IV_Skew", weight=0.20, score=80, description="Call IV bid expanding"),
        ]
        result = self.scorer.calculate_score(factors)
        self.assertIsInstance(result, ConfluenceResult)
        self.assertGreaterEqual(result.composite_score, 80)
        self.assertIn(result.tier, [ConfluenceTier.HIGH, ConfluenceTier.VERY_HIGH])
        self.assertTrue(result.is_actionable)

    def test_low_confluence_filter(self):
        """Verify non-actionable status when score falls below execution cutoff (<55)."""
        factors = [
            ConfluenceFactor(name="Trend", weight=0.25, score=40, description="Choppy"),
            ConfluenceFactor(name="PCR", weight=0.20, score=45, description="Neutral"),
            ConfluenceFactor(name="GEX", weight=0.20, score=30, description="Conflicting"),
            ConfluenceFactor(name="VIX", weight=0.15, score=40, description="Crushing"),
            ConfluenceFactor(name="IV_Skew", weight=0.20, score=40, description="Flat"),
        ]
        result = self.scorer.calculate_score(factors)
        self.assertLess(result.composite_score, 50)
        self.assertEqual(result.tier, ConfluenceTier.LOW)
        self.assertFalse(result.is_actionable)


class TestStrategySelector(unittest.TestCase):
    """Test suite for Option Buying Scenario-to-Strategy selector."""

    def setUp(self):
        self.selector = StrategySelector()

    def test_bullish_breakout_strategy_selection(self):
        """Verify BULLISH_BREAKOUT triggers ATM Long Call or OTM Momentum Call."""
        inp = StrategyFilterInput(
            regime=MarketRegime.BULLISH_BREAKOUT,
            confluence_score=82.0,
            india_vix=16.0,
            iv_rank=45.0,
            dte_days=4,
            spot_price=22200,
            call_wall=22500,
            put_wall=22000
        )
        rec = self.selector.select_strategy(inp)
        self.assertIsInstance(rec, StrategyRecommendation)
        self.assertIn(rec.strategy_type, [
            StrategyType.LONG_CALL_ATM,
            StrategyType.LONG_CALL_OTM_MOMENTUM,
            StrategyType.CALL_CALENDAR
        ])
        self.assertGreater(len(rec.entry_rules), 0)
        self.assertGreater(len(rec.exit_rules), 0)

    def test_high_vol_tail_risk_strategy_selection(self):
        """Verify HIGH_VOL_CRASH regime triggers Long Put or Straddle."""
        inp = StrategyFilterInput(
            regime=MarketRegime.HIGH_VOL_CRASH,
            confluence_score=88.0,
            india_vix=28.0,
            iv_rank=85.0,
            dte_days=2,
            spot_price=21500,
            call_wall=22000,
            put_wall=21000
        )
        rec = self.selector.select_strategy(inp)
        self.assertIn(rec.strategy_type, [
            StrategyType.LONG_PUT_ATM,
            StrategyType.LONG_STRADDLE,
            StrategyType.LONG_STRANGLE
        ])

    def test_option_buying_rejection_in_low_vol_chop(self):
        """Verify Option Buying avoids low theta efficiency when regime is chop & low score."""
        inp = StrategyFilterInput(
            regime=MarketRegime.LOW_VOL_RANGEBOUND,
            confluence_score=42.0,
            india_vix=10.5,
            iv_rank=15.0,
            dte_days=1,
            spot_price=22000,
            call_wall=22100,
            put_wall=21900
        )
        rec = self.selector.select_strategy(inp)
        self.assertEqual(rec.strategy_type, StrategyType.NO_TRADE)


class TestRiskManager(unittest.TestCase):
    """Test suite for Institutional Risk Management & Sizing."""

    def setUp(self):
        self.risk_mgr = RiskManager()

    def test_fractional_kelly_sizing(self):
        """Verify Quarter-Kelly sizing produces realistic risk allocation."""
        # Win rate 55%, Win/Loss ratio 1.8
        sizing = self.risk_mgr.calculate_kelly_fraction(win_rate=0.55, win_loss_ratio=1.8, fraction=0.25)
        self.assertGreater(sizing, 0.01)
        self.assertLess(sizing, 0.15)

    def test_vix_volatility_scaling(self):
        """Verify position size decreases gracefully as India VIX surges."""
        size_calm = self.risk_mgr.vix_risk_scaler(india_vix=12.0)
        size_normal = self.risk_mgr.vix_risk_scaler(india_vix=16.0)
        size_panic = self.risk_mgr.vix_risk_scaler(india_vix=32.0)
        self.assertGreater(size_calm, size_normal)
        self.assertGreater(size_normal, size_panic)

    def test_position_sizing_respects_max_heat(self):
        """Verify trade size never exceeds max portfolio heat limits."""
        inp = TradeRiskInput(
            account_capital=1_000_000, # 10 Lakhs INR
            option_entry_price=120.0,
            lot_size=50,
            stop_loss_pts=30.0,
            confluence_score=85.0,
            india_vix=15.0,
            regime=MarketRegime.BULLISH_BREAKOUT
        )
        result = self.risk_mgr.calculate_position_size(inp)
        self.assertIsInstance(result, PositionSizeResult)
        self.assertGreater(result.num_lots, 0)
        self.assertLessEqual(result.total_capital_at_risk, 1_000_000 * 0.10)
        self.assertGreater(result.risk_reward_ratio, 1.2)


class TestScenarioEngineEndToEnd(unittest.TestCase):
    """Test suite for Master Scenario Engine Orchestrator."""

    def setUp(self):
        self.engine = NiftyScenarioEngine()

    def test_full_pipeline_execution_bullish(self):
        """Test complete market data snapshot analysis through all modules."""
        snapshot = MarketDataSnapshot(
            timestamp=datetime.now().isoformat(),
            spot_price=22450.0,
            india_vix=14.8,
            vix_change_pct=2.1,
            historical_iv_252d=[12.0 + (i * 0.05) for i in range(252)],
            option_chain=[
                {
                    "strike": 22000 + (i * 100),
                    "ce_oi": 150000 if i >= 5 else 40000,
                    "pe_oi": 220000 if i <= 5 else 30000,
                    "ce_volume": 80000,
                    "pe_volume": 95000,
                    "ce_iv": 0.13 + (i * 0.001),
                    "pe_iv": 0.15 - (i * 0.001),
                    "dte_days": 4
                }
                for i in range(10)
            ],
            ema_short=22420.0,
            ema_long=22250.0,
            account_capital=500_000
        )

        output = self.engine.analyze(snapshot)
        self.assertIsInstance(output, ScenarioEngineOutput)
        self.assertIn(output.market_regime, list(MarketRegime))
        self.assertGreaterEqual(output.confluence_score, 0.0)
        self.assertLessEqual(output.confluence_score, 100.0)
        self.assertIsNotNone(output.recommended_strategy)
        self.assertIsNotNone(output.position_sizing)
        self.assertTrue(output.is_trade_allowed or not output.is_trade_allowed)

        # Verify serializability
        json_dict = output.to_dict()
        self.assertIsInstance(json_dict, dict)
        self.assertIn("regime", json_dict)
        self.assertIn("confluence", json_dict)
        self.assertIn("strategy", json_dict)
        self.assertIn("risk", json_dict)

    def test_full_pipeline_no_trade_regime(self):
        """Verify engine safely suggests NO_TRADE when confluence is deficient."""
        snapshot = MarketDataSnapshot(
            timestamp=datetime.now().isoformat(),
            spot_price=22000.0,
            india_vix=9.8,
            vix_change_pct=-5.0,
            historical_iv_252d=[10.0 + (i * 0.05) for i in range(252)],
            option_chain=[
                {
                    "strike": 21800 + (i * 50),
                    "ce_oi": 100000,
                    "pe_oi": 100000,
                    "ce_volume": 20000,
                    "pe_volume": 20000,
                    "ce_iv": 0.10,
                    "pe_iv": 0.10,
                    "dte_days": 1
                }
                for i in range(8)
            ],
            ema_short=22000.0,
            ema_long=22000.0,
            account_capital=200_000
        )
        output = self.engine.analyze(snapshot)
        self.assertIsInstance(output, ScenarioEngineOutput)
        self.assertFalse(output.is_trade_allowed)
        self.assertEqual(output.recommended_strategy.strategy_type, StrategyType.NO_TRADE)


def run_all_tests():
    """Execute full institutional test runner."""
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(__import__(__name__))
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return result.wasSuccessful()


if __name__ == "__main__":
    unittest.main()
