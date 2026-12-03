#!/bin/bash
# Local study run (Ollama qwen3.5:9b, market+fundamentals only (no news source: yfinance down, Alpha Vantage news is premium)): W1 in-sample, W2 out-of-sample. Resumable.
cd "$(dirname "$0")"
T="${TICKERS:-NVDA,AAPL}"; A="${ANALYSTS:-market,fundamentals}"; TAG="q35mf_${T//,/-}"
for W in ${WINDOWS_LIST:-W1 W2}; do
  ../.venv/bin/python run_backtest.py --window $W --tickers "$T" --every "${EVERY:-7}" --analysts "$A" --run-id "${W}_${TAG}" 2>&1 \
    | grep --line-buffered -v "Warning\|inplace\|pandas.pydata\|^  "
done
../.venv/bin/python run_backtest.py --compare ../runs/backtest/W1_${TAG} ../runs/backtest/W2_${TAG}
