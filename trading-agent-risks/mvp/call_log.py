"""Record every LLM call -- exact prompt in, exact response out -- as one JSON object per call.

Why this exists. The framework logs only each agent's *finished* report
(`full_states_log_<date>.json`: market_report, bull_history, risk_debate_state, and so on). That is
the agents' output, not their calls. Nothing anywhere records the messages actually sent to the
model, the tool calls it asked for, or the token counts -- so when a cell died on 2026-11-25 with
"input length (514911 tokens) exceeds the model's maximum context length (262144 tokens)" there was
no way to see which call it was, which agent made it, or what filled the prompt.

`TradingAgentsGraph(callbacks=[...])` passes handlers straight into both LLM clients, so a LangChain
callback handler is the supported hook; nothing in this repo was using it.

The file shape is one line per completed call, with the cell's identity on every line, so any set of
days/tickers/settings concatenates into a single flat table with no joins:

  {"ts":..., "ticker":"NVDA", "date":"2026-12-03", "setting":"MSF", "rep":1, "arm":"MSFr1",
   "seq":7, "node":"Research Manager", "model":"qwen3.5:9b", "seconds":43.7,
   "prompt_tokens":8279, "completion_tokens":2199, "cached_tokens":0,
   "messages":[{"role":"system","chars":8559,"text":"..."}, ...],
   "response":"...", "tool_calls":[...], "empty_response":false, "error":null}

Prompt and response text are stored in full. That is the point of the file -- a run whose prompts
are elided cannot answer "what did the model actually see". Budget ~25 MB per ticker-day; the daily
runner gzips each finished day. Pass full_bodies=False to store head/tail excerpts instead.

  from call_log import CallLogger
  with CallLogger(path, ticker="NVDA", day=day, label="MSF", rep=1) as cl:
      TradingAgentsGraph(selected_analysts=[...], config=cfg, callbacks=[cl]).propagate(tk, day)

  python call_log.py summarize runs/ablation/<date>/<ticker>/<arm>/calls.jsonl
"""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler

HEAD = 400   # characters kept from the start of each message when full_bodies=False
TAIL = 200   # ... and from the end, so a truncated tool payload is still identifiable
CHARS_PER_TOKEN = 3.6  # rough, for ordering calls by size before the real usage numbers arrive


def _body(text, full):
    if full or len(text) <= HEAD + TAIL:
        return {"text": text}
    return {"head": text[:HEAD], "tail": text[-TAIL:], "elided": len(text) - HEAD - TAIL}


def _msg(m, full):
    """One prompt message, flattened: who sent it, how big it is, and what it said."""
    content = m.content
    if not isinstance(content, str):            # multimodal / content blocks
        content = json.dumps(content, default=str)
    rec = {"role": getattr(m, "type", m.__class__.__name__), "chars": len(content)}
    rec.update(_body(content, full))
    # Tool results are the usual source of runaway prompt growth, so name them.
    if getattr(m, "name", None):
        rec["name"] = m.name
    if getattr(m, "tool_calls", None):
        rec["tool_calls"] = [{"name": c.get("name"), "args": c.get("args")} for c in m.tool_calls]
    return rec


class CallLogger(BaseCallbackHandler):
    """Append one JSON object per finished LLM call. Never raises into the run."""

    raise_error = False  # a logging fault must not kill a cell

    def __init__(self, path, ticker=None, day=None, label=None, rep=None, arm=None,
                 full_bodies=True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.ident = {"ticker": ticker, "date": day, "setting": label, "rep": rep, "arm": arm}
        self.full = full_bodies
        self.seq = 0
        self.open_calls = {}    # run_id -> the start half of a record, awaiting its end
        self.fh = None

    def __enter__(self):
        self.fh = self.path.open("a")
        return self

    def __exit__(self, *exc):
        # A call still open at exit died with the process: write what is known, so the last
        # prompt before a crash is on disk rather than lost with the buffer.
        for rec in list(self.open_calls.values()):
            rec["error"] = "call never returned (process ended first)"
            self._write(rec)
        self.open_calls.clear()
        if self.fh:
            self.fh.close()
            self.fh = None

    def _write(self, rec):
        line = json.dumps(rec, default=str)
        if self.fh:
            self.fh.write(line + "\n")
            self.fh.flush()   # a cell that dies mid-call must still leave its record on disk
        else:
            with self.path.open("a") as f:
                f.write(line + "\n")

    def on_chat_model_start(self, serialized, messages, *, run_id, parent_run_id=None,
                            tags=None, metadata=None, **kw):
        try:
            self.seq += 1
            batch = messages[0] if messages else []
            msgs = [_msg(m, self.full) for m in batch]
            chars = sum(m["chars"] for m in msgs)
            self.open_calls[run_id] = {
                **self.ident,
                "ts": datetime.now(timezone.utc).isoformat(),
                "seq": self.seq, "run_id": str(run_id),
                "parent_run_id": str(parent_run_id) if parent_run_id else None,
                # LangGraph puts the node name in metadata; that is how a call is attributed
                # to an agent (Market Analyst, Trader, Portfolio Manager, ...).
                "node": (metadata or {}).get("langgraph_node"),
                "step": (metadata or {}).get("langgraph_step"),
                "model": (metadata or {}).get("ls_model_name") or os.environ.get("LLM_MODEL"),
                "tags": tags, "n_messages": len(msgs),
                "prompt_chars": chars, "prompt_tokens_est": round(chars / CHARS_PER_TOKEN),
                "messages": msgs, "_t0": time.time(),
            }
        except Exception as e:                      # never break the run over logging
            self._write({**self.ident, "event": "logger_error",
                         "where": "on_chat_model_start", "error": repr(e)})

    def _finish(self, run_id):
        rec = self.open_calls.pop(run_id, None)
        if rec is None:
            rec = {**self.ident, "seq": None, "run_id": str(run_id), "_t0": time.time(),
                   "note": "no matching call_start"}
        rec["seconds"] = round(time.time() - rec.pop("_t0"), 1)
        return rec

    def on_llm_end(self, response, *, run_id, **kw):
        try:
            rec = self._finish(run_id)
            gens = [g for batch in (response.generations or []) for g in batch]
            out = "\n".join(getattr(g, "text", "") or "" for g in gens)
            calls = []
            for g in gens:
                msg = getattr(g, "message", None)
                for c in (getattr(msg, "tool_calls", None) or []):
                    calls.append({"name": c.get("name"), "args": c.get("args")})
            usage = (response.llm_output or {}).get("token_usage") or {}
            if not usage and gens:
                usage = getattr(getattr(gens[0], "message", None), "usage_metadata", None) or {}
            detail = usage.get("prompt_tokens_details") or {}
            rec.update({
                "response_chars": len(out), "tool_calls": calls,
                "prompt_tokens": usage.get("prompt_tokens") or usage.get("input_tokens"),
                "completion_tokens": usage.get("completion_tokens") or usage.get("output_tokens"),
                "cached_tokens": (detail or {}).get("cached_tokens"),
                # An empty response with no tool call is the shape that precedes the
                # "structured output returned no parsed result" fallback.
                "empty_response": not out.strip() and not calls,
                "error": None,
            })
            rec.update({"response": _body(out, self.full)["text"]} if self.full
                       else {"response": _body(out, self.full)})
            self._write(rec)
        except Exception as e:
            self._write({**self.ident, "event": "logger_error",
                         "where": "on_llm_end", "error": repr(e)})

    def on_llm_error(self, error, *, run_id, **kw):
        try:
            rec = self._finish(run_id)
            rec.update({"response": None, "response_chars": 0, "tool_calls": [],
                        "empty_response": False,
                        "error": f"{type(error).__name__}: {error}"})
            self._write(rec)
        except Exception as e:
            self._write({**self.ident, "event": "logger_error",
                         "where": "on_llm_error", "error": repr(e)})


def _load(path):
    """Calls from a log, newest shape or the pre-2026-12-03 call_start/call_end pair shape."""
    recs = [json.loads(l) for l in Path(path).open()]
    if not any(r.get("event") in ("call_start", "call_end") for r in recs):
        return [r for r in recs if r.get("event") != "logger_error"]
    starts = {r["seq"]: r for r in recs if r.get("event") == "call_start"}
    out = []
    for r in recs:
        if r.get("event") in ("call_end", "call_error"):
            merged = {**starts.get(r.get("seq"), {}), **r}
            merged["response_chars"] = r.get("response_chars", 0)
            out.append(merged)
    return out


def summarize(path, top=8):
    """Order a cell's calls by prompt size and show what filled the biggest ones.

    This is the diagnostic for a context overflow: the growth curve says whether the prompt grows
    call over call (history accumulating) or jumps at one call (a single oversized tool result),
    and the per-message breakdown of the largest call says which message is responsible.
    """
    calls = _load(path)
    if not calls:
        print(f"no calls recorded in {path}")
        return
    print(f"{len(calls)} calls in {path}\n")
    print(f"{'seq':>4} {'node':<22} {'msgs':>5} {'prompt_tok':>11} {'out_tok':>8} {'secs':>6}  outcome")
    for r in calls:
        oc = ("error: " + str(r["error"])[:60] if r.get("error") else
              "EMPTY RESPONSE" if r.get("empty_response") else
              "tools: " + ",".join(c["name"] for c in r.get("tool_calls") or []) if r.get("tool_calls")
              else "text")
        print(f"{r.get('seq') or 0:>4} {str(r.get('node'))[:22]:<22} {r.get('n_messages') or 0:>5} "
              f"{r.get('prompt_tokens') or r.get('prompt_tokens_est') or 0:>11,} "
              f"{r.get('completion_tokens') or 0:>8,} {r.get('seconds') or 0:>6}  {oc}")

    withmsgs = [r for r in calls if r.get("messages")]
    if withmsgs:
        peak = max(withmsgs, key=lambda r: r.get("prompt_chars") or 0)
        print(f"\nlargest prompt: call #{peak.get('seq')} at node {peak.get('node')} -- "
              f"{peak.get('prompt_tokens') or peak.get('prompt_tokens_est'):,} tokens "
              f"across {peak['n_messages']} messages")
        print(f"{'#':>3} {'role':<12} {'name':<28} {'chars':>10}  excerpt")
        for i, m in enumerate(sorted(peak["messages"], key=lambda m: -m["chars"])[:top], 1):
            ex = (m.get("head") or m.get("text") or "")[:70].replace("\n", " ")
            print(f"{i:>3} {m['role']:<12} {str(m.get('name') or '-')[:28]:<28} {m['chars']:>10,}  {ex}")
    growth = [r.get("prompt_tokens") or r.get("prompt_tokens_est") or 0 for r in calls]
    print(f"\nprompt size by call: {growth}")
    print("monotonic growth => accumulating history; a single jump => one oversized tool result.")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["summarize"])
    ap.add_argument("path")
    ap.add_argument("--top", type=int, default=8)
    a = ap.parse_args()
    summarize(a.path, a.top)
