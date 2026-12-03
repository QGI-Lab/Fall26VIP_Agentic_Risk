"""Backtest one window with TradingAgents' own run_backtest, then print the scored summary.

  python run_backtest.py --window W1 --tickers NVDA,AAPL --every 14   # 7 dates
  python run_backtest.py --window W2 --tickers NVDA,AAPL --every 14
  python run_backtest.py --summarize runs/backtest/<run_id>/trading_memory.md

Resumable: re-running with the same --run-id skips finished cells and settles the rest.
Compare windows with:  python run_backtest.py --compare runs/backtest/W1_x runs/backtest/W2_x
"""
import argparse
import sys

from _common import RUNS, WINDOWS, build_config


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", choices=WINDOWS)
    ap.add_argument("--tickers", default="NVDA,AAPL")
    ap.add_argument("--every", type=int, default=7, help="days between analysis dates (7 = every Wednesday)")
    ap.add_argument("--analysts", default="market,social,news,fundamentals", help="market,news,social,fundamentals")
    ap.add_argument("--run-id")
    ap.add_argument("--summarize")
    ap.add_argument("--compare", nargs="+", metavar="RUN_DIR")
    a = ap.parse_args()

    from tradingagents.backtest import iter_grid, run_backtest, summarize
    if a.summarize:
        print(summarize(a.summarize).render()); return
    if a.compare:
        for d in a.compare:
            print(f"=== {d}"); print(summarize(f"{d}/trading_memory.md").render()); print()
        return
    if not a.window:
        sys.exit("need --window (or --summarize/--compare)")

    start, end = WINDOWS[a.window]
    dates = iter_grid(start, end, a.every)
    tickers = a.tickers.split(",")
    run_id = a.run_id or f"{a.window}_{'-'.join(tickers)}_{a.analysts.replace(',', '')}"
    cfg = build_config(RUNS, RUNS / "unused.md")
    print(f"{a.window}: {len(dates)} dates x {len(tickers)} tickers = {len(dates)*len(tickers)} cells -> runs/backtest/{run_id}")
    res = run_backtest(tickers, dates, cfg, selected_analysts=a.analysts.split(","), run_id=run_id,
                       progress=lambda i, n, t, d: print(f"[{i}/{n}] {t} {d}", flush=True))
    print(f"ran {res.cells_run}, skipped {res.skipped}, failed {len(res.failures)}")
    for f in res.failures: print("  FAIL", f)
    print(summarize(res).render())


if __name__ == "__main__":
    main()
