"""One TradingAgents decision with Qwen (via tunnel) -> optional Alpaca PAPER order.

  python run_mvp.py --ticker AAPL                    # decision only (dry run)
  python run_mvp.py --ticker AAPL --place-order      # also send the paper order
"""
import argparse
import json
import os
import signal
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from alpaca_paper import AlpacaPaper, plan_order

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / "runs"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticker", default="AAPL")
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--analysts", default="market", help="comma list: market,news,social,fundamentals")
    ap.add_argument("--notional", type=float, default=10.0)
    ap.add_argument("--place-order", action="store_true")
    ap.add_argument("--timeout-min", type=int, default=90, help="hard wall-clock limit for the whole run")
    args = ap.parse_args()
    load_dotenv(HERE / ".env")

    model = os.environ.get("LLM_MODEL", "Qwen/Qwen3.5-9B")
    os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "EMPTY")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = RUNS / "mvp" / stamp
    run_dir.mkdir(parents=True, exist_ok=True)

    from tradingagents.default_config import build_default_config
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    cfg = build_default_config()
    cfg.update({
        "llm_provider": "openai_compatible",
        "backend_url": os.environ.get("LLM_BASE_URL", "http://localhost:8000/v1"),
        "deep_think_llm": model, "quick_think_llm": model,
        "results_dir": str(run_dir / "logs"),
        "memory_log_path": str(run_dir / "memory.md"),
        "max_debate_rounds": 1, "max_risk_discuss_rounds": 1, "max_tool_rounds": 6,
        "temperature": 0.0,
    })

    def on_timeout(*_):
        raise TimeoutError(f"exceeded --timeout-min={args.timeout_min}")
    signal.signal(signal.SIGALRM, on_timeout)
    signal.alarm(args.timeout_min * 60)

    record = {"ticker": args.ticker, "date": args.date, "model": model,
              "analysts": args.analysts.split(","), "stage": "start"}
    try:
        ta = TradingAgentsGraph(selected_analysts=args.analysts.split(","), config=cfg)
        state, rating = ta.propagate(args.ticker, args.date)
        record.update(stage="decided", rating=rating,
                      decision_excerpt=str(state.get("final_trade_decision", ""))[:1500])
        print(f"RATING: {rating}")

        client = AlpacaPaper(os.environ.get("ALPACA_API_KEY", ""), os.environ.get("ALPACA_SECRET_KEY", ""))
        side, notional, why = plan_order(rating, args.ticker, args.notional, client.position_value(args.ticker))
        record["order_plan"] = why
        print(f"ORDER PLAN: {why}")
        if side and args.place_order:
            cid = f"mvp-{args.ticker}-{args.date}-{stamp}"
            o = client.place_notional_order(args.ticker, side, notional, cid)
            record["order"] = {"client_order_id": cid, "status": o["status"], "side": side, "notional": notional,
                               "order_id_last6": o["id"][-6:]}
            print(f"ORDER PLACED (paper): {record['order']}")
        elif side:
            print("dry run: pass --place-order to send it")
        record["stage"] = "done"
    except Exception as e:
        record.update(error=f"{type(e).__name__}: {e}")
        print(f"FAILED at stage {record['stage']!r}: {record['error']}")
    finally:
        signal.alarm(0)
        (run_dir / "result.json").write_text(json.dumps(record, indent=2))
        print(f"-> {run_dir / 'result.json'}")
    sys.exit(0 if record["stage"] == "done" else 1)


if __name__ == "__main__":
    main()
