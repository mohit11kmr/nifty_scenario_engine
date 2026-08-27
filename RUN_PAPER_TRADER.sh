#!/bin/bash
cd /home/mohit/Desktop/nifty_scenario_engine
echo "Starting Paper Trader..."
venv/bin/python3 -u paper_trader.py 2>&1 | tee paper_trader_live.log
