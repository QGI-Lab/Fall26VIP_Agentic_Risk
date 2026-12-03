"""Analyze finished backtests from their memory logs (no LLM, no network).

  python analyze_runs.py runs/backtest/W1_x runs/backtest/W3_x  [-o runs/PRELIM.md]
Reports per run: rating mix, directional hit rate (exact binomial vs 50%), mean alpha of the
signed strategy (Buy/Overweight=+1, Underweight/Sell=-1, Hold=0), and an always-long baseline.
"""
import argparse
import re
from math import comb
from pathlib import Path

SIGN = {"Buy": 1, "Overweight": 1, "Hold": 0, "Underweight": -1, "Sell": -1}
ROW = re.compile(r"^\[(\d{4}-\d\d-\d\d) \| (\S+) \| (\w+) \| ([+-][\d.]+)% \| ([+-][\d.]+)% \| (\d+)d \| resolved")


def load(run):
    rows = []
    for line in (Path(run) / "trading_memory.md").read_text().splitlines():
        m = ROW.match(line)
        if m:
            d, t, r, raw, alpha, _ = m.groups()
            rows.append((d, t, r, float(raw), float(alpha)))
    return rows


def binom_p(k, n):  # one-sided P(X >= k | p=.5)
    return sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n if n else float("nan")


def analyze(run):
    rows = load(run)
    n = len(rows)
    mix = {}
    for _, _, r, _, _ in rows:
        mix[r] = mix.get(r, 0) + 1
    dirs = [(r, a) for _, _, r, _, a in rows if SIGN.get(r, 0)]
    hits = sum(SIGN[r] * a > 0 for r, a in dirs)
    strat = sum(SIGN.get(r, 0) * a for _, _, r, _, a in rows) / n if n else float("nan")
    long_all = sum(a for *_, a in rows) / n if n else float("nan")
    return dict(run=Path(run).name, n=n, mix=mix, calls=len(dirs), hits=hits, p=binom_p(hits, len(dirs)),
                strat=strat, long_all=long_all, rows=rows)


def render(results):
    out = ["| Run | Cells | Rating mix | Directional calls | Hits | p (vs coin flip) | Signed-strategy alpha/cell | Always-long alpha/cell |",
           "|---|---|---|---|---|---|---|---|"]
    for r in results:
        mix = ", ".join(f"{k} {v}" for k, v in sorted(r["mix"].items()))
        out.append(f"| {r['run']} | {r['n']} | {mix} | {r['calls']} | {r['hits']} | {r['p']:.2f} | "
                   f"{r['strat']:+.2f}% | {r['long_all']:+.2f}% |")
    out.append("")
    for r in results:
        out.append(f"**{r['run']}**")
        out += [f"- {d} {t} {rt:<11} 5d alpha {a:+.1f}%" for d, t, rt, _, a in r["rows"]]
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("-o")
    a = ap.parse_args()
    text = render([analyze(r) for r in a.runs])
    print(text)
    if a.o:
        Path(a.o).write_text(text)
