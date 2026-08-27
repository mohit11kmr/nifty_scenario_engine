#!/usr/bin/env python3
"""
nse_live_feed.py — NSE Real-Time Option Chain WebSocket Feed
Connects to NSE streamer WebSocket for live Nifty FO MBP data.
Falls back to NSE REST API with proper session management.

Usage:
    from nse_live_feed import NSELiveFeed
    feed = NSELiveFeed()
    chain = feed.get_option_chain()   # Returns parsed option chain dict
"""

import json
import time
import threading
import requests
import websocket
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any

# ─── Config ───────────────────────────────────────────────────────────────────
NSE_BASE      = "https://www.nseindia.com"
NSE_STREAMER  = "wss://streamer.nseindia.com/streams/fo/mbp"
NSE_OC_API    = f"{NSE_BASE}/api/option-chain-indices"
NSE_OC_API_V2 = f"{NSE_BASE}/api/liveequity-derivatives"  # alternative endpoint

HEADERS_BROWSER = {
    "User-Agent":      "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept":          "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9,hi;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer":         f"{NSE_BASE}/option-chain",
    "Origin":          NSE_BASE,
    "Connection":      "keep-alive",
    "DNT":             "1",
}


def next_thursday() -> str:
    """Return next Thursday date in NSE format: 21-AUG-2026"""
    today = datetime.now()
    days_ahead = 3 - today.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    expiry = today + timedelta(days=days_ahead)
    return expiry.strftime("%d-%b-%Y").upper()


def next_thursday_dt() -> datetime:
    today = datetime.now()
    days_ahead = 3 - today.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    return today + timedelta(days=days_ahead)


# ─── NSE Session Manager ──────────────────────────────────────────────────────
class NSESession:
    """Manages NSE HTTP session with proper cookie warmup."""

    WARMUP_URLS = [
        f"{NSE_BASE}/",
        f"{NSE_BASE}/market-data/live-equity-market",
        f"{NSE_BASE}/option-chain",
        f"{NSE_BASE}/market-data/fo-market-watch",
    ]

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(HEADERS_BROWSER)
        self._warmed_up = False
        self._last_warmup = 0

    def warmup(self, force=False):
        now = time.time()
        if not force and self._warmed_up and (now - self._last_warmup) < 300:
            return
        for url in self.WARMUP_URLS:
            try:
                self.session.get(url, timeout=10)
                time.sleep(0.5)
            except Exception:
                pass
        self._warmed_up = True
        self._last_warmup = time.time()

    def get(self, url: str, **kwargs) -> requests.Response:
        self.warmup()
        return self.session.get(url, timeout=15, **kwargs)

    @property
    def cookies(self) -> Dict:
        return dict(self.session.cookies)

    @property
    def cookie_header(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.cookies.items())


# ─── Option Chain Data Models ─────────────────────────────────────────────────
class OptionChainEntry:
    def __init__(self, strike: float, expiry: str,
                 ce_oi: int = 0, ce_vol: int = 0, ce_iv: float = 0,
                 ce_ltp: float = 0, ce_chg_oi: int = 0,
                 pe_oi: int = 0, pe_vol: int = 0, pe_iv: float = 0,
                 pe_ltp: float = 0, pe_chg_oi: int = 0):
        self.strike    = strike
        self.expiry    = expiry
        self.ce_oi     = ce_oi
        self.ce_vol    = ce_vol
        self.ce_iv     = ce_iv
        self.ce_ltp    = ce_ltp
        self.ce_chg_oi = ce_chg_oi
        self.pe_oi     = pe_oi
        self.pe_vol    = pe_vol
        self.pe_iv     = pe_iv
        self.pe_ltp    = pe_ltp
        self.pe_chg_oi = pe_chg_oi

    def to_dict(self) -> Dict:
        return {
            "strike":    self.strike,
            "ce_oi":     self.ce_oi,
            "pe_oi":     self.pe_oi,
            "ce_volume": self.ce_vol,
            "pe_volume": self.pe_vol,
            "ce_iv":     self.ce_iv / 100 if self.ce_iv > 1 else self.ce_iv,
            "pe_iv":     self.pe_iv / 100 if self.pe_iv > 1 else self.pe_iv,
            "ce_ltp":    self.ce_ltp,
            "pe_ltp":    self.pe_ltp,
            "ce_chg_oi": self.ce_chg_oi,
            "pe_chg_oi": self.pe_chg_oi,
            "dte_days":  (next_thursday_dt() - datetime.now()).days + 1,
        }


# ─── NSE REST Option Chain Fetcher ───────────────────────────────────────────
class NSEOptionChainREST:
    """Fetches option chain via NSE REST API with session management."""

    def __init__(self):
        self.nse = NSESession()
        self._cache: Optional[Dict] = None
        self._cache_time: float = 0
        self.CACHE_TTL = 30  # 30 second cache

    def _fetch_raw(self, symbol: str = "NIFTY") -> Optional[Dict]:
        # Try multiple endpoints — NSE changes API paths periodically
        endpoints = [
            f"{NSE_OC_API}?symbol={symbol}",
            f"{NSE_BASE}/api/option-chain-equities?symbol={symbol}",
            f"{NSE_BASE}/api/allIndices",
        ]
        for url in endpoints:
            try:
                resp = self.nse.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    # Validate it has option chain structure
                    if "records" in data or "data" in data:
                        return data
                    # allIndices doesn't have OC — skip
            except Exception as e:
                print(f"  [NSE REST] {url.split('/')[-1]}: {e}")
        print("  [NSE REST] All endpoints failed")
        return None

    def get_option_chain(self, symbol: str = "NIFTY",
                         expiry: Optional[str] = None) -> Optional[Dict]:
        """Returns parsed option chain as dict with spot + strikes."""
        # Cache check
        if self._cache and (time.time() - self._cache_time) < self.CACHE_TTL:
            return self._cache

        raw = self._fetch_raw(symbol)
        if not raw:
            return None

        records   = raw.get("records", {})
        spot      = records.get("underlyingValue", 0)
        expiries  = records.get("expiryDates", [])
        data      = records.get("data", [])

        # Filter by expiry
        target_expiry = expiry or (expiries[0] if expiries else None)

        entries: List[OptionChainEntry] = []
        total_ce_oi = 0
        total_pe_oi = 0

        for row in data:
            if target_expiry and row.get("expiryDate") != target_expiry:
                continue
            strike = row.get("strikePrice", 0)
            ce     = row.get("CE", {})
            pe     = row.get("PE", {})

            entry = OptionChainEntry(
                strike    = strike,
                expiry    = row.get("expiryDate", ""),
                ce_oi     = ce.get("openInterest", 0),
                ce_vol    = ce.get("totalTradedVolume", 0),
                ce_iv     = ce.get("impliedVolatility", 0),
                ce_ltp    = ce.get("lastPrice", 0),
                ce_chg_oi = ce.get("changeinOpenInterest", 0),
                pe_oi     = pe.get("openInterest", 0),
                pe_vol    = pe.get("totalTradedVolume", 0),
                pe_iv     = pe.get("impliedVolatility", 0),
                pe_ltp    = pe.get("lastPrice", 0),
                pe_chg_oi = pe.get("changeinOpenInterest", 0),
            )
            entries.append(entry)
            total_ce_oi += entry.ce_oi
            total_pe_oi += entry.pe_oi

        pcr = round(total_pe_oi / total_ce_oi, 3) if total_ce_oi > 0 else 1.0

        result = {
            "spot":        spot,
            "expiry":      target_expiry,
            "expiries":    expiries[:5],
            "pcr":         pcr,
            "total_ce_oi": total_ce_oi,
            "total_pe_oi": total_pe_oi,
            "strikes":     [e.to_dict() for e in entries],
            "timestamp":   datetime.now().isoformat(),
        }
        self._cache      = result
        self._cache_time = time.time()
        return result

    def get_pcr(self) -> float:
        d = self.get_option_chain()
        return d["pcr"] if d else 1.0

    def get_max_pain(self) -> Optional[float]:
        """Max Pain = strike where total option loss is minimum."""
        d = self.get_option_chain()
        if not d:
            return None
        strikes = d["strikes"]
        if not strikes:
            return None

        min_loss  = float("inf")
        max_pain  = 0

        for row in strikes:
            k = row["strike"]
            loss = 0
            for s in strikes:
                sk = s["strike"]
                ce_oi = s["ce_oi"]
                pe_oi = s["pe_oi"]
                # CE loss at expiry k: max(sk - k, 0) * ce_oi
                loss += max(sk - k, 0) * ce_oi
                # PE loss at expiry k: max(k - sk, 0) * pe_oi
                loss += max(k - sk, 0) * pe_oi
            if loss < min_loss:
                min_loss = loss
                max_pain = k

        return max_pain


# ─── NSE WebSocket Feed ───────────────────────────────────────────────────────
class NSEWebSocketFeed:
    """
    Connects to NSE Streamer WebSocket for real-time MBP data.
    wss://streamer.nseindia.com/streams/fo/mbp?symbol=NIFTY&expiry=<date>

    NSE WebSocket Protocol:
    - Requires nsit + nseappid cookies from nseindia.com session
    - Sends JSON tick data per strike update
    """

    def __init__(self, symbol: str = "NIFTY", expiry: Optional[str] = None):
        self.symbol    = symbol
        self.expiry    = expiry or next_thursday()
        self.nse       = NSESession()
        self.ws        = None
        self._thread   = None
        self._running  = False
        self._ticks: Dict[float, Dict] = {}  # strike -> latest tick
        self._spot     = 0.0
        self._connected = False
        self._lock     = threading.Lock()

    @property
    def ws_url(self) -> str:
        return f"{NSE_STREAMER}?symbol={self.symbol}&expiry={self.expiry}"

    def _build_ws_headers(self) -> List[str]:
        """Build HTTP headers for WebSocket upgrade."""
        self.nse.warmup(force=True)
        return [
            f"Cookie: {self.nse.cookie_header}",
            f"Origin: {NSE_BASE}",
            f"Host: streamer.nseindia.com",
            "User-Agent: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        ]

    def _on_open(self, ws):
        self._connected = True
        print(f"  [NSE WS] ✅ Connected: {self.ws_url}")
        # Send subscription message — NSE WS requires this to start streaming
        sub_msg = json.dumps({
            "type": "SUBSCRIBE",
            "symbol": self.symbol,
            "expiry": self.expiry,
            "streams": ["mbp", "oi", "iv"]
        })
        try:
            ws.send(sub_msg)
            print(f"  [NSE WS] Subscribed: {sub_msg}")
        except Exception as e:
            print(f"  [NSE WS] Subscribe error: {e}")

    def _on_message(self, ws, message):
        try:
            data = json.loads(message)
            with self._lock:
                # NSE MBP tick format (may vary)
                strike = data.get("strikePrice") or data.get("strike")
                opt_type = data.get("optionType", "")
                if strike:
                    k = float(strike)
                    if k not in self._ticks:
                        self._ticks[k] = {}
                    key_prefix = opt_type.lower() + "_" if opt_type else ""
                    self._ticks[k].update({
                        f"{key_prefix}ltp":    data.get("lastPrice", 0),
                        f"{key_prefix}oi":     data.get("openInterest", 0),
                        f"{key_prefix}iv":     data.get("impliedVolatility", 0),
                        f"{key_prefix}volume": data.get("totalTradedVolume", 0),
                        "timestamp": datetime.now().isoformat(),
                    })
                # Spot price updates
                spot = data.get("underlyingValue") or data.get("spot")
                if spot:
                    self._spot = float(spot)
        except json.JSONDecodeError:
            pass  # Binary or non-JSON frame

    def _on_error(self, ws, error):
        print(f"  [NSE WS] ❌ Error: {error}")
        self._connected = False

    def _on_close(self, ws, code, msg):
        print(f"  [NSE WS] Closed: {code} {msg}")
        self._connected = False

    def start(self):
        """Start WebSocket feed in background thread."""
        self._running = True
        self._thread  = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        # Wait up to 5s for connection
        for _ in range(10):
            if self._connected:
                break
            time.sleep(0.5)
        return self._connected

    def _run(self):
        while self._running:
            try:
                self.ws = websocket.WebSocketApp(
                    self.ws_url,
                    header=self._build_ws_headers(),
                    on_open=self._on_open,
                    on_message=self._on_message,
                    on_error=self._on_error,
                    on_close=self._on_close,
                )
                self.ws.run_forever(ping_interval=30, ping_timeout=10)
            except Exception as e:
                print(f"  [NSE WS] Thread error: {e}")
            if self._running:
                print("  [NSE WS] Reconnecting in 5s...")
                time.sleep(5)

    def stop(self):
        self._running = False
        if self.ws:
            self.ws.close()

    def get_ticks(self) -> Dict:
        with self._lock:
            return dict(self._ticks)

    def get_spot(self) -> float:
        return self._spot


# ─── Unified Live Feed (WebSocket → REST fallback) ────────────────────────────
class NSELiveFeed:
    """
    Unified feed: tries WebSocket first, falls back to REST polling.
    Drop-in replacement for yfinance option chain.
    """

    def __init__(self, symbol: str = "NIFTY", use_ws: bool = True):
        self.symbol = symbol
        self.expiry = next_thursday()
        self.rest   = NSEOptionChainREST()
        self.ws_feed = NSEWebSocketFeed(symbol, self.expiry) if use_ws else None
        self._ws_active = False
        self._mode  = "REST"

    def connect(self) -> str:
        """Try WS connection, fall back to REST."""
        if self.ws_feed:
            print(f"  Connecting WebSocket: {self.ws_feed.ws_url}")
            connected = self.ws_feed.start()
            if connected:
                self._ws_active = True
                self._mode = "WebSocket"
                print(f"  ✅ NSE WebSocket active")
                return "WebSocket"
            else:
                print(f"  ⚠️  WS failed, using REST API")
        self._mode = "REST"
        return "REST"

    def get_option_chain(self) -> Optional[Dict]:
        """Get full option chain. WebSocket if active, else REST."""
        if self._ws_active and self.ws_feed:
            ticks = self.ws_feed.get_ticks()
            spot  = self.ws_feed.get_spot()
            if ticks and spot > 0:
                # Build option chain from WS ticks
                strikes = []
                for k in sorted(ticks.keys()):
                    t = ticks[k]
                    strikes.append({
                        "strike":    k,
                        "ce_oi":     t.get("ce_oi", 0),
                        "pe_oi":     t.get("pe_oi", 0),
                        "ce_volume": t.get("ce_volume", 0),
                        "pe_volume": t.get("pe_volume", 0),
                        "ce_iv":     t.get("ce_iv", 0) / 100 if t.get("ce_iv", 0) > 1 else t.get("ce_iv", 0),
                        "pe_iv":     t.get("pe_iv", 0) / 100 if t.get("pe_iv", 0) > 1 else t.get("pe_iv", 0),
                        "ce_ltp":    t.get("ce_ltp", 0),
                        "pe_ltp":    t.get("pe_ltp", 0),
                        "dte_days":  (next_thursday_dt() - datetime.now()).days + 1,
                    })
                total_ce = sum(s["ce_oi"] for s in strikes)
                total_pe = sum(s["pe_oi"] for s in strikes)
                return {
                    "spot":        spot,
                    "expiry":      self.expiry,
                    "pcr":         round(total_pe / total_ce, 3) if total_ce > 0 else 1.0,
                    "total_ce_oi": total_ce,
                    "total_pe_oi": total_pe,
                    "strikes":     strikes,
                    "mode":        "WebSocket",
                    "timestamp":   datetime.now().isoformat(),
                }

        # REST fallback
        d = self.rest.get_option_chain(self.symbol)
        if d:
            d["mode"] = "REST"
        return d

    def get_live_spot(self) -> float:
        if self._ws_active and self.ws_feed:
            s = self.ws_feed.get_spot()
            if s > 0:
                return s
        d = self.rest.get_option_chain()
        return d["spot"] if d else 0.0

    def get_pcr(self) -> float:
        d = self.get_option_chain()
        return d["pcr"] if d else 1.0

    def get_max_pain(self) -> Optional[float]:
        return self.rest.get_max_pain()

    @property
    def mode(self) -> str:
        return self._mode

    def stop(self):
        if self.ws_feed:
            self.ws_feed.stop()


# ─── Quick Test ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\n" + "="*60)
    print("  NSE LIVE FEED — Connection Test")
    print("="*60)
    print(f"  Expiry: {next_thursday()}")
    print(f"  WS URL: {NSE_STREAMER}?symbol=NIFTY&expiry={next_thursday()}")
    print()

    feed = NSELiveFeed(use_ws=True)
    mode = feed.connect()
    print(f"\n  Mode: {mode}")

    if mode == "WebSocket":
        print("  Waiting 3s for ticks...")
        time.sleep(3)

    print("\n  Fetching option chain...")
    oc = feed.get_option_chain()

    if oc:
        print(f"\n  ✅ Option Chain received!")
        print(f"     Mode    : {oc.get('mode','?')}")
        print(f"     Spot    : ₹{oc['spot']:,.2f}")
        print(f"     Expiry  : {oc['expiry']}")
        print(f"     PCR     : {oc['pcr']}")
        print(f"     CE OI   : {oc['total_ce_oi']:,}")
        print(f"     PE OI   : {oc['total_pe_oi']:,}")
        print(f"     Strikes : {len(oc['strikes'])}")
        if oc['strikes']:
            atm_idx = len(oc['strikes']) // 2
            s = oc['strikes'][atm_idx]
            print(f"\n     ATM ~Strike: {s['strike']}")
            print(f"       CE: OI={s['ce_oi']:,} | IV={s['ce_iv']:.1%} | LTP={s.get('ce_ltp',0)}")
            print(f"       PE: OI={s['pe_oi']:,} | IV={s['pe_iv']:.1%} | LTP={s.get('pe_ltp',0)}")

        mp = feed.get_max_pain()
        if mp:
            print(f"\n  📌 Max Pain Strike: ₹{mp:,.0f}")
    else:
        print("  ❌ Could not fetch option chain")

    feed.stop()
    print("\n" + "="*60)
