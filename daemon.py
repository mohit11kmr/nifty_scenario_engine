#!/usr/bin/env python3
"""
daemon.py — NiftyScenarioEngine Background Trading Daemon
PID-managed daemon — same pattern as nifty-research/quant_daemon.py

Usage:
    python3 daemon.py --start    # Start background daemon
    python3 daemon.py --status   # Check if running
    python3 daemon.py --stop     # Stop daemon
    python3 daemon.py --restart  # Restart daemon

Crontab entries (already added):
    15 9  * * 1-5  → Start at market open (9:15 AM)
    31 15 * * 1-5  → Stop at market close (3:31 PM)
    0  18 * * 1-5  → Blog auto-generate (6:00 PM)
"""

import os, sys, time, signal, subprocess, argparse
from datetime import datetime, date

PROJECT_DIR = "/home/mohit/Desktop/nifty_scenario_engine"
VENV_PY     = f"{PROJECT_DIR}/venv/bin/python3"
PID_FILE    = f"{PROJECT_DIR}/data/daemon.pid"
LOG_FILE    = f"{PROJECT_DIR}/paper_trader_live.log"
BLOG_SCRIPT = f"{PROJECT_DIR}/blog_writer.py"
SESSION_LOG = f"{PROJECT_DIR}/session_{date.today()}.json"

os.makedirs(f"{PROJECT_DIR}/data", exist_ok=True)


def is_running():
    """Check if daemon PID is alive."""
    if not os.path.exists(PID_FILE):
        return None
    try:
        with open(PID_FILE) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)  # signal 0 = check if exists
        return pid
    except (OSError, ValueError):
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        return None


def start_daemon():
    pid = is_running()
    if pid:
        print(f"✅ Daemon already running — PID: {pid}")
        return

    # Double-fork to fully detach from terminal
    try:
        child = os.fork()
        if child > 0:
            # Parent exits — child keeps running
            print(f"🚀 Daemon started! Check log: {LOG_FILE}")
            return
    except OSError as e:
        print(f"Fork failed: {e}")
        sys.exit(1)

    # ── In child process ──────────────────────────────────────────────────
    os.setsid()          # New session — detach from terminal

    try:
        grandchild = os.fork()
        if grandchild > 0:
            sys.exit(0)  # Child exits, grandchild keeps running
    except OSError:
        sys.exit(1)

    # ── In grandchild — the actual daemon ────────────────────────────────
    sys.stdout.flush()
    sys.stderr.flush()

    with open(LOG_FILE, "a") as lf:
        os.dup2(lf.fileno(), sys.stdout.fileno())
        os.dup2(lf.fileno(), sys.stderr.fileno())

    # Write PID file
    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))

    # Run paper trader loop
    os.chdir(PROJECT_DIR)
    sys.path.insert(0, PROJECT_DIR)

    print(f"\n{'='*60}")
    print(f"🔄 DAEMON STARTED — PID: {os.getpid()}")
    print(f"📅 Date: {date.today()}  Time: {datetime.now().strftime('%H:%M:%S')}")
    print(f"{'='*60}\n")
    sys.stdout.flush()

    try:
        import paper_trader
        paper_trader.main()
    except Exception as e:
        print(f"❌ Daemon error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)


def stop_daemon():
    pid = is_running()
    if not pid:
        print("ℹ️  No daemon running.")
        return
    try:
        os.kill(pid, signal.SIGTERM)
        time.sleep(2)
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        print(f"🛑 Daemon stopped — PID {pid}")
    except Exception as e:
        print(f"Error stopping daemon: {e}")


def status():
    pid = is_running()
    if pid:
        print(f"✅ Daemon RUNNING — PID: {pid}")
        print(f"📁 Log  : {LOG_FILE}")
        print(f"📊 Data : {SESSION_LOG}")
        # Show last 5 lines of log
        try:
            with open(LOG_FILE) as f:
                lines = f.readlines()
            print("\n--- Last 5 log lines ---")
            for l in lines[-5:]:
                print(l.rstrip())
        except Exception:
            pass
    else:
        print("❌ Daemon NOT running")


def generate_blog():
    """Manually trigger blog generation."""
    print("📝 Generating blog...")
    try:
        result = subprocess.run(
            [VENV_PY, BLOG_SCRIPT, SESSION_LOG],
            capture_output=True, text=True, timeout=120,
            cwd=PROJECT_DIR
        )
        print(result.stdout[-500:] if result.stdout else "No output")
        if result.returncode == 0:
            print("✅ Blog generated!")
        else:
            print(f"❌ Blog error: {result.stderr[-200:]}")
    except Exception as e:
        print(f"Blog exception: {e}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NiftyScenarioEngine Trading Daemon")
    parser.add_argument("action", choices=["--start","--stop","--status","--restart","--blog"],
                        nargs="?", default="--status")
    # Allow --start --stop etc as flags too
    parser.add_argument("--start",   action="store_true")
    parser.add_argument("--stop",    action="store_true")
    parser.add_argument("--status",  action="store_true")
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--blog",    action="store_true")
    args = parser.parse_args()

    if args.start or (args.action == "--start"):
        start_daemon()
    elif args.stop or (args.action == "--stop"):
        stop_daemon()
    elif args.restart or (args.action == "--restart"):
        stop_daemon()
        time.sleep(2)
        start_daemon()
    elif args.blog or (args.action == "--blog"):
        generate_blog()
    else:
        status()
