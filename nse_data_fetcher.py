#!/usr/bin/env python3
"""
nse_data_fetcher.py — NSE Live Option Chain Fetcher
Multi-source data fetcher: NSE WebSocket → NSE Unofficial API → yfinance fallback

NSE WebSocket Note:
  wss://streamer.nseindia.com/streams/fo/mbp?symbol=NIFTY&expiry=<date>
  ✅ Connect + Subscribe works
  ⚠️  Tick streaming requires NSE browser session (full JS + Akamai fingerprint)
  
Practical Solution:
  - Use unofficial NSE option chain endpoint (no JS required)
  - Falls back to yfinance for spot price if NSE blocked
"""

import json, time, requests, threading
import warnings; warnings.filterwarnings("ignore")
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any

import yfinance as yf
import numpy as np
import pandas as pd

# ─── NSE Endpoints ───────────────────────────────────────────────────────────
NSE_BASE      = "https://www.nseindia.com"
NSE_STREAMER  = "wss://streamer.nseindia.com/streams/fo/mbp"

# These are the actual working NSE API paths (as of 2026)
NSE_ENDPOINTS = {
    "option_chain":  f"{NSE_BASE}/api/option-chain-indices?symbol=NIFTY",
    "indices":       f"{NSE_BASE}/api/allIndices",
    "fo_watch":      f"{NSE_BASE}/api/fo-market-watch?index=NIFTY",
    "live_index":    f"{NSE_BASE}/api/marketStatus",
}


def next_expiry_thursday() -> datetime:
    today = datetime.now()
    d = 3 - today.weekday()
    return today + timedelta(days=d if d > 0 else d + 7)


def next_expiry_str() -> str:
    return next_expiry_thursday().strftime("%d-%b-%Y").upper()  # 20-AUG-2026


def days_to_expiry() -> int:
    return max(1, (next_expiry_thursday().date() - datetime.now().date()).days)


# ─── NSE Session with Anti-Bot Headers ───────────────────────────────────────
class NSEClient:
    """
    NSE HTTP client that maintains session cookies.
    Uses proper warmup sequence to bypass Akamai bot protection.
    """
    WARMUP_PAGES = [
        f"{NSE_BASE}/",
        f"{NSE_BASE}/market-data/live-equity-market",
        f"{NSE_BASE}/option-chain",
    ]

    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent":      "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                               "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept":          "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Referer":         f"{NSE_BASE}/option-chain",
            "X-Requested-With": "XMLHttpRequest",
        })
        self._ready    = False
        self._warmup_t = 0

    def warmup(self):
        if self._ready and time.time() - self._warmup_t < 300:
            return
        for url in self.WARMUP_PAGES:
            try:
                self.s.get(url, timeout=8)
                time.sleep(0.3)
            except Exception:
                pass
        self._ready    = True
        self._warmup_t = time.time()

    def get(self, url: str) -> Optional[dict]:
        self.warmup()
        try:
            r = self.s.get(url, timeout=15)
            if r.status_code == 200 and r.text.strip().startswith("{"):
                return r.json()
        except Exception:
            pass
        return None

    @property
    def ws_cookie(self) -> str:
        """Cookie string for WebSocket upgrade header."""
        return "; ".join(f"{k}={v}" for k, v in self.s.cookies.items())


# ─── Live Option Chain ────────────────────────────────────────────────────────
class NSEOptionChain:
    """
    Fetches live Nifty option chain from NSE.
    WebSocket URL: wss://streamer.nseindia.com/streams/fo/mbp?symbol=NIFTY&expiry=<DATE>
    """

    def __init__(self):
        self.client = NSEClient()
        self._last_data: Optional[Dict] = None
        self._last_ts   = 0

    def fetch(self, symbol: str = "NIFTY", ttl: int = 30) -> Optional[Dict]:
        """Fetch option chain with TTL caching."""
        if self._last_data and time.time() - self._last_ts < ttl:
            return self._last_data

        raw = self.client.get(NSE_ENDPOINTS["option_chain"])
        if not raw:
            return self._last_data  # Return stale cache if available

        records  = raw.get("records", {})
        spot     = float(records.get("underlyingValue", 0))
        expiries = records.get("expiryDates", [])
        rows     = records.get("data", [])

        target_expiry = expiries[0] if expiries else ""

        strikes = []
        ce_oi_total = pe_oi_total = 0

        for row in rows:
            if row.get("expiryDate") != target_expiry:
                continue
            k   = float(row.get("strikePrice", 0))
            ce  = row.get("CE", {})
            pe  = row.get("PE", {})
            c_oi = int(ce.get("openInterest", 0))
            p_oi = int(pe.get("openInterest", 0))
            ce_oi_total += c_oi
            pe_oi_total += p_oi

            iv_ce = float(ce.get("impliedVolatility", 0))
            iv_pe = float(pe.get("impliedVolatility", 0))

            strikes.append({
                "strike":    k,
                "ce_oi":     c_oi,
                "pe_oi":     p_oi,
                "ce_volume": int(ce.get("totalTradedVolume", 0)),
                "pe_volume": int(pe.get("totalTradedVolume", 0)),
                "ce_iv":     iv_ce / 100.0,  # Convert % → decimal
                "pe_iv":     iv_pe / 100.0,
                "ce_ltp":    float(ce.get("lastPrice", 0)),
                "pe_ltp":    float(pe.get("lastPrice", 0)),
                "ce_chg_oi": int(ce.get("changeinOpenInterest", 0)),
                "pe_chg_oi": int(pe.get("changeinOpenInterest", 0)),
                "dte_days":  days_to_expiry(),
            })

        if not strikes or spot == 0:
            return self._last_data

        pcr      = round(pe_oi_total / ce_oi_total, 3) if ce_oi_total else 1.0
        max_pain = self._calc_max_pain(strikes)
        iv_rank  = self._calc_iv_rank_from_chain(strikes, spot)

        self._last_data = {
            "source":      "NSE_LIVE",
            "ws_url":      f"{NSE_STREAMER}?symbol={symbol}&expiry={target_expiry}",
            "spot":        spot,
            "expiry":      target_expiry,
            "expiries":    expiries[:5],
            "dte_days":    days_to_expiry(),
            "pcr":         pcr,
            "pcr_signal":  "BEARISH" if pcr > 1.3 else "BULLISH" if pcr < 0.7 else "NEUTRAL",
            "max_pain":    max_pain,
            "iv_rank":     iv_rank,
            "ce_oi_total": ce_oi_total,
            "pe_oi_total": pe_oi_total,
            "strikes":     strikes,
            "timestamp":   datetime.now().isoformat(),
        }
        self._last_ts = time.time()
        return self._last_data

    def _calc_max_pain(self, strikes: List[Dict]) -> float:
        """Calculate max pain strike."""
        if not strikes:
            return 0.0
        min_loss  = float("inf")
        max_pain  = 0.0
        for row in strikes:
            k    = row["strike"]
            loss = 0
            for s in strikes:
                loss += max(s["strike"] - k, 0) * s["ce_oi"]
                loss += max(k - s["strike"], 0) * s["pe_oi"]
            if loss < min_loss:
                min_loss = loss
                max_pain = k
        return max_pain

    def _calc_iv_rank_from_chain(self, strikes: List[Dict], spot: float) -> float:
        """ATM IV as IV rank proxy."""
        if not strikes:
            return 50.0
        atm = min(strikes, key=lambda x: abs(x["strike"] - spot))
        avg_iv = (atm["ce_iv"] + atm["pe_iv"]) / 2
        # Normalize to 0-100 scale (rough: 10% IV = rank 30, 25% IV = rank 80)
        return min(100, max(0, (avg_iv - 0.08) / 0.25 * 100))

    def get_atm_strike(self, spot: float) -> float:
        return round(spot / 50) * 50

    def get_gamma_walls(self, spot: float) -> Dict[str, float]:
        """Find call wall (highest CE OI) and put wall (highest PE OI)."""
        d = self._last_data
        if not d or not d["strikes"]:
            atm = self.get_atm_strike(spot)
            return {"call_wall": atm + 200, "put_wall": atm - 200}

        above = [s for s in d["strikes"] if s["strike"] > spot]
        below = [s for s in d["strikes"] if s["strike"] < spot]

        call_wall = max(above, key=lambda x: x["ce_oi"])["strike"] if above else spot + 200
        put_wall  = max(below, key=lambda x: x["pe_oi"])["strike"] if below else spot - 200

        return {"call_wall": call_wall, "put_wall": put_wall}


# ─── yfinance Fallback ────────────────────────────────────────────────────────
class YFinanceFallback:
    """Fallback data source using yfinance when NSE API is blocked."""

    @staticmethod
    def get_spot() -> float:
        try:
            h = yf.Ticker("^NSEI").history(period="1d")
            return float(h["Close"].iloc[-1])
        except Exception:
            return 0.0

    @staticmethod
    def get_vix() -> tuple:
        try:
            h = yf.Ticker("^INDIAVIX").history(period="5d")
            cur  = float(h["Close"].iloc[-1])
            prev = float(h["Close"].iloc[-2]) if len(h) > 1 else cur
            return cur, ((cur - prev) / prev) * 100
        except Exception:
            return 15.0, 0.0

    @staticmethod
    def get_ema(span9=9, span21=21) -> tuple:
        try:
            h      = yf.Ticker("^NSEI").history(period="60d")
            closes = h["Close"].values.astype(float)
            ema9   = float(pd.Series(closes).ewm(span=span9,  adjust=False).mean().iloc[-1])
            ema21  = float(pd.Series(closes).ewm(span=span21, adjust=False).mean().iloc[-1])
            return ema9, ema21
        except Exception:
            return 0.0, 0.0

    @staticmethod
    def get_hist_iv() -> List[float]:
        try:
            h      = yf.Ticker("^NSEI").history(period="1y")
            closes = h["Close"].values.astype(float)
            ret    = np.diff(np.log(closes))
            rv     = pd.Series(ret).rolling(21).std().dropna().values * np.sqrt(252) * 100
            return list(rv[-252:])
        except Exception:
            return [15.0] * 50

    @staticmethod
    def synthetic_chain(spot: float, vix: float) -> List[Dict]:
        """Build synthetic option chain from spot + VIX when NSE blocked."""
        atm = round(spot / 50) * 50
        chain = []
        for i in range(-8, 9):
            k = atm + i * 50
            # OI hump centered at ATM — higher OTM strikes have less OI
            oi_weight = max(1000, int(1_000_000 - abs(i) * 80000))
            ce_oi = oi_weight * (9 - max(0, i)) // 10
            pe_oi = oi_weight * (9 + min(0, i)) // 10
            # Skewed IV: PE IV > CE IV (put skew)
            ce_iv = (vix / 100) + max(0, i) * 0.003
            pe_iv = (vix / 100) + max(0, -i) * 0.004 + 0.005
            chain.append({
                "strike":    k,
                "ce_oi":     ce_oi,
                "pe_oi":     pe_oi,
                "ce_volume": ce_oi // 3,
                "pe_volume": pe_oi // 3,
                "ce_iv":     round(ce_iv, 4),
                "pe_iv":     round(pe_iv, 4),
                "ce_ltp":    0.0,
                "pe_ltp":    0.0,
                "ce_chg_oi": 0,
                "pe_chg_oi": 0,
                "dte_days":  days_to_expiry(),
            })
        return chain


# ─── Unified Market Data Provider ─────────────────────────────────────────────
class MarketDataProvider:
    """
    Provides complete market snapshot for NiftyScenarioEngine.
    Priority: NSE Live → yfinance fallback → synthetic chain
    """

    def __init__(self):
        self.nse      = NSEOptionChain()
        self.fallback = YFinanceFallback()
        self._source  = "UNKNOWN"

    def get_full_snapshot(self, capital: float = 100000) -> Dict:
        """
        Returns dict ready to build MarketDataSnapshot.
        Tries NSE first, falls back to yfinance.
        """
        from scenario_engine import MarketDataSnapshot

        # Try NSE live option chain
        oc = self.nse.fetch()

        if oc and oc["spot"] > 0:
            self._source = "NSE_LIVE"
            spot = oc["spot"]
            vix, vix_chg = self.fallback.get_vix()
            ema9, ema21  = self.fallback.get_ema()
            hist_iv      = self.fallback.get_hist_iv()
            chain        = oc["strikes"]
            walls        = self.nse.get_gamma_walls(spot)

        else:
            # yfinance fallback
            self._source = "YFINANCE"
            spot         = self.fallback.get_spot()
            vix, vix_chg = self.fallback.get_vix()
            ema9, ema21  = self.fallback.get_ema()
            hist_iv      = self.fallback.get_hist_iv()
            chain        = self.fallback.synthetic_chain(spot, vix)
            walls        = {"call_wall": round(spot / 50) * 50 + 200,
                            "put_wall":  round(spot / 50) * 50 - 200}
            oc = {
                "pcr": 1.0, "max_pain": round(spot / 50) * 50,
                "iv_rank": 40.0, "expiry": next_expiry_str(),
                "ws_url": f"{NSE_STREAMER}?symbol=NIFTY&expiry={next_expiry_str()}",
            }

        return {
            "snapshot": MarketDataSnapshot(
                timestamp          = datetime.now().isoformat(),
                spot_price         = spot,
                india_vix          = vix,
                vix_change_pct     = vix_chg,
                historical_iv_252d = hist_iv,
                option_chain       = chain,
                ema_short          = ema9,
                ema_long           = ema21,
                account_capital    = capital,
            ),
            "meta": {
                "source":    self._source,
                "ws_url":    oc.get("ws_url", ""),
                "pcr":       oc.get("pcr", 1.0),
                "max_pain":  oc.get("max_pain", 0),
                "iv_rank":   oc.get("iv_rank", 50),
                "expiry":    oc.get("expiry", next_expiry_str()),
                "call_wall": walls["call_wall"],
                "put_wall":  walls["put_wall"],
                "dte_days":  days_to_expiry(),
            }
        }

    @property
    def source(self) -> str:
        return self._source

    def ws_url(self) -> str:
        return f"{NSE_STREAMER}?symbol=NIFTY&expiry={next_expiry_str()}"


# ─── Quick Test ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    from scenario_engine import NiftyScenarioEngine

    G="\033[92m"; Y="\033[93m"; R="\033[91m"; W="\033[0m"; BOLD="\033[1m"; C="\033[96m"

    print(f"\n{BOLD}{C}{'='*65}{W}")
    print(f"{BOLD}{C}  NSE MARKET DATA PROVIDER — Live Test{W}")
    print(f"{BOLD}{C}{'='*65}{W}")
    print(f"\n  📡 WebSocket URL:")
    print(f"     wss://streamer.nseindia.com/streams/fo/mbp")
    print(f"     ?symbol=NIFTY&expiry={next_expiry_str()}")
    print(f"\n  ⏱️  Fetching live data...\n")

    provider = MarketDataProvider()
    data     = provider.get_full_snapshot(capital=100000)
    snap     = data["snapshot"]
    meta     = data["meta"]

    print(f"  Data Source : {G}{provider.source}{W}")
    print(f"  NSE WS URL  : {meta['ws_url']}")
    print(f"  Expiry      : {meta['expiry']}  ({meta['dte_days']} days left)")
    print(f"\n  📊 Market Snapshot:")
    print(f"     Spot     : {C}₹{snap.spot_price:,.2f}{W}")
    print(f"     VIX      : {Y}{snap.india_vix:.2f} ({snap.vix_change_pct:+.2f}%){W}")
    print(f"     EMA 9/21 : {snap.ema_short:,.2f} / {snap.ema_long:,.2f}")
    print(f"     PCR      : {meta['pcr']}  ({G if meta['pcr'] < 0.7 else R if meta['pcr'] > 1.3 else Y}"
          f"{'BULLISH' if meta['pcr'] < 0.7 else 'BEARISH' if meta['pcr'] > 1.3 else 'NEUTRAL'}{W})")
    print(f"     Max Pain : ₹{meta['max_pain']:,.0f}")
    print(f"     IV Rank  : {meta['iv_rank']:.1f}/100")
    print(f"     Call Wall: ₹{meta['call_wall']:,.0f}")
    print(f"     Put Wall : ₹{meta['put_wall']:,.0f}")
    print(f"     Strikes  : {len(snap.option_chain)} loaded")

    print(f"\n  🧠 Running Scenario Engine...")
    engine = NiftyScenarioEngine()
    output = engine.analyze(snap)

    print(f"\n  🎯 Regime     : {G if 'BULL' in output.market_regime.value else R}{output.market_regime.value}{W}")
    print(f"  🔢 Confluence : {output.confluence_score:.1f}/100")
    print(f"  📈 Strategy   : {G}{output.recommended_strategy.strategy_type.value}{W}")
    print(f"  ✅ Trade OK   : {output.is_trade_allowed}")
    if output.position_sizing:
        print(f"  📦 Lots       : {output.position_sizing.num_lots}")
        print(f"  💰 Risk       : ₹{output.position_sizing.total_capital_at_risk:,.0f}")

    if output.recommended_strategy.entry_rules:
        print(f"\n  📌 Entry Rules:")
        for r in output.recommended_strategy.entry_rules:
            print(f"     • {r}")

    print(f"\n{BOLD}{C}{'='*65}{W}\n")
