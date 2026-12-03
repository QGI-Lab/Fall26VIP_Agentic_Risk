#!/bin/bash
# Progress of backtests. Usage: bash mvp/progress.sh [watch]   (works locally and on Torch)
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
show() {
  clear 2>/dev/null; date
  for d in "$ROOT"/runs/backtest/*/; do
    [ -d "$d" ] || continue
    n=$(grep -c '^\[20' "$d/trading_memory.md" 2>/dev/null || echo 0)
    pend=$(grep -c 'pending' "$d/trading_memory.md" 2>/dev/null || echo 0)
    echo "$(basename "$d"): $n decisions logged ($pend pending settlement)"
  done
  echo "--- latest log lines"
  for f in "$ROOT"/runs/local_backtest.log "$ROOT"/runs/slurm-ta-backtest-*.out; do
    [ -f "$f" ] && { echo "[$(basename "$f")]"; grep -E '^\[[0-9]+/[0-9]+\]|^W[12]:|^ran |internet|vLLM' "$f" | tail -4; }
  done
}
if [ "$1" = watch ]; then while true; do show; sleep 30; done; else show; fi
