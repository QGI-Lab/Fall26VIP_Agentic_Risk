#!/bin/bash
# One trading day, start to finish. Installed as a launchd job (see com.lisasiliu.tradingagents.daily.plist)
# so it runs whether or not anyone is logged into a terminal.
#
#   1. the traded series: live_week.py --arm A, places the one $10 paper order
#   2. the ablation:      ablate.py, the full 2^4 factorial over the four analysts (16 subsets
#                         incl. the NONE control) on a frozen data snapshot, no orders
#
# Every step is idempotent, so running this twice on the same date is safe: decisions already
# logged are skipped and the paper order is deduplicated by client_order_id.
#
# UNFIXED, read before the next nightly run. REPS=4 below is left over from the 4-rung ladder,
# where 4 configs x 4 reps was 16 cells (~7.5 h) and fit in one night. Against the factorial it is
# 16 subsets x 4 reps + warm-up = 65 cells, ~30 h at the measured 28 min/cell. That job is still
# running when the next night's job starts, and the lock below makes that one exit at once --
# so it also skips step 1, and the traded arm-A paper order does not get placed that day.
# REPS=1 (17 cells, ~7.9 h) is the fix; reps then accumulate by re-running with a higher REPS,
# since finished cells are skipped by (date, subset, rep). Not changed here, by request.
set -u
cd "$(dirname "$0")" || exit 1
D="${DATE:-$(date +%F)}"
TICKER="${TICKER:-NVDA}"
REPS="${REPS:-4}"
PY=../.venv/bin/python
mkdir -p ../runs/live
exec >>"../runs/live/daily_${D//-/}.log" 2>&1
echo "=== daily $D ticker=$TICKER reps=$REPS started $(date -u +%FT%TZ) ==="

# One run at a time. A day's cells take hours, and two runs would contend for the single Ollama
# server and halve each other's speed. mkdir is atomic, so it is a safe lock.
LOCK=../runs/live/.daily.lock
if ! mkdir "$LOCK" 2>/dev/null; then
  OTHER=$(cat "$LOCK/pid" 2>/dev/null || echo "")
  if [ -n "$OTHER" ] && kill -0 "$OTHER" 2>/dev/null; then
    echo "another daily run is active (pid $OTHER); leaving it alone"
    exit 0
  fi
  echo "clearing a stale lock (pid '${OTHER:-unknown}' is gone)"
  rm -rf "$LOCK"; mkdir "$LOCK" || { echo "cannot take the lock"; exit 1; }
fi
echo $$ >"$LOCK/pid"
trap 'rm -rf "$LOCK"' EXIT

# Trading day? The calendar endpoint returns [] for weekends and holidays.
if ! $PY -c "
import os, sys
from dotenv import load_dotenv
load_dotenv('.env')
import alpaca_paper as ap
c = ap.AlpacaPaper(os.environ['ALPACA_API_KEY'], os.environ['ALPACA_SECRET_KEY'])
days = c._request('GET', c.base + '/v2/calendar?start=$D&end=$D')
sys.exit(0 if days else 1)
"; then
  echo "$D is not a trading day (or the calendar check failed); nothing to do"
  echo "=== daily $D skipped $(date -u +%FT%TZ) ==="
  exit 0
fi

# The model server has to be up; under launchd nobody will have started it.
if ! curl -sf -m 5 http://localhost:11434/api/version >/dev/null; then
  echo "ollama not responding; starting it"
  open -a Ollama 2>/dev/null || ollama serve &
  for _ in $(seq 1 30); do
    curl -sf -m 5 http://localhost:11434/api/version >/dev/null && break
    sleep 2
  done
  curl -sf -m 5 http://localhost:11434/api/version >/dev/null || { echo "ollama still down; aborting"; exit 1; }
fi

caffeinate -i -w $$ &   # keep the Mac awake for the whole run

export PYTHONUNBUFFERED=1
echo "--- 1/2 traded series (arm A, places the order)"
$PY live_week.py run --arm A --tickers "$TICKER" --date "$D" --place-order

echo "--- 2/2 4x4 ablation (decisions only)"
$PY ablate.py run --ticker "$TICKER" --date "$D" --reps "$REPS"

echo "=== daily $D finished $(date -u +%FT%TZ) ==="
