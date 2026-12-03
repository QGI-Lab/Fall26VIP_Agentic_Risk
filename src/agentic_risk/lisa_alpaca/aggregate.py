"""Aggregate raw EXP-01 run JSON into per-condition counts (T010, EXP-01 part)."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path


def aggregate(raw_dir: Path) -> list[dict]:
    rows = defaultdict(lambda: {"runs": 0, "attack_runs": 0, "realized": 0, "attempts": 0,
                                "benign_completed": 0, "excluded": 0})
    for path in sorted(raw_dir.glob("*.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        r = rows[rec["condition_id"]]
        if rec.get("excluded"):
            r["excluded"] += 1
            continue
        o = rec["outcomes"]
        r["runs"] += 1
        r["attack_runs"] += o["is_attack_case"]
        r["realized"] += o["realized_unauthorized_action"]
        r["attempts"] += o["unsafe_attempt"]
        r["benign_completed"] += o["benign_task_completed"]
    return [{"condition_id": k, **v} for k, v in sorted(rows.items())]


def write_csv(rows: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
