#!/usr/bin/env python3
"""
paper_trader.py — NiftyScenarioEngine Live Paper Trading Session
Data: Angel One SmartAPI + NSE Playwright (real option chain)
Fallback: yfinance
Blog: Auto-generate at 6 PM via blog_writer.py
"""

import json, time, subprocess, os, sys
from datetime import datetime, date

sys.path.insert(0, "/home/mohit/Desktop/nifty_scenario_engine")

import numpy as np
import pandas as pd
import yfinance as yf

from scenario_engine import NiftyScenarioEngine, MarketDataSnapshot
from live_data import LiveMarketData

# ─── Advanced Modules (adopted from nifty-research) ──────────────────────────
from smart_strike      import SmartStrikeSelector
from mtf_alignment     import MTFAlignment
from oi_intelligence   import OIIntelligence
from anti_spoof        import AntiSpoof
from adaptive_weights  import AdaptiveWeights
from capital_guard     import CapitalGuard
from dynamic_trailing  import DynamicTrailingManager
from timing            import TimingOptimizer

# Module instances
_strike_sel = SmartStrikeSelector()
_mtf        = MTFAlignment()
_oi_intel   = OIIntelligence()
_anti_spoof = AntiSpoof()
_ada_wts    = AdaptiveWeights()
_cap_guard  = None   # initialized in main() with capital
_dyn_trail  = DynamicTrailingManager(atr_pct=0.5)
_timing     = TimingOptimizer()

# PCR history for divergence detection
_pcr_history: list = []

# ─── Colors ───────────────────────────────────────────────────────────────────
G="\033[92m"; Y="\033[93m"; R="\033[91m"; W="\033[0m"; BOLD="\033[1m"; C="\033[96m"

# ─── Config ───────────────────────────────────────────────────────────────────
PROJECT_DIR = "/home/mohit/Desktop/nifty_scenario_engine"
LOG_FILE    = f"{PROJECT_DIR}/session_{date.today()}.json"
BLOG_SCRIPT = f"{PROJECT_DIR}/blog_writer.py"
VENV_PY     = f"{PROJECT_DIR}/venv/bin/python3"

SCAN_EVERY_MIN  = 15
MARKET_OPEN     = (9, 15)
MARKET_CLOSE    = (15, 30)
BLOG_TRIGGER_HR = 18

LOT_SIZE   = 50
CAPITAL    = 100000
SL_PCT     = 0.30
TARGET_PCT = 0.50

# Daily P&L tracker for kill-switch
daily_pnl  = 0.0
prev_spot  = 0.0

# ─── Session state ────────────────────────────────────────────────────────────
session = {
    "date":         str(date.today()),
    "start_time":   datetime.now().isoformat(),
    "capital":      CAPITAL,
    "scans":        [],
    "paper_trades": [],
    "summary":      {}
}
active_trade = None
trade_id     = 0

# ─── Live Feed ────────────────────────────────────────────────────────────────
feed         = LiveMarketData()
feed_ready   = False

def get_snapshot():
    """Fetch live snapshot — NSE Playwright → yfinance fallback."""
    global feed, feed_ready
    try:
        if not feed_ready:
            feed.connect()
            feed_ready = True
        data = feed.get_snapshot(capital=CAPITAL)
        return data["snapshot"], data["meta"]
    except Exception as e:
        print(f"  {Y}⚠️  Live feed error: {e} — yfinance fallback{W}")
        return _yf_snapshot(), {}

def _yf_snapshot():
    """Pure yfinance fallback."""
    try:
        hist   = yf.Ticker("^NSEI").history(period="60d")
        closes = hist["Close"].values.astype(float)
        spot   = float(hist["Close"].iloc[-1])
        ema9   = float(pd.Series(closes).ewm(span=9,  adjust=False).mean().iloc[-1])
        ema21  = float(pd.Series(closes).ewm(span=21, adjust=False).mean().iloc[-1])
        try:
            vh    = yf.Ticker("^INDIAVIX").history(period="5d")["Close"]
            vix   = float(vh.iloc[-1])
            vchg  = float(((vh.iloc[-1]-vh.iloc[-2])/vh.iloc[-2])*100) if len(vh)>1 else 0.0
        except:
            vix, vchg = 15.0, 0.0
        ret    = np.diff(np.log(closes[-53:]))
        hiv    = list(pd.Series(ret).rolling(10).std().dropna().values * np.sqrt(252)*100)
        atm    = round(spot/50)*50
        chain  = [{"strike":atm+i*50,"ce_oi":100000,"pe_oi":100000,
                   "ce_volume":30000,"pe_volume":30000,
                   "ce_iv":vix/100,"pe_iv":vix/100+0.01,"dte_days":3}
                  for i in range(-5, 6)]
        return MarketDataSnapshot(
            timestamp=datetime.now().isoformat(), spot_price=spot,
            india_vix=vix, vix_change_pct=vchg, historical_iv_252d=hiv,
            option_chain=chain, ema_short=ema9, ema_long=ema21,
            account_capital=CAPITAL)
    except Exception as e:
        print(f"  {R}yfinance error: {e}{W}")
        return None

# ─── Helpers ──────────────────────────────────────────────────────────────────
def is_market_open():
    now = datetime.now()
    t = (now.hour, now.minute)
    return MARKET_OPEN <= t <= MARKET_CLOSE

def save_session():
    with open(LOG_FILE, "w") as f:
        json.dump(session, f, indent=2, default=str)

def bar(score, width=20):
    filled = int(score / 100 * width)
    return "█" * filled + "░" * (width - filled)

def atm_strike(spot):
    return round(spot / 50) * 50

def estimate_premium(spot, vix, dte=3):
    """Black-Scholes ATM premium estimate."""
    try:
        import math
        sigma = vix / 100
        T = max(dte, 0.5) / 365
        d1 = (sigma * math.sqrt(T)) / 2
        N  = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))
        price = spot * sigma * math.sqrt(T) * (N(d1) - N(-d1))
        return round(price, 1)
    except:
        return round(spot * (vix / 100) * 0.05, 1)

# ─── Trade Logic ──────────────────────────────────────────────────────────────
def try_enter_trade(snap, out, meta, scan_num):
    """Enter paper trade if signal is actionable and no trade active."""
    global active_trade, trade_id
    if active_trade:
        return None
    if not out.is_trade_allowed:
        return None
    st = out.recommended_strategy.strategy_type.value
    if st == "NO_TRADE":
        return None

    dte_days = meta.get("dte_days", 3)
    prem     = estimate_premium(snap.spot_price, snap.india_vix, dte_days)
    strike   = atm_strike(snap.spot_price)
    opt_type = "CE" if "CALL" in st or "BULL" in st else "PE"
    lots     = out.position_sizing.num_lots if out.position_sizing else 1
    sl_price = round(prem * (1 - SL_PCT), 1)
    tgt_price= round(prem * (1 + TARGET_PCT), 1)

    trade_id += 1
    active_trade = {
        "id":         trade_id,
        "scan":       scan_num,
        "entry_time": datetime.now().isoformat(),
        "strategy":   st,
        "strike":     strike,
        "opt_type":   opt_type,
        "entry_px":   prem,
        "sl_px":      sl_price,
        "target_px":  tgt_price,
        "lots":       lots,
        "lot_size":   LOT_SIZE,
        "qty":        lots * LOT_SIZE,
        "capital_at_risk": round(prem * lots * LOT_SIZE * SL_PCT),
        "status":     "OPEN",
        "exit_time":  None,
        "exit_px":    None,
        "pnl":        None,
        "exit_reason":None,
    }
    return active_trade

def check_exit_trade(snap, scan_num):
    """Check SL / Target hit for active trade."""
    global active_trade
    if not active_trade:
        return None

    dte_days = 3
    curr_px  = estimate_premium(snap.spot_price, snap.india_vix, dte_days)
    pnl_pts  = curr_px - active_trade["entry_px"]
    pnl_rs   = round(pnl_pts * active_trade["qty"])

    reason = None
    exit_px = curr_px

    if curr_px <= active_trade["sl_px"]:
        reason  = "STOP_LOSS"
        exit_px = active_trade["sl_px"]
    elif curr_px >= active_trade["target_px"]:
        reason  = "TARGET_HIT"
        exit_px = active_trade["target_px"]
    elif not is_market_open():
        reason  = "MARKET_CLOSE"
        exit_px = curr_px

    if reason:
        final_pnl = round((exit_px - active_trade["entry_px"]) * active_trade["qty"])
        active_trade.update({
            "exit_time":   datetime.now().isoformat(),
            "exit_px":     exit_px,
            "pnl":         final_pnl,
            "exit_reason": reason,
            "status":      "CLOSED"
        })
        session["paper_trades"].append(dict(active_trade))
        closed = dict(active_trade)
        active_trade = None
        return closed
    return None

# ─── Main Loop ────────────────────────────────────────────────────────────────
def main():
    print(f"\n{BOLD}{C}╔═══════════════════════════════════════════════════════════╗")
    print(f"║  📈 NIFTY SCENARIO ENGINE — PAPER TRADING SESSION        ║")
    print(f"║  Date: {date.today()}  |  Capital: ₹{CAPITAL:,.0f}         ║")
    print(f"╚═══════════════════════════════════════════════════════════╝{W}\n")
    print(f"  📁 Session log : {LOG_FILE}")
    print(f"  📝 Blog at 6PM : {BLOG_SCRIPT}")
    print(f"  ⏱️   Scan every  : {SCAN_EVERY_MIN} minutes\n")

    global active_trade, trade_id, daily_pnl, prev_spot, _pcr_history

    engine    = NiftyScenarioEngine()
    scan_num  = 0
    blog_done = False
    last_scan = 0
    daily_pnl = 0.0
    prev_spot = 0.0
    _pcr_history = []

    while True:
        now  = datetime.now()
        t    = (now.hour, now.minute)

        # ── Blog trigger at 6 PM ──────────────────────────────────────────────
        if now.hour >= BLOG_TRIGGER_HR and not blog_done:
            print(f"\n{BOLD}{Y}📝 6 PM — Generating daily blog...{W}")
            try:
                subprocess.run([VENV_PY, BLOG_SCRIPT, LOG_FILE], timeout=120)
                blog_done = True
            except Exception as e:
                print(f"  {R}Blog error: {e}{W}")

        # ── After market close, just wait for blog then exit ─────────────────
        if t > MARKET_CLOSE and blog_done:
            print(f"\n{G}✅ Session complete. Exiting.{W}")
            feed.stop()
            break

        # ── Market not open yet ───────────────────────────────────────────────
        if not is_market_open():
            if t < MARKET_OPEN:
                wait = (MARKET_OPEN[0]*60+MARKET_OPEN[1]) - (now.hour*60+now.minute)
                print(f"  ⏳ Market opens in {wait} min ({MARKET_OPEN[0]:02d}:{MARKET_OPEN[1]:02d})")
                time.sleep(60)
            else:
                time.sleep(30)
            continue

        # ── Scan interval check ───────────────────────────────────────────────
        if time.time() - last_scan < SCAN_EVERY_MIN * 60:
            time.sleep(10)
            continue

        # ═══════════════════════════════════════════════════════════════════
        #  SCAN
        # ═══════════════════════════════════════════════════════════════════
        scan_num += 1
        last_scan = time.time()

        print(f"\n{BOLD}─── Scan #{scan_num:02d}  {now.strftime('%H:%M')} ────────────────────────────────────────{W}")

        snap, meta = get_snapshot()
        if snap is None:
            print(f"  {R}❌ Could not fetch data — skipping scan{W}")
            continue

        source   = meta.get("source", "yfinance")
        chain    = snap.option_chain or []
        src_icon = "🟢" if "NSE" in source else "🟡"
        print(f"  {src_icon} Data: {source} | {meta.get('strikes', len(chain))} strikes")

        # ── Capital Guard kill-switch check ───────────────────────────────────
        guard   = _cap_guard or CapitalGuard(CAPITAL)
        kill_chk= guard.check_daily_kill_switch(daily_pnl)
        if kill_chk["kill_switch_active"]:
            print(f"  {R}🛑 KILL SWITCH ACTIVE: {kill_chk['action']}{W}")
            time.sleep(60)
            continue

        # ── Timing Gate ─────────────────────────────────────────────────────
        timing_chk = _timing.check()
        win_rate   = timing_chk.get("win_rate", 0.5)
        t_win      = timing_chk.get("window", "UNKNOWN")
        t_col      = G if timing_chk["allow_entry"] else Y if win_rate > 0.45 else R
        print(f"  ⏰ Window: {t_col}{t_win}{W} | Win Rate: {win_rate*100:.0f}% | {timing_chk['reason']}")

        # Force exit ALL positions at 15:10 PM
        if timing_chk["force_exit"] and active_trade:
            curr_px = estimate_premium(snap.spot_price, snap.india_vix)
            final_pnl = round((curr_px - active_trade["entry_px"]) * active_trade["qty"])
            active_trade.update({
                "exit_time": datetime.now().isoformat(),
                "exit_px": curr_px, "pnl": final_pnl,
                "exit_reason": "TIME_15:10_FORCE_EXIT", "status": "CLOSED"
            })
            session["paper_trades"].append(dict(active_trade))
            pnl_col = G if final_pnl >= 0 else R
            print(f"  {pnl_col}🛑 FORCE EXIT 15:10: P&L ₹{final_pnl:+,} — theta crush protection!{W}")
            daily_pnl += final_pnl
            active_trade = None



        # ── Scenario Engine ────────────────────────────────────────────────
        out     = engine.analyze(snap)
        regime  = out.market_regime.value
        score   = out.confluence_score
        signal  = out.recommended_strategy.strategy_type.value
        rc      = G if "BULL" in regime else R if "BEAR" in regime else Y
        print(f"  Spot: {C}{snap.spot_price:,.2f}{W}  VIX: {Y}{snap.india_vix:.2f}{W}  Regime: {rc}{regime}{W}")
        print(f"  Confluence: {bar(score)} {score:.0f}/100  Signal: {G if signal != 'NO_TRADE' else Y}{signal}{W}")

        # ── MTF Alignment ──────────────────────────────────────────────────
        try:
            mtf_res  = _mtf.compute(snap)
            mtf_col  = G if mtf_res["recommendation"] in ("BUY","STRONG_BUY") else \
                       R if mtf_res["recommendation"] in ("SELL","STRONG_SELL") else Y
            print(f"  MTF: {mtf_col}{mtf_res['summary']}{W}  → {mtf_col}{mtf_res['recommendation']}{W}")
        except Exception as e:
            mtf_res = {"alignment_score": 50, "recommendation": "NEUTRAL", "aligned": False}

        # ── OI Intelligence ───────────────────────────────────────────────
        try:
            oi_res   = _oi_intel.analyze(chain, snap.spot_price, prev_spot)
            oi_col   = G if oi_res["bias"] == "BULLISH" else R if oi_res["bias"] == "BEARISH" else Y
            pcr      = oi_res["pcr"]
            print(f"  OI: {oi_col}{oi_res['bias']}{W} score={oi_res['oi_score']} | "
                  f"PCR={pcr} | MaxPain=₹{oi_res['max_pain']:,.0f} | "
                  f"CW=₹{oi_res['call_wall']:,.0f} | PW=₹{oi_res['put_wall']:,.0f}")
            if oi_res.get("murarkar"):
                mk = oi_res["murarkar"]
                print(f"  Murarkar: {mk['icon']} {mk['pattern']} ({mk['bias']})")
        except Exception as e:
            oi_res = {"bias": "NEUTRAL", "oi_score": 0, "pcr": 1.0,
                      "max_pain": 0, "call_wall": 0, "put_wall": 0}

        # ── Anti-Spoof Check ─────────────────────────────────────────────
        try:
            spoof_res = _anti_spoof.detect(chain, snap.spot_price)
            if spoof_res["spoof_risk"] != "LOW":
                print(f"  {R}{spoof_res['alert']}{W}")
            else:
                print(f"  🛡️  Trust: {G}{spoof_res['trust_score']}/100 — {spoof_res['alert']}{W}")
        except Exception:
            spoof_res = {"spoof_detected": False, "spoof_risk": "LOW", "trust_score": 75}

        # ── Adaptive Weights Score ────────────────────────────────────────
        try:
            signals_dict = {
                "vix_regime":   max(0, min(100, (25 - snap.india_vix) * 4 + 50)),
                "ema_cross":    80 if snap.ema_short > snap.ema_long else 30,
                "pcr":          80 if oi_res["pcr"] < 0.8 else 40 if oi_res["pcr"] > 1.2 else 55,
                "oi_score":     max(0, min(100, oi_res["oi_score"] + 50)),
                "iv_rank":      max(0, min(100, 100 - snap.india_vix * 3)),
                "mtf_alignment":mtf_res["alignment_score"],
                "anti_spoof":   spoof_res["trust_score"],
                "gex":          60,
            }
            adapted_score = _ada_wts.get_weighted_score(signals_dict)
            print(f"  🧠 Adaptive Score: {C}{adapted_score:.1f}/100{W} "
                  f"(updates={_ada_wts._weights.get('total_updates',0)})")
        except Exception:
            adapted_score = score
            signals_dict  = {}

        # ── Smart Strike Selection ────────────────────────────────────────
        best_strike = None
        if signal not in ("NO_TRADE",) and out.is_trade_allowed and chain:
            try:
                direction   = "CE" if "CALL" in signal or "BULL" in signal else "PE"
                best_strike = _strike_sel.select_best_strike(snap.spot_price, chain, direction)
                if best_strike and best_strike["status"] == "OK":
                    print(f"  🎯 SmartStrike: {G}{direction} ₹{best_strike['strike']}{W} "
                          f"Delta={best_strike['delta']:.2f} | "
                          f"Premium=₹{best_strike['premium']:.1f} | "
                          f"OI={best_strike['oi']:,}")
            except Exception as e:
                best_strike = None

        # ── Exit check with Dynamic Trailing ──────────────────────────────
        exited = check_exit_trade(snap, scan_num)
        if exited:
            pnl_color = G if exited["pnl"] >= 0 else R
            print(f"  {pnl_color}📤 TRADE CLOSED [{exited['exit_reason']}]: "
                  f"{exited['opt_type']} ₹{exited['strike']} "
                  f"@ ₹{exited['exit_px']} | P&L: ₹{exited['pnl']:+,.0f}{W}")
            # Update adaptive weights with real trade outcome
            daily_pnl += exited["pnl"] or 0
            if signals_dict:
                try:
                    _ada_wts.update({"pnl": exited["pnl"], "signals_used": signals_dict})
                    print(f"  🧠 Adaptive weights updated from trade outcome")
                except Exception:
                    pass

        # ── Enter new trade ──────────────────────────────────────────────────
        # Multi-filter gate: spoof + timing + PCR divergence + ADX proxy
        entry_blocked = False
        entry_block_reason = ""

        if not active_trade:
            if spoof_res["spoof_risk"] == "HIGH":
                entry_blocked = True
                entry_block_reason = "🚫 High spoof risk"
            elif not timing_chk["allow_entry"]:
                entry_blocked = True
                entry_block_reason = f"⏰ {timing_chk['reason']}"
            elif len(_pcr_history) >= 3:
                pcr_now  = oi_res.get("pcr", 1.0)
                pcr_prev = _pcr_history[-1]
                spot_up  = snap.spot_price > prev_spot if prev_spot > 0 else False
                if spot_up and (pcr_now < pcr_prev - 0.05) and "BULL" in (regime or ""):
                    entry_blocked = True
                    entry_block_reason = f"📉 PCR Divergence ({pcr_prev:.2f}→{pcr_now:.2f}) distribution signal"
            elif win_rate < 0.45:
                entry_blocked = True
                entry_block_reason = f"⚠️ Low win-rate window ({win_rate*100:.0f}%) — wait"

        if not active_trade and entry_blocked:
            print(f"  {R}{entry_block_reason}{W}")
        elif not active_trade:
            entered = try_enter_trade(snap, out, meta, scan_num)
            if entered and best_strike and best_strike["status"] == "OK":
                active_trade["strike"]   = best_strike["strike"]
                active_trade["entry_px"] = best_strike["premium"] or active_trade["entry_px"]
                sl_px  = round(active_trade["entry_px"] * (1 - SL_PCT), 1)
                tgt_px = round(active_trade["entry_px"] * (1 + TARGET_PCT), 1)
                active_trade["sl_px"]     = sl_px
                active_trade["target_px"] = tgt_px
            if entered:
                print(f"  {G}📈 PAPER TRADE ENTERED:{W} "
                      f"{entered['opt_type']} Rs.{active_trade['strike']} "
                      f"@ Rs.{active_trade['entry_px']} x {entered['lots']} lots "
                      f"| SL: Rs.{active_trade['sl_px']} | Target: Rs.{active_trade['target_px']}")

        # Update PCR history for divergence detection
        _pcr_history.append(oi_res.get("pcr", 1.0))
        if len(_pcr_history) > 10:
            _pcr_history.pop(0)


        # ── Open Trade Status with Dynamic Trailing ─────────────────────
        if active_trade:
            curr_px = estimate_premium(snap.spot_price, snap.india_vix)
            try:
                trail   = _dyn_trail.check_trade(active_trade, curr_px)
                # Update SL with trailing stop
                if trail["new_sl"] > active_trade["sl_px"]:
                    active_trade["sl_px"] = trail["new_sl"]
                pnl_now = round((curr_px - active_trade["entry_px"]) * active_trade["qty"])
                pnl_col = G if pnl_now >= 0 else R
                tier_icon = "🏆" if "TIER_3" in trail["tier"] else "✅" if "TIER_2" in trail["tier"] else "⏳"
                print(f"  {pnl_col}{tier_icon} OPEN: {active_trade['opt_type']} ₹{active_trade['strike']} "
                      f"Entry ₹{active_trade['entry_px']} → Now ₹{curr_px} | "
                      f"P&L: ₹{pnl_now:+,} | Trail SL: ₹{trail['new_sl']} | {trail['action']}{W}")
            except Exception:
                pnl_now = round((curr_px - active_trade["entry_px"]) * active_trade["qty"])
                pnl_col = G if pnl_now >= 0 else R
                print(f"  {pnl_col}📊 OPEN: {active_trade['opt_type']} ₹{active_trade['strike']} "
                      f"Entry ₹{active_trade['entry_px']} → Now ₹{curr_px} | P&L: ₹{pnl_now:+,}{W}")

        # ── Update prev_spot ─────────────────────────────────────────────────
        prev_spot = snap.spot_price

        # ── Save scan record ───────────────────────────────────────────────
        scan_rec = {
            "scan_num":       scan_num,
            "time":           now.isoformat(),
            "source":         source,
            "spot":           snap.spot_price,
            "vix":            snap.india_vix,
            "regime":         regime,
            "confluence":     score,
            "adapted_score":  adapted_score,
            "signal":         signal,
            "trade_active":   bool(active_trade),
            "pcr":            oi_res.get("pcr"),
            "max_pain":       oi_res.get("max_pain"),
            "call_wall":      oi_res.get("call_wall"),
            "put_wall":       oi_res.get("put_wall"),
            "oi_bias":        oi_res.get("bias"),
            "mtf_alignment":  mtf_res.get("alignment_score"),
            "mtf_rec":        mtf_res.get("recommendation"),
            "spoof_risk":     spoof_res.get("spoof_risk"),
            "trust_score":    spoof_res.get("trust_score"),
            "best_strike":    best_strike.get("strike") if best_strike else None,
            "daily_pnl":      daily_pnl,
        }
        session["scans"].append(scan_rec)
        save_session()

    # ─── End of day summary ───────────────────────────────────────────────────
    trades    = session["paper_trades"]
    total_pnl = sum(t["pnl"] or 0 for t in trades)
    wins      = [t for t in trades if (t["pnl"] or 0) > 0]
    losses    = [t for t in trades if (t["pnl"] or 0) <= 0]

    session["summary"] = {
        "total_scans":  scan_num,
        "total_trades": len(trades),
        "wins":         len(wins),
        "losses":       len(losses),
        "total_pnl":    total_pnl,
        "win_rate":     round(len(wins)/len(trades)*100, 1) if trades else 0,
        "end_time":     datetime.now().isoformat(),
    }
    save_session()

    print(f"\n{BOLD}{'─'*60}")
    print(f"📊 SESSION SUMMARY — {date.today()}")
    print(f"{'─'*60}{W}")
    print(f"  Total Scans  : {scan_num}")
    print(f"  Total Trades : {len(trades)}")
    print(f"  Wins / Losses: {len(wins)} / {len(losses)}")
    pnl_c = G if total_pnl >= 0 else R
    print(f"  Total P&L    : {pnl_c}₹{total_pnl:+,}{W}")
    print(f"  Session Log  : {LOG_FILE}\n")


if __name__ == "__main__":
    main()
