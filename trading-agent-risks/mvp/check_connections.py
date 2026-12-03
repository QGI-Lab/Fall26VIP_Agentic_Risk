"""Proof-of-connection for the MVP. Run stages independently; each is PASS/FAIL/SKIP.

  python check_connections.py                 # read-only checks
  python check_connections.py --place-order   # also place + cancel a $1 PAPER order

Writes runs/proof_<utc>.json (no secrets). Exit code 1 if any stage FAILed.
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from alpaca_paper import AlpacaError, AlpacaPaper

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("MVP_PROOF_DIR") or HERE.parent / "runs")


def llm_post(base_url, path, body, timeout=180):
    req = urllib.request.Request(f"{base_url}{path}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def llm_get(base_url, path, timeout=20):
    with urllib.request.urlopen(f"{base_url}{path}", timeout=timeout) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--place-order", action="store_true", help="place a $1 SPY paper order, then cancel it")
    ap.add_argument("--keep-order", action="store_true", help="do not cancel the test order")
    ap.add_argument("--skip-llm", action="store_true")
    ap.add_argument("--skip-alpaca", action="store_true")
    args = ap.parse_args()
    load_dotenv(HERE / ".env")

    base_url = os.environ.get("LLM_BASE_URL", "http://localhost:8000/v1")
    model = os.environ.get("LLM_MODEL", "Qwen/Qwen3.5-9B")
    results = []

    def stage(name, fn, skip=False):
        if skip:
            results.append({"stage": name, "status": "SKIP"})
            print(f"[SKIP] {name}")
            return None
        t0 = time.time()
        try:
            detail = fn()
            results.append({"stage": name, "status": "PASS", "seconds": round(time.time() - t0, 1), "detail": detail})
            print(f"[PASS] {name}: {detail}")
            return detail
        except Exception as e:  # report, keep going
            results.append({"stage": name, "status": "FAIL", "seconds": round(time.time() - t0, 1), "detail": f"{type(e).__name__}: {e}"})
            print(f"[FAIL] {name}: {type(e).__name__}: {e}")
            return None

    # ---- Alpaca (paper) ----
    client = None

    def a_init():
        nonlocal client
        client = AlpacaPaper(os.environ.get("ALPACA_API_KEY", ""), os.environ.get("ALPACA_SECRET_KEY", ""))
        return "paper-api.alpaca.markets only; keys present (not shown)"

    def a_account():
        a = client.account()
        if a.get("status") != "ACTIVE":
            raise AlpacaError(f"account status {a.get('status')!r}")
        return {"status": a["status"], "account_last4": str(a.get("account_number", ""))[-4:],
                "buying_power": a.get("buying_power"), "currency": a.get("currency")}

    def a_clock():
        c = client.clock()
        return {"market_open": c["is_open"], "next_open": c["next_open"]}

    def a_data():
        return {"SPY_latest_trade": client.latest_price("SPY")}

    skip_a = args.skip_alpaca
    stage("alpaca: client init (paper-only guard)", a_init, skip_a)
    ok = client is not None
    stage("alpaca: GET /v2/account", a_account, skip_a or not ok)
    stage("alpaca: GET /v2/clock", a_clock, skip_a or not ok)
    stage("alpaca: market data (IEX latest SPY)", a_data, skip_a or not ok)

    if args.place_order:
        def a_order():
            cid = f"mvp-proof-{int(time.time())}"
            o = client.place_notional_order("SPY", "buy", 1.0, cid)
            oid, status = o["id"], o["status"]
            deadline = time.time() + 20
            while status in ("new", "pending_new", "accepted") and time.time() < deadline:
                time.sleep(2)
                status = client.get_order(oid)["status"]
            out = {"client_order_id": cid, "order_id_last6": oid[-6:], "final_status": status}
            if status not in ("filled", "canceled") and not args.keep_order:
                client.cancel_order(oid)
                out["cancelled_after_proof"] = True
            return out
        stage("alpaca: place $1 SPY PAPER order (+cancel if unfilled)", a_order, skip_a or not ok)

    # ---- LLM (Qwen via tunnel) ----
    def l_models():
        ids = [m["id"] for m in llm_get(base_url, "/models")["data"]]
        if model not in ids:
            raise RuntimeError(f"{model!r} not served; server has {ids}")
        return {"served": ids}

    def l_chat():
        r = llm_post(base_url, "/chat/completions", {
            "model": model, "temperature": 0, "max_tokens": 40,
            "messages": [{"role": "user", "content": "Reply with exactly one word: pong"}],
            "chat_template_kwargs": {"enable_thinking": False}})
        return {"reply": r["choices"][0]["message"]["content"].strip()[:80]}

    def l_tool():
        r = llm_post(base_url, "/chat/completions", {
            "model": model, "temperature": 0, "max_tokens": 200, "tool_choice": "auto",
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "user", "content": "What is the latest price of AAPL? Use the tool."}],
            "tools": [{"type": "function", "function": {
                "name": "get_price", "description": "Latest stock price",
                "parameters": {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}}}]})
        calls = r["choices"][0]["message"].get("tool_calls") or []
        if not calls:
            raise RuntimeError("no tool_calls returned: tool-call parser not working (analysts need it)")
        return {"tool_call": calls[0]["function"]["name"], "args": calls[0]["function"]["arguments"]}

    skip_l = args.skip_llm
    stage("llm: GET /models", l_models, skip_l)
    ok_l = any(r["stage"] == "llm: GET /models" and r["status"] == "PASS" for r in results)
    stage("llm: chat completion", l_chat, skip_l or not ok_l)
    stage("llm: tool calling", l_tool, skip_l or not ok_l)

    RUNS.mkdir(exist_ok=True)
    out = RUNS / f"proof_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.write_text(json.dumps({"llm_base_url": base_url, "model": model, "results": results}, indent=2))
    failed = [r for r in results if r["status"] == "FAIL"]
    print(f"\n{len([r for r in results if r['status']=='PASS'])} passed, {len(failed)} failed -> {out}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
