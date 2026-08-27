#!/usr/bin/env python3
"""
run_live.py — NiftyScenarioEngine Live Market Runner
Fetches real-time Nifty 50 data and generates institutional-grade
scenario-based option buying suggestions.

Usage:
    python3 run_live.py
    python3 run_live.py --capital 500000
    python3 run_live.py --loop --interval 300  (run every 5 minutes)
"""

import argparse
import time
import json
from datetime import datetime

try:
    import yfinance as yf
    import numpy as np
    import pandas as pd
except ImportError:
    print("Installing dependencies...")
    import subprocess
    subprocess.run(["pip", "install", "yfinance", "numpy", "pandas", "-q"])
    import yfinance as yf
    import numpy as np
    import pandas as pd

from scenario_engine import NiftyScenarioEngine, MarketDataSnapshot

# ─── ANSI Colors ─────────────────────────────────────────────────────────────
G="\033[92m"; B="\033[94m"; Y="\033[93m"; R="\033[91m"
W="\033[0m";  BOLD="\033[1m"; C="\033[96m"; M="\033[95m"


def fetch_nifty_data(capital: float) -> MarketDataSnapshot:
    """Fetch live Nifty 50 data from Yahoo Finance."""
    print(f"{Y}📡 Fetching live market data...{W}")

    # Nifty 50 spot
    nifty = yf.Ticker("^NSEI")
    hist  = nifty.history(period="1y", interval="1d")
    info  = nifty.fast_info

    spot = float(info.last_price) if hasattr(info, 'last_price') else float(hist['Close'].iloc[-1])
    closes = hist['Close'].values.astype(float)

    # EMA calculations
    ema9  = float(pd.Series(closes).ewm(span=9,  adjust=False).mean().iloc[-1])
    ema21 = float(pd.Series(closes).ewm(span=21, adjust=False).mean().iloc[-1])

    # India VIX
    try:
        vix_ticker = yf.Ticker("^INDIAVIX")
        vix_hist   = vix_ticker.history(period="5d")
        india_vix  = float(vix_hist['Close'].iloc[-1])
        vix_prev   = float(vix_hist['Close'].iloc[-2]) if len(vix_hist) > 1 else india_vix
        vix_change = ((india_vix - vix_prev) / vix_prev) * 100
    except Exception:
        india_vix  = 15.0
        vix_change = 0.0
        print(f"{Y}⚠️  VIX fetch failed, using default 15.0{W}")

    # Historical IV (approximated from Nifty daily returns std dev annualized)
    returns = np.diff(np.log(closes))
    rolling_std = pd.Series(returns).rolling(21).std().dropna().values
    hist_iv_252 = list(rolling_std * np.sqrt(252) * 100)

    # Build minimal option chain from spot (synthetic for paper trading)
    atm_strike = round(spot / 50) * 50
    option_chain = []
    for i in range(-5, 6):
        strike = atm_strike + (i * 50)
        # Simple approximation: CE OI increases above spot, PE OI increases below
        ce_oi = max(10000, int(500000 - abs(i) * 40000))
        pe_oi = max(10000, int(500000 - abs(i) * 40000))
        if i > 0:
            ce_oi = int(ce_oi * 0.6)
        else:
            pe_oi = int(pe_oi * 0.6)

        option_chain.append({
            "strike":    strike,
            "ce_oi":     ce_oi,
            "pe_oi":     pe_oi,
            "ce_volume": int(ce_oi * 0.3),
            "pe_volume": int(pe_oi * 0.3),
            "ce_iv":     (india_vix / 100) + (i * 0.002),
            "pe_iv":     (india_vix / 100) - (i * 0.001) + 0.01,
            "dte_days":  get_dte(),
        })

    snapshot = MarketDataSnapshot(
        timestamp         = datetime.now().isoformat(),
        spot_price        = spot,
        india_vix         = india_vix,
        vix_change_pct    = vix_change,
        historical_iv_252d= hist_iv_252[-252:],
        option_chain      = option_chain,
        ema_short         = ema9,
        ema_long          = ema21,
        account_capital   = capital,
    )
    return snapshot


def get_dte() -> int:
    """Days to expiry — Nifty weekly expires every Thursday."""
    today = datetime.now()
    days_ahead = 3 - today.weekday()  # Thursday = 3
    if days_ahead <= 0:
        days_ahead += 7
    return days_ahead


def print_banner():
    print(f"""{B}{BOLD}
╔══════════════════════════════════════════════════════════════════════════╗
║  🏦  NIFTY SCENARIO ENGINE — INSTITUTIONAL LIVE SIGNAL GENERATOR       ║
║  Scenario-Based Option Buying | Regime-Adaptive | Kelly-Sized           ║
╚══════════════════════════════════════════════════════════════════════════╝
{W}""")


def print_signal(output, snapshot: MarketDataSnapshot):
    """Pretty-print the scenario engine output."""
    regime   = output.market_regime.value
    score    = output.confluence_score
    strategy = output.recommended_strategy.strategy_type.value
    allowed  = output.is_trade_allowed
    sizing   = output.position_sizing

    # Color by regime
    regime_colors = {
        "BULLISH_BREAKOUT":   G,
        "BULLISH_TRENDING":   G,
        "BULLISH_MOMENTUM":   G,
        "STRONG_BULLISH":     G,
        "BEARISH_MOMENTUM":   R,
        "BEARISH_BREAKDOWN":  R,
        "STRONG_BEARISH":     R,
        "HIGH_VOL_CRASH":     R,
        "LOW_VOL_RANGEBOUND": Y,
        "RANGE_BOUND_LOW_IV": Y,
        "RANGE_BOUND_HIGH_IV":Y,
    }
    rc = regime_colors.get(regime, W)

    ts = datetime.now().strftime("%H:%M:%S")
    dte = get_dte()

    print(f"\n{BOLD}{'═'*72}{W}")
    print(f"  🕒 {ts}  |  📍 NSE Market Open")
    print(f"{'─'*72}")
    print(f"  {BOLD}📊 NIFTY SPOT    :{W} {C}{snapshot.spot_price:,.2f}{W}")
    print(f"  {BOLD}📉 INDIA VIX     :{W} {Y}{snapshot.india_vix:.2f}  ({snapshot.vix_change_pct:+.2f}%){W}")
    print(f"  {BOLD}📈 EMA 9 / 21    :{W} {snapshot.ema_short:,.2f}  /  {snapshot.ema_long:,.2f}")
    print(f"  {BOLD}📆 Days to Expiry:{W} {dte} days")
    print(f"{'─'*72}")
    print(f"  {BOLD}🎯 MARKET REGIME :{W}  {rc}{BOLD}{regime}{W}")
    print(f"  {BOLD}🔢 CONFLUENCE    :{W}  ", end="")

    # Score bar
    filled = int(score / 5)
    bar = "█" * filled + "░" * (20 - filled)
    score_color = G if score >= 75 else Y if score >= 55 else R
    print(f"{score_color}{bar}  {score:.1f}/100{W}")

    print(f"{'─'*72}")

    if allowed:
        strat_color = G if "CALL" in strategy else R if "PUT" in strategy else Y
        print(f"  {BOLD}✅ TRADE SIGNAL  :{W}  {strat_color}{BOLD}{strategy}{W}")
        if sizing:
            print(f"  {BOLD}📦 LOTS          :{W}  {sizing.num_lots} lot(s)  (₹{sizing.total_capital_at_risk:,.0f} at risk)")
            print(f"  {BOLD}📐 RISK:REWARD   :{W}  1 : {sizing.risk_reward_ratio:.1f}")
        # Entry / exit rules
        if output.recommended_strategy.entry_rules:
            print(f"\n  {BOLD}📌 ENTRY RULES:{W}")
            for rule in output.recommended_strategy.entry_rules[:3]:
                print(f"     • {rule}")
        if output.recommended_strategy.exit_rules:
            print(f"\n  {BOLD}🚪 EXIT RULES:{W}")
            for rule in output.recommended_strategy.exit_rules[:3]:
                print(f"     • {rule}")
    else:
        print(f"  {BOLD}🚫 NO TRADE      :{W}  {Y}Market conditions unfavorable. Wait for better setup.{W}")
        print(f"  {BOLD}💡 REASON        :{W}  Low confluence ({score:.1f}) + {regime}")

    print(f"\n{'═'*72}\n")

    # JSON export
    result_dict = output.to_dict()
    result_dict["timestamp"]   = snapshot.timestamp
    result_dict["spot"]        = snapshot.spot_price
    result_dict["vix"]         = snapshot.india_vix
    result_dict["dte_days"]    = dte
    result_dict["trade_allowed"] = allowed
    return result_dict


def main():
    parser = argparse.ArgumentParser(description="NiftyScenarioEngine Live Runner")
    parser.add_argument("--capital",  type=float, default=100000,
                        help="Account capital in INR (default: 1 lakh)")
    parser.add_argument("--loop",     action="store_true",
                        help="Run continuously at given interval")
    parser.add_argument("--interval", type=int, default=300,
                        help="Refresh interval in seconds (default: 300 = 5 min)")
    parser.add_argument("--save",     action="store_true",
                        help="Save signals to signals_log.json")
    args = parser.parse_args()

    print_banner()
    print(f"  💰 Account Capital : ₹{args.capital:,.0f}")
    print(f"  🔁 Mode           : {'Live Loop every ' + str(args.interval) + 's' if args.loop else 'Single Run'}\n")

    engine   = NiftyScenarioEngine()
    log_file = "/home/mohit/Desktop/nifty_scenario_engine/signals_log.json"
    signals  = []

    try:
        while True:
            snapshot = fetch_nifty_data(capital=args.capital)
            output   = engine.analyze(snapshot)
            result   = print_signal(output, snapshot)

            if args.save:
                signals.append(result)
                with open(log_file, "w") as f:
                    json.dump(signals, f, indent=2)
                print(f"  💾 Signal saved → {log_file}")

            if not args.loop:
                break

            print(f"  ⏳ Next update in {args.interval}s... (Ctrl+C to stop)\n")
            time.sleep(args.interval)

    except KeyboardInterrupt:
        print(f"\n{Y}  ⛔ Stopped by user.{W}")
        if signals:
            print(f"  📋 {len(signals)} signals logged to {log_file}")


if __name__ == "__main__":
    main()
