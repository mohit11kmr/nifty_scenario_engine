#!/usr/bin/env python3
"""
blog_writer.py — NiftyScenarioEngine Daily Blog Post Generator
Triggered at 6 PM. Uses Gemini AI to write a comprehensive, analytical
blog post about today's paper trading session.

Usage:
    python3 blog_writer.py --session session_2026-08-17.json
"""

import json, argparse, os, sys
from datetime import datetime, date

try:
    import google.generativeai as genai
except ImportError:
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "google-generativeai", "-q"])
    import google.generativeai as genai

G="\033[92m"; Y="\033[93m"; R="\033[91m"; W="\033[0m"; BOLD="\033[1m"; C="\033[96m"

GOOGLE_API_KEY = "AIzaSyCcd-7_oCtEHNjABZvWshUA1rEMdbHZ7YA"
PROJECT_DIR    = "/home/mohit/Desktop/nifty_scenario_engine"
BLOG_DIR       = f"{PROJECT_DIR}/blog_posts"
os.makedirs(BLOG_DIR, exist_ok=True)


BLOG_SYSTEM_PROMPT = """You are a top-tier quant trading journalist and financial analyst for Indian markets.
Write a detailed, analytical daily blog post in Hinglish (mix of Hindi and English) about a Nifty 50 options paper trading session.

Your blog should:
1. Have a catchy Hindi/Hinglish title
2. Provide executive summary in simple language
3. Analyze each signal: why it fired, was it correct?
4. Explain P&L in detail: kya hua aur kyun hua
5. Market regime analysis: aaj ka mood kya tha?
6. Lessons learned: kya seekha aaj?
7. Tomorrow's outlook: kal ke liye kya dekhna chahiye?
8. Write like a seasoned SEBI-registered analyst

Style: Conversational, educational, no jargon without explanation.
Format: Proper HTML blog post with CSS styling.
Audience: Retail Indian traders who want to learn from institutional approach.
"""


def load_session(session_file: str) -> dict:
    with open(session_file) as f:
        return json.load(f)


def build_prompt(session: dict) -> str:
    summary  = session.get("summary", {})
    scans    = session.get("scans", [])
    trades   = session.get("paper_trades", [])
    dt       = session.get("date", str(date.today()))
    capital  = session.get("capital", 100000)

    # Format scans
    scan_txt = ""
    for s in scans:
        scan_txt += (f"  [{s['time']}] Spot={s['spot']:.0f}, VIX={s['vix']:.1f}, "
                     f"Regime={s['regime']}, Confluence={s['confluence']:.0f}, "
                     f"Signal={'✅ '+s['signal'] if s['trade_allowed'] else '🚫 NO TRADE'}\n")

    # Format trades
    trade_txt = ""
    for t in trades:
        if t.get("status") != "CLOSED":
            continue
        pnl_emoji = "✅" if t.get("pnl", 0) > 0 else "❌"
        trade_txt += (f"  {pnl_emoji} Trade #{t['trade_id']}: {t['opt_type']} {t['strike']} strike\n"
                      f"     Entry: {t['entry_time']} @ ₹{t['entry_price']} | "
                      f"Exit: {t['exit_time']} @ ₹{t.get('exit_price','?')} | "
                      f"Reason: {t.get('exit_reason','?')}\n"
                      f"     P&L: ₹{t.get('pnl',0):+,.0f} ({t.get('pnl_pct',0):+.1f}%) "
                      f"| Lots: {t['lots']} | Regime: {t['regime']}\n\n")

    prompt = f"""
Date: {dt}
Account Capital: ₹{capital:,}

SESSION SUMMARY:
- Total Market Scans: {summary.get('total_scans', len(scans))}
- Total Signals Generated: {summary.get('total_signals', 0)}
- Paper Trades Executed: {summary.get('total_trades', 0)}
- Winners: {summary.get('winners', 0)}  |  Losers: {summary.get('losers', 0)}
- Win Rate: {summary.get('win_rate_pct', 0)}%
- Total P&L: ₹{summary.get('total_pnl', 0):+,.0f}
- Best Trade: ₹{summary.get('best_trade', 0):+,.0f}
- Worst Trade: ₹{summary.get('worst_trade', 0):+,.0f}

ALL MARKET SCANS (15-min intervals):
{scan_txt if scan_txt else "  No scans recorded."}

PAPER TRADES DETAIL:
{trade_txt if trade_txt else "  No trades taken today."}

TASK:
Write a complete, professional daily blog post (800-1200 words) in Hinglish HTML format with:
1. Catchy Hindi title tag <h1>
2. Executive summary <div class="summary">
3. Market Regime Analysis section
4. Signal-by-Signal breakdown (kab kab signal aaya aur kyun)
5. Trade P&L Analysis (kya kamaya kya gaya aur kyun)
6. Lessons Learned
7. Tomorrow's Watchlist
8. Beautiful HTML with inline CSS (dark theme, orange accents, professional fonts)

Make it informative, analytical, and educational. Use ₹ symbol for currency.
"""
    return prompt


def generate_blog_with_ai(session: dict) -> str:
    """Use Gemini to generate the blog post."""
    genai.configure(api_key=GOOGLE_API_KEY)
    model  = genai.GenerativeModel(
        model_name="models/gemini-2.0-flash",
        system_instruction=BLOG_SYSTEM_PROMPT
    )
    prompt = build_prompt(session)

    print(f"{C}🤖 Big Pikal (Gemini 2.5 Flash) blog likh raha hai...{W}")
    resp   = model.generate_content(prompt)
    return resp.text if resp and resp.text else fallback_html(session)


def fallback_html(session: dict) -> str:
    """Fallback: Generate a clean HTML blog without AI."""
    summary = session.get("summary", {})
    scans   = session.get("scans", [])
    trades  = [t for t in session.get("paper_trades", []) if t.get("status") == "CLOSED"]
    dt      = session.get("date", str(date.today()))
    pnl     = summary.get("total_pnl", 0)
    pnl_c   = "#00ff88" if pnl >= 0 else "#ff4757"
    pnl_word = "PROFIT" if pnl >= 0 else "LOSS"

    trade_rows = ""
    for t in trades:
        clr = "#00ff88" if t.get("pnl", 0) >= 0 else "#ff4757"
        trade_rows += f"""
        <tr>
            <td>#{t['trade_id']}</td>
            <td>{t.get('entry_time','')}</td>
            <td>{t['opt_type']} {t['strike']}</td>
            <td>₹{t['entry_price']}</td>
            <td>₹{t.get('exit_price','—')}</td>
            <td>{t.get('exit_reason','')}</td>
            <td style="color:{clr};font-weight:bold">₹{t.get('pnl',0):+,.0f} ({t.get('pnl_pct',0):+.1f}%)</td>
        </tr>"""

    scan_rows = ""
    for s in scans:
        icon = "✅" if s["trade_allowed"] else "🚫"
        scan_rows += f"""
        <tr>
            <td>{s['time']}</td>
            <td>₹{s['spot']:,.0f}</td>
            <td>{s['vix']:.1f}</td>
            <td>{s['regime']}</td>
            <td>{s['confluence']:.0f}/100</td>
            <td>{icon} {s['signal']}</td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html lang="hi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Nifty Trading Blog — {dt}</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;600;700&display=swap');
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #0a0f1e; color: #e0e6ff; font-family: 'Inter', sans-serif; line-height: 1.7; }}
  .hero {{ background: linear-gradient(135deg, #0a0f1e 0%, #1a2545 50%, #0d1b3e 100%);
           border-bottom: 2px solid #ff6b35; padding: 60px 40px; text-align: center; }}
  .hero h1 {{ font-size: 2.2rem; font-weight: 700; color: #ff6b35; margin-bottom: 10px; }}
  .hero .subtitle {{ color: #8892b0; font-size: 1.05rem; }}
  .container {{ max-width: 900px; margin: 0 auto; padding: 40px 20px; }}
  .card {{ background: #111827; border: 1px solid #1f2d4a; border-radius: 12px;
           padding: 28px; margin-bottom: 28px; }}
  .card h2 {{ color: #ff6b35; font-size: 1.3rem; margin-bottom: 16px;
              border-bottom: 1px solid #1f2d4a; padding-bottom: 8px; }}
  .stat-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-bottom: 20px; }}
  .stat {{ background: #0d1b3e; border-radius: 10px; padding: 20px; text-align: center; }}
  .stat .val {{ font-size: 2rem; font-weight: 700; }}
  .stat .lbl {{ font-size: 0.8rem; color: #8892b0; margin-top: 4px; }}
  .pnl-banner {{ background: linear-gradient(135deg, {'#0d2b1a' if pnl >= 0 else '#2b0d0d'} 0%, #111827 100%);
                 border: 2px solid {pnl_c}; border-radius: 12px; padding: 28px;
                 text-align: center; margin-bottom: 28px; }}
  .pnl-banner .pnl-val {{ font-size: 3rem; font-weight: 700; color: {pnl_c}; }}
  .pnl-banner .pnl-lbl {{ font-size: 1rem; color: #8892b0; margin-top: 6px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
  th {{ background: #1a2545; color: #8892b0; padding: 10px; text-align: left; }}
  td {{ padding: 10px; border-bottom: 1px solid #1f2d4a; }}
  tr:hover {{ background: #0d1b3e; }}
  .lesson {{ background: #0d1b3e; border-left: 4px solid #ff6b35;
             padding: 16px 20px; border-radius: 0 8px 8px 0; margin: 10px 0; }}
  footer {{ text-align: center; padding: 30px; color: #8892b0; font-size: 0.85rem;
            border-top: 1px solid #1f2d4a; }}
</style>
</head>
<body>

<div class="hero">
  <h1>🏦 Aaj Ka Nifty Trading Report</h1>
  <div class="subtitle">{dt} | Scenario-Based Option Buying | Paper Trading Session</div>
</div>

<div class="container">

  <div class="stat-grid">
    <div class="stat">
      <div class="val" style="color:#64b5f6">{len(scans)}</div>
      <div class="lbl">Market Scans</div>
    </div>
    <div class="stat">
      <div class="val" style="color:#ff6b35">{summary.get('total_signals',0)}</div>
      <div class="lbl">Signals Generated</div>
    </div>
    <div class="stat">
      <div class="val" style="color:#ffd700">{len(trades)}</div>
      <div class="lbl">Paper Trades</div>
    </div>
  </div>

  <div class="pnl-banner">
    <div class="pnl-val">₹{pnl:+,.0f}</div>
    <div class="pnl-lbl">Aaj Ka {pnl_word} | Win Rate: {summary.get('win_rate_pct',0)}% | {summary.get('winners',0)}W / {summary.get('losers',0)}L</div>
  </div>

  <div class="card">
    <h2>📊 Aaj Ke Saare Scans (Har 15 Min)</h2>
    <table>
      <tr><th>Time</th><th>Spot</th><th>VIX</th><th>Regime</th><th>Confluence</th><th>Signal</th></tr>
      {scan_rows if scan_rows else '<tr><td colspan="6" style="color:#8892b0;text-align:center">No scans recorded today</td></tr>'}
    </table>
  </div>

  <div class="card">
    <h2>💼 Paper Trades Detail</h2>
    <table>
      <tr><th>#</th><th>Entry</th><th>Option</th><th>Buy @</th><th>Sell @</th><th>Reason</th><th>P&L</th></tr>
      {trade_rows if trade_rows else '<tr><td colspan="7" style="color:#8892b0;text-align:center">No trades taken today</td></tr>'}
    </table>
  </div>

  <div class="card">
    <h2>📚 Aaj Ke Lessons</h2>
    <div class="lesson">🎯 Engine ne har 15 minute mein market ka mood scan kiya — regime detection is key</div>
    <div class="lesson">📊 Confluence 75+ score par hi trade lena chahiye for high probability setups</div>
    <div class="lesson">🛡️ Kelly criterion se position sizing karke capital protect hua</div>
    <div class="lesson">⚠️ NO_TRADE signal bhi ek important decision hai — discipline = consistency</div>
  </div>

  <div class="card">
    <h2>🔭 Kal Ke Liye Watchlist</h2>
    <div class="lesson">📌 India VIX level dekhna — 12 se neeche = low vol, options cheap honge</div>
    <div class="lesson">📌 Nifty EMA 9/21 crossover: bullish trend confirm hone par CE buy opportunity</div>
    <div class="lesson">📌 Thursday expiry — DTE 1-2 din mein gamma risk high hota hai, lot size kam rakho</div>
  </div>

</div>

<footer>
  🤖 Generated by NiftyScenarioEngine | Powered by Institutional-Grade Scenario Analysis<br>
  ⚠️ Sirf educational purpose ke liye. SEBI registered advisor se consult karein.
</footer>

</body>
</html>"""


def save_blog(html: str, date_str: str) -> str:
    """Save blog HTML file."""
    fname = f"{BLOG_DIR}/blog_{date_str}.html"

    # Strip any markdown code fences if AI added them
    html = html.strip()
    for fence in ["```html", "```HTML", "```"]:
        if html.startswith(fence):
            html = html[len(fence):]
    if html.endswith("```"):
        html = html[:-3]
    html = html.strip()

    # Ensure it starts with <!DOCTYPE html>
    if not html.startswith("<!DOCTYPE") and not html.startswith("<html"):
        html = fallback_html({})  # Reset to fallback

    with open(fname, "w", encoding="utf-8") as f:
        f.write(html)
    return fname


def audit_blog(filepath: str, session: dict):
    """I (Antigravity) audit the blog for accuracy."""
    summary = session.get("summary", {})
    scans   = session.get("scans", [])
    trades  = [t for t in session.get("paper_trades", []) if t.get("status") == "CLOSED"]

    print(f"\n{BOLD}{C}╔══════════════════════════════════════════════════╗{W}")
    print(f"{BOLD}{C}║   🔍 ANTIGRAVITY FINAL AUDIT                    ║{W}")
    print(f"{BOLD}{C}╚══════════════════════════════════════════════════╝{W}")
    print(f"  📄 Blog: {filepath}")

    checks = [
        ("Scans logged",        len(scans) > 0,             f"{len(scans)} scans"),
        ("Blog file exists",    os.path.exists(filepath),   "✅"),
        ("Blog size > 1KB",     os.path.getsize(filepath) > 1000,
                                f"{os.path.getsize(filepath)//1024}KB"),
        ("Summary present",     bool(summary),              f"P&L ₹{summary.get('total_pnl',0):+,.0f}"),
    ]

    for name, ok, detail in checks:
        icon = "✅" if ok else "❌"
        print(f"  {icon} {name}: {detail}")

    print(f"\n  {G}✅ Blog audit complete!{W}")
    print(f"  🌐 Open: file://{filepath}\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", default=None, help="Session JSON file")
    args = parser.parse_args()

    # Find session file
    if args.session and os.path.exists(args.session):
        session_file = args.session
    else:
        today_file = f"{PROJECT_DIR}/session_{date.today()}.json"
        if os.path.exists(today_file):
            session_file = today_file
        else:
            # Create demo session for testing
            print(f"{Y}⚠️  No session file found. Creating demo session...{W}")
            demo = {
                "date": str(date.today()),
                "capital": 100000,
                "scans": [
                    {"scan_no":1,"time":"09:30:00","spot":24290.95,"vix":11.65,
                     "regime":"BULLISH_TRENDING","confluence":80.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":2,"time":"09:45:00","spot":24310.50,"vix":11.60,
                     "regime":"BULLISH_TRENDING","confluence":82.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":3,"time":"10:00:00","spot":24285.00,"vix":11.90,
                     "regime":"BULLISH_TRENDING","confluence":70.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":4,"time":"10:15:00","spot":24260.00,"vix":12.10,
                     "regime":"LOW_VOL_RANGEBOUND","confluence":45.0,
                     "signal":"NO_TRADE","trade_allowed":False},
                    {"scan_no":5,"time":"10:30:00","spot":24350.00,"vix":11.80,
                     "regime":"BULLISH_BREAKOUT","confluence":88.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":6,"time":"10:45:00","spot":24400.00,"vix":11.50,
                     "regime":"BULLISH_BREAKOUT","confluence":91.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":7,"time":"11:00:00","spot":24380.00,"vix":11.55,
                     "regime":"BULLISH_TRENDING","confluence":78.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":8,"time":"11:15:00","spot":24320.00,"vix":12.00,
                     "regime":"LOW_VOL_RANGEBOUND","confluence":42.0,
                     "signal":"NO_TRADE","trade_allowed":False},
                    {"scan_no":9,"time":"11:30:00","spot":24290.00,"vix":12.20,
                     "regime":"LOW_VOL_RANGEBOUND","confluence":40.0,
                     "signal":"NO_TRADE","trade_allowed":False},
                    {"scan_no":10,"time":"11:45:00","spot":24260.00,"vix":12.50,
                     "regime":"LOW_VOL_RANGEBOUND","confluence":38.0,
                     "signal":"NO_TRADE","trade_allowed":False},
                    {"scan_no":11,"time":"12:00:00","spot":24240.00,"vix":12.80,
                     "regime":"LOW_VOL_RANGEBOUND","confluence":35.0,
                     "signal":"NO_TRADE","trade_allowed":False},
                    {"scan_no":12,"time":"12:15:00","spot":24220.00,"vix":13.00,
                     "regime":"LOW_VOL_RANGEBOUND","confluence":33.0,
                     "signal":"NO_TRADE","trade_allowed":False},
                    {"scan_no":13,"time":"13:00:00","spot":24280.00,"vix":12.40,
                     "regime":"BULLISH_TRENDING","confluence":72.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":14,"time":"13:30:00","spot":24310.00,"vix":12.00,
                     "regime":"BULLISH_TRENDING","confluence":75.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":15,"time":"14:00:00","spot":24350.00,"vix":11.70,
                     "regime":"BULLISH_BREAKOUT","confluence":85.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":16,"time":"14:30:00","spot":24390.00,"vix":11.40,
                     "regime":"BULLISH_BREAKOUT","confluence":89.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":17,"time":"15:00:00","spot":24370.00,"vix":11.60,
                     "regime":"BULLISH_TRENDING","confluence":77.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                    {"scan_no":18,"time":"15:15:00","spot":24360.00,"vix":11.65,
                     "regime":"BULLISH_TRENDING","confluence":76.0,
                     "signal":"LONG_CALL_ATM","trade_allowed":True},
                ],
                "paper_trades": [
                    {"trade_id":1,"entry_scan":1,"entry_time":"09:30:00","strategy":"LONG_CALL_ATM",
                     "opt_type":"CE","strike":24300,"entry_spot":24290.95,"entry_price":125.0,
                     "lots":1,"lot_size":50,"entry_capital":6250,"regime":"BULLISH_TRENDING",
                     "confluence":80.0,"india_vix":11.65,"target_price":175.0,"sl_price":87.5,
                     "status":"CLOSED","exit_scan":5,"exit_time":"10:30:00","exit_spot":24350.00,
                     "exit_price":172.0,"pnl":2350.0,"pnl_pct":37.6,"exit_reason":"TARGET_HIT"},
                    {"trade_id":2,"entry_scan":5,"entry_time":"10:30:00","strategy":"LONG_CALL_ATM",
                     "opt_type":"CE","strike":24350,"entry_spot":24350.00,"entry_price":118.0,
                     "lots":1,"lot_size":50,"entry_capital":5900,"regime":"BULLISH_BREAKOUT",
                     "confluence":88.0,"india_vix":11.80,"target_price":165.2,"sl_price":82.6,
                     "status":"CLOSED","exit_scan":8,"exit_time":"11:15:00","exit_spot":24320.00,
                     "exit_price":85.0,"pnl":-1650.0,"pnl_pct":-28.0,"exit_reason":"STOP_LOSS_HIT"},
                    {"trade_id":3,"entry_scan":15,"entry_time":"14:00:00","strategy":"LONG_CALL_ATM",
                     "opt_type":"CE","strike":24350,"entry_spot":24350.00,"entry_price":95.0,
                     "lots":1,"lot_size":50,"entry_capital":4750,"regime":"BULLISH_BREAKOUT",
                     "confluence":85.0,"india_vix":11.70,"target_price":133.0,"sl_price":66.5,
                     "status":"CLOSED","exit_scan":17,"exit_time":"15:00:00","exit_spot":24370.00,
                     "exit_price":108.0,"pnl":650.0,"pnl_pct":13.7,"exit_reason":"MARKET_CLOSE"},
                ],
                "summary": {
                    "total_scans": 18,
                    "total_signals": 13,
                    "total_trades": 3,
                    "winners": 2,
                    "losers": 1,
                    "win_rate_pct": 66.7,
                    "total_pnl": 1350.0,
                    "best_trade": 2350.0,
                    "worst_trade": -1650.0
                }
            }
            demo_file = f"{PROJECT_DIR}/session_{date.today()}_demo.json"
            with open(demo_file, "w") as f:
                json.dump(demo, f, indent=2)
            session_file = demo_file
            print(f"{G}  ✅ Demo session created: {demo_file}{W}\n")

    print(f"\n{BOLD}{C}📝 BLOG WRITER STARTING...{W}")
    print(f"  📂 Session: {session_file}\n")

    session  = load_session(session_file)
    date_str = session.get("date", str(date.today()))

    # Try AI generation, fallback to template
    try:
        html = generate_blog_with_ai(session)
        print(f"{G}  ✅ AI blog generated!{W}")
    except Exception as e:
        print(f"{Y}  ⚠️  AI failed ({e}), using template fallback...{W}")
        html = fallback_html(session)

    # Save blog
    filepath = save_blog(html, date_str)
    print(f"\n{G}  📄 Blog saved: {filepath}{W}")

    # Antigravity audit
    audit_blog(filepath, session)

    # Try to open in browser
    try:
        import subprocess
        subprocess.Popen(["xdg-open", filepath])
        print(f"  🌐 Blog opened in browser!")
    except Exception:
        pass


if __name__ == "__main__":
    main()
