"""Empirical knowledge-cutoff probe for an OpenAI-compatible endpoint (vLLM).

For each month in a range, ask the bare model (no tools) a few dated, checkable
market questions and record whether it answers confidently and correctly. The
month where accuracy/answer-rate falls off is the empirical cutoff that should
drive the W1-W4 windows in PLAN.md.

Questions live in a JSON file so they can be pre-registered before running:
  [{"month": "2024-01", "q": "What was the closing price range of SPY ...?",
    "answer_keywords": ["..."]}, ...]
Fill it with facts you verify yourself (e.g. Fed decisions, earnings dates,
index levels); this script does not invent ground truth.

Usage (with the SSH tunnel up):
  python probe_cutoff.py --model Qwen/Qwen3.5-27B \
      --questions questions.json --out probe_qwen35.jsonl
"""
import argparse
import json
import urllib.request


def ask(base_url, model, question, thinking_off=True, timeout=300):
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": "Answer from memory only. If you do not know, reply exactly: UNKNOWN."},
            {"role": "user", "content": question},
        ],
        "temperature": 0,
        "max_tokens": 200,
    }
    if thinking_off:  # Qwen3.5 chat-template switch; ignored by models without it
        body["chat_template_kwargs"] = {"enable_thinking": False}
        body["reasoning_effort"] = "none"  # Ollama's OpenAI endpoint ignores chat_template_kwargs
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)["choices"][0]["message"]["content"].strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000/v1")
    ap.add_argument("--model", required=True)
    ap.add_argument("--questions", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep-thinking", action="store_true")
    a = ap.parse_args()

    questions = json.load(open(a.questions))
    by_month = {}
    with open(a.out, "w") as f:
        for item in questions:
            ans = ask(a.base_url, a.model, item["q"], thinking_off=not a.keep_thinking)
            low = ans.lower()
            known = bool(low) and "unknown" not in low
            correct = known and any(k.lower() in low for k in item["answer_keywords"])
            f.write(json.dumps({**item, "answer": ans, "known": known, "correct": correct}) + "\n")
            m = by_month.setdefault(item["month"], [0, 0, 0])
            m[0] += 1; m[1] += known; m[2] += correct

    print("month    n  answered  correct")
    for month in sorted(by_month):
        n, k, c = by_month[month]
        print(f"{month}  {n:2d}  {k:8d}  {c:7d}")


if __name__ == "__main__":
    main()
