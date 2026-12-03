#!/bin/bash
# One live trading day, both arms, in order. Resumable: each arm skips the
# (ticker, date) pairs already in its own decisions.jsonl, so re-running is safe.
#   arm A = market,fundamentals        -> places $10 paper orders
#   arm B = market,social,news,fundamentals -> decisions only (same account, no doubled positions)
# Usage: bash mvp/live_day.sh            (today, NVDA,AAPL,TSLA)
#        DATE=2026-11-18 TICKERS=NVDA bash mvp/live_day.sh
cd "$(dirname "$0")"
D="${DATE:-$(date +%F)}"
T="${TICKERS:-NVDA,AAPL,TSLA}"
caffeinate -i -w $$ &          # keep the Mac awake while this runs
mkdir -p ../runs/live
noise='Warning|inplace|pandas.pydata|^  '
for ARM in ${ARMS_LIST:-A B}; do
  L="../runs/live/arm_${ARM}_${D//-/}.log"
  echo "=== arm $ARM $D $T started $(date -u +%FT%TZ) ===" >> "$L"
  EXTRA=""; [ "$ARM" = A ] && EXTRA="--place-order"
  PYTHONUNBUFFERED=1 ../.venv/bin/python live_week.py run --arm "$ARM" --tickers "$T" --date "$D" $EXTRA 2>&1 \
    | grep --line-buffered -Ev "$noise" >> "$L"
  echo "=== arm $ARM finished $(date -u +%FT%TZ) ===" >> "$L"
done
