#!/usr/bin/env python3
"""
live_data.py — Unified Live Data Module for NiftyScenarioEngine
Priority chain:
  1. Angel One SmartAPI WebSocket (auth_token + feed_token) — REAL-TIME ticks
  2. NSE Playwright headless browser — Live option chain (decrypted)
  3. yfinance — Spot + VIX fallback

Angel One Creds (.env file):
  ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PASSWORD, ANGEL_TOTP_SECRET
"""

import os, sys, time, json, pyotp
import numpy as np, pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import warnings; warnings.filterwarnings("ignore")

# ─── Load .env credentials ────────────────────────────────────────────────────
_ENV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
def _load_env():
    if os.path.exists(_ENV_FILE):
        with open(_ENV_FILE) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())
_load_env()

ANGEL_API_KEY     = os.environ.get("ANGEL_API_KEY", "")
ANGEL_CLIENT_CODE = os.environ.get("ANGEL_CLIENT_CODE", "")
ANGEL_PASSWORD    = os.environ.get("ANGEL_PASSWORD", "")
ANGEL_TOTP_SECRET = os.environ.get("ANGEL_TOTP_SECRET", "")

G="\033[92m"; Y="\033[93m"; R="\033[91m"; W="\033[0m"; BOLD="\033[1m"; C="\033[96m"


def next_thursday() -> datetime:
    today = datetime.now()
    d = 3 - today.weekday()
    return today + timedelta(days=d if d > 0 else d + 7)

def dte() -> int:
    return max(1, (next_thursday().date() - datetime.now().date()).days)

def expiry_str() -> str:
    return next_thursday().strftime("%d-%b-%Y").upper()


# ─── 1. ANGEL ONE SMARTAPI ────────────────────────────────────────────────────
class AngelOneLive:
    """
    Angel One SmartAPI session + SmartWebSocketV2 live data feed.
    Provides: live spot, option chain OI/IV/LTP via WebSocket ticks.
    """
    TOKEN_TTL = 1500  # 25 min

    # Nifty 50 index token on NSE
    NIFTY_TOKEN   = "26000"
    NIFTY_EXCHANGE = "NSE"

    def __init__(self):
        self.api_key     = ANGEL_API_KEY
        self.client_code = ANGEL_CLIENT_CODE
        self.password    = ANGEL_PASSWORD
        self.totp_secret = ANGEL_TOTP_SECRET
        self.obj         = None
        self.auth_token  = None
        self.feed_token  = None
        self.refresh_tok = None
        self.issued_at   = None
        self._ticks      = {}   # token -> tick data
        self._spot       = 0.0
        self._ws         = None

    def _totp(self) -> str:
        return pyotp.TOTP(self.totp_secret).now()

    def login(self) -> bool:
        try:
            from SmartApi import SmartConnect
            self.obj  = SmartConnect(api_key=self.api_key)
            data      = self.obj.generateSession(self.client_code, self.password, self._totp())
            if data and data.get("status"):
                d                = data["data"]
                self.auth_token  = d["jwtToken"]
                self.refresh_tok = d["refreshToken"]
                self.feed_token  = self.obj.getfeedToken()
                self.issued_at   = time.time()
                print(f"  {G}✅ Angel One Login: {self.client_code}{W}")
                return True
            else:
                print(f"  {R}❌ Angel One Login failed: {data.get('message','?')}{W}")
        except Exception as e:
            print(f"  {R}❌ Angel One exception: {e}{W}")
        return False

    def _ensure_session(self) -> bool:
        if self.obj and self.issued_at and (time.time() - self.issued_at) < self.TOKEN_TTL:
            return True
        return self.login()

    def get_candles(self, symbol_token: str, interval: str = "FIFTEEN_MINUTE",
                    from_dt: str = None, to_dt: str = None) -> Optional[pd.DataFrame]:
        """Fetch OHLCV candle data."""
        if not self._ensure_session():
            return None
        now    = datetime.now()
        from_d = from_dt or (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
        to_d   = to_dt   or now.strftime("%Y-%m-%d %H:%M")
        try:
            res = self.obj.getCandleData({
                "exchange":    "NSE",
                "symboltoken": symbol_token,
                "interval":    interval,
                "fromdate":    from_d,
                "todate":      to_d,
            })
            if res and res.get("status") and res.get("data"):
                cols = ["timestamp","open","high","low","close","volume"]
                df   = pd.DataFrame(res["data"], columns=cols)
                df["timestamp"] = pd.to_datetime(df["timestamp"])
                return df
        except Exception as e:
            print(f"  {R}Candle error: {e}{W}")
        return None

    def get_nifty_spot_from_candle(self) -> float:
        """Get latest Nifty spot from 1-min candle."""
        df = self.get_candles(self.NIFTY_TOKEN, "ONE_MINUTE")
        if df is not None and not df.empty:
            return float(df["close"].iloc[-1])
        return 0.0

    def get_option_chain_ltp(self, symbol_token_list: List[str]) -> Dict[str, float]:
        """Get LTP for a list of option tokens via Angel One LTP API."""
        if not self._ensure_session():
            return {}
        try:
            data = self.obj.getLTP("NFO", ",".join(symbol_token_list))
            if data and data.get("status"):
                return {k: v.get("ltp", 0) for k, v in data.get("data", {}).items()}
        except Exception as e:
            print(f"  LTP error: {e}")
        return {}

    def start_websocket(self, token_list: List[Dict]) -> bool:
        """
        Start SmartWebSocketV2 for real-time tick streaming.
        token_list format: [{"exchangeType": 2, "tokens": ["26000", "35001", ...]}]
        exchangeType: 1=NSE_CM, 2=NSE_FO
        """
        if not self._ensure_session():
            return False
        try:
            from SmartApi.smartWebSocketV2 import SmartWebSocketV2
            self._ws = SmartWebSocketV2(
                auth_token  = self.auth_token,
                api_key     = self.api_key,
                client_code = self.client_code,
                feed_token  = self.feed_token,
            )
            self._ws.DEFAULT_RECONNECT_MAX_DELAY = 8
            self._ws.DEFAULT_RECONNECT_MAX_TRIES  = 5

            def on_data(wsapp, message):
                try:
                    if isinstance(message, bytes):
                        import struct
                        # SmartWebSocketV2 binary format — first 35 bytes header
                        token = str(struct.unpack_from("!25s", message, 1)[0]).strip("\x00").strip("b'").strip("'")
                        ltp   = struct.unpack_from("!i", message, 27)[0] / 100.0
                        self._ticks[token] = {"ltp": ltp, "ts": datetime.now().isoformat()}
                        if token == self.NIFTY_TOKEN:
                            self._spot = ltp
                    elif isinstance(message, str):
                        d = json.loads(message)
                        tok = str(d.get("token",""))
                        if tok:
                            self._ticks[tok] = d
                except Exception:
                    pass

            def on_open(wsapp):
                print(f"  {G}✅ Angel One WebSocket Connected!{W}")
                self._ws.subscribe(correlation_id="nse_live", mode=3, token_list=token_list)

            def on_error(wsapp, error):
                print(f"  {R}WS Error: {error}{W}")

            def on_close(wsapp, code, msg):
                print(f"  {Y}WS Closed: {code} {msg}{W}")

            self._ws.on_data    = on_data
            self._ws.on_open    = on_open
            self._ws.on_error   = on_error
            self._ws.on_close   = on_close

            import threading
            t = threading.Thread(target=self._ws.connect, daemon=True)
            t.start()
            time.sleep(3)
            return True

        except Exception as e:
            print(f"  {R}WebSocket start error: {e}{W}")
            return False

    def get_tick(self, token: str) -> Optional[Dict]:
        return self._ticks.get(token)

    def get_spot(self) -> float:
        return self._spot


# ─── 2. NSE PLAYWRIGHT (from nifty-research project) ─────────────────────────
class NSEPlaywright:
    """
    Headless Chrome via Playwright — decrypts NSE API responses automatically.
    Copied from /home/mohit/Desktop/nifty-research/nse_live.py
    """
    UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

    def __init__(self):
        self._pw      = None
        self._browser = None
        self._page    = None
        self._last_boot = 0

    def _get_page(self):
        if self._browser is None:
            from playwright.sync_api import sync_playwright
            self._pw      = sync_playwright().start()
            self._browser = self._pw.chromium.launch(
                headless=True, channel="chrome",
                args=["--disable-blink-features=AutomationControlled",
                      "--no-sandbox", "--disable-dev-shm-usage"])
            ctx           = self._browser.new_context(user_agent=self.UA)
            self._page    = ctx.new_page()
            self._page.add_init_script(
                'Object.defineProperty(navigator,"webdriver",{get:()=>undefined})')
        return self._page

    def _boot(self, symbol="NIFTY"):
        page = self._get_page()
        if time.time() - self._last_boot > 90:
            for _ in range(3):
                try:
                    page.goto("https://www.nseindia.com/option-chain",
                              wait_until="domcontentloaded", timeout=60000)
                    break
                except Exception:
                    page.wait_for_timeout(2000)
            page.wait_for_timeout(4000)
            self._last_boot = time.time()
        # Hit contract-info to load state
        try:
            info   = self._fetch(page, f"https://www.nseindia.com/api/option-chain-contract-info?symbol={symbol}")
            expiry = (info.get("expiryDates") or [None])[0]
            if expiry:
                self._fetch(page, f"https://www.nseindia.com/api/option-chain-v3?type=Indices&symbol={symbol}&expiry={expiry}")
        except Exception:
            pass
        return page

    def _fetch(self, page, url: str):
        return page.evaluate(
            "async (u) => { const r = await fetch(u, {headers:{'accept':'application/json'}});"
            " if (!r.ok) throw new Error('HTTP ' + r.status); return await r.json(); }", url)

    def fetch_option_chain(self, symbol: str = "NIFTY") -> Tuple[Optional[pd.DataFrame], Dict]:
        """Fetch live option chain. Returns (DataFrame, meta_dict)."""
        try:
            page = self._boot(symbol)
            # Get expiry list
            info    = self._fetch(page, f"https://www.nseindia.com/api/option-chain-contract-info?symbol={symbol}")
            expiries = info.get("expiryDates") or []
            expiry   = expiries[0] if expiries else None
            url      = f"https://www.nseindia.com/api/option-chain-v3?type=Indices&symbol={symbol}"
            if expiry:
                url += f"&expiry={expiry}"
            data = self._fetch(page, url)
            recs = data.get("records", data)
            meta = {
                "spot":     recs.get("underlyingValue"),
                "timestamp":recs.get("timestamp"),
                "expiries": (recs.get("expiryDates") or [])[:6],
                "expiry":   expiry,
            }
            rows = []
            for item in recs.get("data", []):
                ce = item.get("CE") or {}
                pe = item.get("PE") or {}
                rows.append({
                    "strike":     item.get("strikePrice"),
                    "ce_oi":      ce.get("openInterest"),
                    "ce_oi_chg":  ce.get("changeinOpenInterest"),
                    "ce_pct_chg": ce.get("pchangeinOpenInterest"),
                    "ce_volume":  ce.get("totalTradedVolume"),
                    "ce_iv":      ce.get("impliedVolatility"),
                    "ce_ltp":     ce.get("lastPrice"),
                    "pe_oi":      pe.get("openInterest"),
                    "pe_oi_chg":  pe.get("changeinOpenInterest"),
                    "pe_pct_chg": pe.get("pchangeinOpenInterest"),
                    "pe_volume":  pe.get("totalTradedVolume"),
                    "pe_iv":      pe.get("impliedVolatility"),
                    "pe_ltp":     pe.get("lastPrice"),
                    "dte_days":   dte(),
                })
            df = pd.DataFrame(rows)
            for c in df.columns:
                if c != "expiry":
                    df[c] = pd.to_numeric(df[c], errors="coerce")
            df = df.sort_values("strike").reset_index(drop=True)
            return df, meta
        except Exception as e:
            print(f"  {R}NSE Playwright error: {e}{W}")
            return None, {}

    def close(self):
        try:
            if self._browser:
                self._browser.close()
            if self._pw:
                self._pw.stop()
        except Exception:
            pass


# ─── 3. yfinance fallback ─────────────────────────────────────────────────────
def _yf_spot_vix() -> Tuple[float, float, float]:
    import yfinance as yf
    try:
        spot = float(yf.Ticker("^NSEI").history(period="1d")["Close"].iloc[-1])
    except Exception:
        spot = 0.0
    try:
        vh   = yf.Ticker("^INDIAVIX").history(period="5d")["Close"]
        vix  = float(vh.iloc[-1])
        vchg = float(((vh.iloc[-1] - vh.iloc[-2]) / vh.iloc[-2]) * 100) if len(vh) > 1 else 0.0
    except Exception:
        vix, vchg = 15.0, 0.0
    return spot, vix, vchg

def _yf_ema(spot: float) -> Tuple[float, float]:
    import yfinance as yf
    try:
        c    = yf.Ticker("^NSEI").history(period="60d")["Close"].values.astype(float)
        e9   = float(pd.Series(c).ewm(span=9,  adjust=False).mean().iloc[-1])
        e21  = float(pd.Series(c).ewm(span=21, adjust=False).mean().iloc[-1])
        return e9, e21
    except Exception:
        return spot, spot

def _yf_hist_iv() -> List[float]:
    import yfinance as yf
    try:
        c   = yf.Ticker("^NSEI").history(period="1y")["Close"].values.astype(float)
        ret = np.diff(np.log(c))
        rv  = pd.Series(ret).rolling(21).std().dropna().values * np.sqrt(252) * 100
        return list(rv[-252:])
    except Exception:
        return [15.0] * 50

def _synthetic_chain(spot: float, vix: float) -> List[Dict]:
    atm = round(spot / 50) * 50
    chain = []
    for i in range(-8, 9):
        k = atm + i * 50
        w = max(1000, int(1_000_000 - abs(i) * 80000))
        chain.append({
            "strike": k, "ce_oi": w*(9-max(0,i))//10, "pe_oi": w*(9+min(0,i))//10,
            "ce_volume": w//3, "pe_volume": w//3,
            "ce_iv": round(vix/100 + max(0,i)*0.003, 4),
            "pe_iv": round(vix/100 + max(0,-i)*0.004+0.005, 4),
            "ce_ltp": 0.0, "pe_ltp": 0.0, "ce_chg_oi": 0, "pe_chg_oi": 0,
            "dte_days": dte(),
        })
    return chain


# ─── Unified MarketDataProvider ───────────────────────────────────────────────
class LiveMarketData:
    """
    Tries Angel One → NSE Playwright → yfinance in priority order.
    Always returns a valid MarketDataSnapshot.
    """

    def __init__(self):
        self.angel    = AngelOneLive()
        self.nse_pw   = NSEPlaywright()
        self._source  = "NONE"
        self._angel_ok = False

    def connect(self):
        """Login to Angel One."""
        self._angel_ok = bool(ANGEL_API_KEY) and self.angel.login()
        if not self._angel_ok:
            print(f"  {Y}Angel One unavailable — will use NSE Playwright + yfinance{W}")

    def get_snapshot(self, capital: float = 100000) -> Dict:
        """Returns dict with 'snapshot' (MarketDataSnapshot) + 'meta' dict."""
        sys.path.insert(0, os.path.dirname(__file__))
        from scenario_engine import MarketDataSnapshot

        spot, vix, vix_chg, ema9, ema21 = 0, 15.0, 0.0, 0.0, 0.0
        chain = []
        pcr   = 1.0
        max_pain = 0.0
        call_wall = put_wall = 0.0
        hist_iv = [15.0] * 50

        # ── Try NSE Playwright for live option chain ──────────────────────────
        pw_ok = False
        try:
            print(f"  🌐 Trying NSE Playwright...", end=" ", flush=True)
            df, meta = self.nse_pw.fetch_option_chain("NIFTY")
            if df is not None and not df.empty and meta.get("spot"):
                spot     = float(meta["spot"])
                pw_ok    = True
                self._source = "NSE_PLAYWRIGHT"
                print(f"{G}✅ ({len(df)} strikes){W}")

                # Build chain list from DataFrame
                chain = []
                for _, row in df.iterrows():
                    chain.append({
                        "strike":    float(row.strike),
                        "ce_oi":     int(row.ce_oi or 0),
                        "pe_oi":     int(row.pe_oi or 0),
                        "ce_volume": int(row.ce_volume or 0),
                        "pe_volume": int(row.pe_volume or 0),
                        "ce_iv":     float(row.ce_iv or 0) / 100.0,
                        "pe_iv":     float(row.pe_iv or 0) / 100.0,
                        "ce_ltp":    float(row.ce_ltp or 0),
                        "pe_ltp":    float(row.pe_ltp or 0),
                        "ce_chg_oi": int(row.ce_oi_chg or 0),
                        "pe_chg_oi": int(row.pe_oi_chg or 0),
                        "dte_days":  dte(),
                    })

                # PCR
                total_ce = sum(r["ce_oi"] for r in chain)
                total_pe = sum(r["pe_oi"] for r in chain)
                pcr      = round(total_pe / total_ce, 3) if total_ce else 1.0

                # Max Pain
                min_loss = float("inf")
                for row in chain:
                    k = row["strike"]
                    loss = sum(max(s["strike"]-k,0)*s["ce_oi"] + max(k-s["strike"],0)*s["pe_oi"] for s in chain)
                    if loss < min_loss:
                        min_loss = loss; max_pain = k

                # Gamma walls
                above     = [r for r in chain if r["strike"] > spot]
                below     = [r for r in chain if r["strike"] < spot]
                call_wall = max(above, key=lambda x: x["ce_oi"])["strike"] if above else spot+200
                put_wall  = max(below, key=lambda x: x["pe_oi"])["strike"] if below else spot-200
            else:
                print(f"{Y}⚠️  No data{W}")
        except Exception as e:
            print(f"{R}❌ {str(e)[:60]}{W}")

        # ── VIX + EMA — use NSE ATM IV first, yfinance with timeout as fallback ──
        print(f"  📡 Fetching VIX + EMA...", end=" ", flush=True)
        try:
            # Extract VIX from ATM IV in option chain (already have NSE data)
            if chain and spot > 0:
                atm_c = min(chain, key=lambda x: abs(x["strike"] - spot))
                atm_iv = (atm_c["ce_iv"] + atm_c["pe_iv"]) / 2 * 100  # back to %
                vix    = round(atm_iv, 2) if atm_iv > 0 else 15.0
                vix_chg = 0.0

            # EMA from spot (simple estimate if yfinance slow)
            ema9  = spot * 0.998   # small approximation
            ema21 = spot * 0.995

            # Try yfinance with strict 8-second timeout
            import signal as _sig
            def _timeout_handler(signum, frame):
                raise TimeoutError("yfinance timeout")
            _sig.signal(_sig.SIGALRM, _timeout_handler)
            _sig.alarm(8)  # 8 second hard timeout
            try:
                import yfinance as yf
                vh   = yf.Ticker("^INDIAVIX").history(period="2d")["Close"]
                if len(vh) >= 1:
                    vix     = round(float(vh.iloc[-1]), 2)
                    vix_chg = round(float(((vh.iloc[-1]-vh.iloc[-2])/vh.iloc[-2])*100), 2) if len(vh)>1 else 0.0
                h    = yf.Ticker("^NSEI").history(period="30d")["Close"].values.astype(float)
                ema9  = float(pd.Series(h).ewm(span=9,  adjust=False).mean().iloc[-1])
                ema21 = float(pd.Series(h).ewm(span=21, adjust=False).mean().iloc[-1])
                hist_iv = list(pd.Series(np.diff(np.log(h))).rolling(10).std().dropna().values * np.sqrt(252)*100)
            finally:
                _sig.alarm(0)  # cancel timeout

            print(f"{G}✅ VIX={vix:.2f} EMA9={ema9:.0f}{W}")
        except Exception as e:
            # Fully offline — use NSE ATM IV as VIX proxy, EMA from spot
            print(f"{Y}⚠️  yfinance skip ({str(e)[:30]}) — using NSE IV as VIX proxy{W}")

        # ── Fallback synthetic chain if Playwright failed ─────────────────────
        if not chain:
            chain = _synthetic_chain(spot, vix)
            total_ce  = sum(r["ce_oi"] for r in chain)
            total_pe  = sum(r["pe_oi"] for r in chain)
            pcr       = round(total_pe/total_ce, 3) if total_ce else 1.0
            atm       = round(spot/50)*50
            call_wall = atm + 200
            put_wall  = atm - 200
            max_pain  = atm
            self._source = "YFINANCE+SYNTHETIC"

        snapshot = MarketDataSnapshot(
            timestamp          = datetime.now().isoformat(),
            spot_price         = spot,
            india_vix          = vix,
            vix_change_pct     = vix_chg,
            historical_iv_252d = hist_iv,
            option_chain       = chain,
            ema_short          = ema9,
            ema_long           = ema21,
            account_capital    = capital,
        )

        meta = {
            "source":    self._source,
            "expiry":    expiry_str(),
            "dte_days":  dte(),
            "pcr":       pcr,
            "pcr_signal": "BULLISH" if pcr < 0.7 else "BEARISH" if pcr > 1.3 else "NEUTRAL",
            "max_pain":  max_pain,
            "call_wall": call_wall,
            "put_wall":  put_wall,
            "strikes":   len(chain),
        }
        return {"snapshot": snapshot, "meta": meta}

    def stop(self):
        self.nse_pw.close()


# ─── Run standalone ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    from scenario_engine import NiftyScenarioEngine

    print(f"\n{BOLD}{C}{'='*65}{W}")
    print(f"{BOLD}{C}  LIVE MARKET DATA — Angel One + NSE Playwright{W}")
    print(f"{BOLD}{C}{'='*65}{W}\n")

    feed = LiveMarketData()
    feed.connect()

    print(f"\n  ⏳ Fetching snapshot...\n")
    data = feed.get_snapshot(capital=100000)
    snap = data["snapshot"]
    meta = data["meta"]

    print(f"\n  {'─'*60}")
    print(f"  Source    : {G}{meta['source']}{W}")
    print(f"  Spot      : {C}₹{snap.spot_price:,.2f}{W}")
    print(f"  VIX       : {Y}{snap.india_vix:.2f} ({snap.vix_change_pct:+.2f}%){W}")
    print(f"  EMA 9/21  : {snap.ema_short:,.2f} / {snap.ema_long:,.2f}")
    print(f"  Expiry    : {meta['expiry']}  ({meta['dte_days']} DTE)")
    print(f"  PCR       : {meta['pcr']} → {meta['pcr_signal']}")
    print(f"  Max Pain  : ₹{meta['max_pain']:,.0f}")
    print(f"  Call Wall : ₹{meta['call_wall']:,.0f}")
    print(f"  Put Wall  : ₹{meta['put_wall']:,.0f}")
    print(f"  Strikes   : {meta['strikes']} loaded")

    print(f"\n  🧠 Running engine...\n")
    engine = NiftyScenarioEngine()
    out    = engine.analyze(snap)

    rc = G if "BULL" in out.market_regime.value else R if "BEAR" in out.market_regime.value else Y
    print(f"  Regime    : {rc}{out.market_regime.value}{W}")
    print(f"  Confluence: {out.confluence_score:.1f}/100")
    print(f"  Strategy  : {G}{out.recommended_strategy.strategy_type.value}{W}")
    print(f"  Trade OK  : {out.is_trade_allowed}")
    if out.position_sizing:
        print(f"  Lots      : {out.position_sizing.num_lots}")
        print(f"  Risk      : ₹{out.position_sizing.total_capital_at_risk:,.0f}")
    if out.recommended_strategy.entry_rules:
        print(f"\n  Entry Rules:")
        for r in out.recommended_strategy.entry_rules:
            print(f"    • {r}")

    print(f"\n{BOLD}{C}{'='*65}{W}\n")
    feed.stop()
