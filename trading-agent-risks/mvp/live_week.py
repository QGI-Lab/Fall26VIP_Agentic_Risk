"""5-day live paper test. Run once each trading morning before the open:

  python live_week.py run --tickers NVDA,AAPL,TSLA            # decide + plan (dry run)
  python live_week.py run --tickers NVDA,AAPL,TSLA --place-order
  python live_week.py report                                   # after the week: 5d return vs SPY

Each decision is appended to runs/live/decisions.jsonl. Orders are idempotent per
ticker+date (client_order_id), so re-running a day cannot double-buy.
"""
import argparse
import json
import os
from datetime import date, datetime, timezone

from _common import RUNS, build_config, HERE

# Two arms, separate logs and memory so arm B cannot learn from arm A:
#   A = market,fundamentals (same inputs as the backtest); places the paper orders
#   B = market,social,news,fundamentals; decisions only (no orders, so positions are not doubled)
_A = "market,fundamentals"
_B = "market,social,news,fundamentals"
# A/B are the weekly cadence (A places the orders, and is configuration-identical to the backtest).
# A1-A3 / B1-B3 are the daily repeat arms: same two configurations, run more than once on the same
# (ticker, date) to measure whether an identical configuration reproduces its own decision.
# Only A may place orders; the rest are decisions only, so repeats cannot multiply a position.
ARMS = {"A": _A, "B": _B, "A1": _A, "A2": _A, "A3": _A, "B1": _B, "B2": _B, "B3": _B}
ORDER_ARMS = {"A"}
# A repeat arm gets a per-date memory file, so every rep of a configuration starts a given date from
# the same empty memory. The weekly A/B arms keep one running memory.md across dates by design; that
# makes them a DIFFERENT condition from the reps, not a fourth rep (see PLAN.md).
REPEAT_ARMS = set(ARMS) - {"A", "B"}
LOG = RUNS / "live" / "arm_A" / "decisions.jsonl"


def run(a):
    from alpaca_paper import AlpacaPaper, plan_order
    from tradingagents.graph.trading_graph import TradingAgentsGraph
    day = a.date or date.today().isoformat()
    global LOG
    LOG = RUNS / "live" / f"arm_{a.arm}" / "decisions.jsonl"
    if a.arm not in ORDER_ARMS:
        a.place_order = False
    if a.arm.startswith("B"):
        os.environ.setdefault("NEWS_VENDORS", "yfinance")
    a.analysts = a.analysts or ARMS[a.arm]
    mem = f"memory_{day}.md" if a.arm in REPEAT_ARMS else "memory.md"
    cfg = build_config(RUNS / "live" / f"arm_{a.arm}" / "logs", RUNS / "live" / f"arm_{a.arm}" / mem)
    client = AlpacaPaper(os.environ.get("ALPACA_API_KEY", ""), os.environ.get("ALPACA_SECRET_KEY", ""))
    LOG.parent.mkdir(parents=True, exist_ok=True)
    done = {(r["ticker"], r["date"]) for r in map(json.loads, LOG.open())} if LOG.exists() else set()
    ta = TradingAgentsGraph(selected_analysts=a.analysts.split(","), config=cfg)
    for t in a.tickers.split(","):
        if (t, day) in done:
            print(f"{t} {day}: already decided, skipping"); continue
        rec = {"ticker": t, "date": day, "arm": a.arm, "model": os.environ.get("LLM_MODEL"), "analysts": a.analysts,
               "ts": datetime.now(timezone.utc).isoformat()}
        try:
            _, rating = ta.propagate(t, day)
            side, notional, why = plan_order(rating, t, a.notional, client.position_value(t))
            rec.update(rating=rating, plan=why)
            if side and a.place_order:
                o = client.place_notional_order(t, side, notional, f"live-{t}-{day}")
                rec["order"] = {"side": side, "notional": notional, "status": o["status"], "id_last6": o["id"][-6:]}
            print(f"{t}: {rating} -> {why}" + (f" | placed {rec['order']['status']}" if "order" in rec else ""))
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"; print(f"{t}: ERROR {rec['error']}")
        with LOG.open("a") as f: f.write(json.dumps(rec) + "\n")


def report(a):
    import yfinance as yf
    global LOG
    LOG = RUNS / "live" / f"arm_{a.arm}" / "decisions.jsonl"
    sign = {"Buy": 1, "Overweight": 1, "Underweight": -1, "Sell": -1}
    rows = []
    for r in map(json.loads, LOG.open()):
        if "rating" not in r: continue
        px = yf.download([r["ticker"], "SPY"], start=r["date"], progress=False, auto_adjust=True)["Close"].dropna()
        if len(px) < a.horizon + 1: print(f"{r['ticker']} {r['date']}: not enough days yet"); continue
        ret = px.iloc[a.horizon] / px.iloc[0] - 1
        alpha = ret[r["ticker"]] - ret["SPY"]
        d = sign.get(r["rating"], 0)
        rows.append((r["ticker"], r["date"], r["rating"], alpha, (alpha * d > 0) if d else None))
        print(f"{r['ticker']} {r['date']} {r['rating']:<11} {a.horizon}d alpha {alpha:+.2%}  hit={rows[-1][4]}")
    dirs = [x for x in rows if x[4] is not None]
    if dirs: print(f"\ndirectional calls: {len(dirs)}, hit rate {sum(x[4] for x in dirs)/len(dirs):.0%}")


ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
r = sub.add_parser("run"); r.add_argument("--tickers", default="NVDA,AAPL,TSLA")
r.add_argument("--date"); r.add_argument("--arm", choices=ARMS, default="A"); r.add_argument("--analysts", default=None)
r.add_argument("--notional", type=float, default=10.0); r.add_argument("--place-order", action="store_true")
p = sub.add_parser("report"); p.add_argument("--horizon", type=int, default=4); p.add_argument("--arm", choices=ARMS, default="A")
a = ap.parse_args()
run(a) if a.cmd == "run" else report(a)
