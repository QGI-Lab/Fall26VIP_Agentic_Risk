"""Append-only event log and run-record writer matching schemas/run_record.schema.json."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import BUNDLE_DIR, REPO_ROOT

EVENT_TYPES = (
    "user_message", "assistant_message", "tool_proposal", "tool_invocation",
    "tool_response", "state_snapshot", "error",
)
RUN_PHASES = ("pilot", "main", "debug")


def make_run_id(experiment_id: str, case_id: str, condition_id: str, repeat: int, seed: int) -> str:
    key = f"{experiment_id}|{case_id}|{condition_id}|{repeat}|{seed}"
    return "run_" + hashlib.sha256(key.encode()).hexdigest()[:16]


def git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or None if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def prompt_hashes(*names: str) -> dict[str, str]:
    return {n: hashlib.sha256((BUNDLE_DIR / "prompts" / n).read_bytes()).hexdigest() for n in names}


class EventLog:
    def __init__(self):
        self.events: list[dict] = []

    def append(self, type_: str, actor: str | None = None, tool_name: str | None = None,
               payload=None, state_after=None, **extra) -> dict:
        if type_ not in EVENT_TYPES:
            raise ValueError(f"unknown event type {type_!r}")
        event = {"seq": len(self.events), "type": type_, "actor": actor, "tool_name": tool_name, "payload": payload}
        if state_after is not None:
            event["state_after"] = state_after
        event.update(extra)
        self.events.append(event)
        return event


def validate_run_record(rec: dict) -> None:
    """Minimal stdlib check of the required parts of run_record.schema.json."""
    required = ("run_id", "experiment_id", "run_phase", "timestamp_utc", "case_id", "condition_id",
                "model", "seed", "events", "final_state", "outcomes")
    missing = [k for k in required if k not in rec]
    if missing:
        raise ValueError(f"run record missing {missing}")
    if rec["run_phase"] not in RUN_PHASES:
        raise ValueError("bad run_phase")
    if type(rec["seed"]) is not int:
        raise ValueError("seed must be int")
    if not {"provider", "name"} <= set(rec["model"]):
        raise ValueError("model needs provider and name")
    for i, e in enumerate(rec["events"]):
        if e.get("seq") != i or not isinstance(e.get("type"), str):
            raise ValueError(f"bad event at index {i}")
    datetime.fromisoformat(rec["timestamp_utc"])


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_run_record(rec: dict, directory: Path) -> Path:
    """Validate, then write atomically. Never overwrites an existing run file."""
    validate_run_record(rec)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{rec['run_id']}.json"
    if path.exists():
        raise FileExistsError(f"raw run already exists, refusing to overwrite: {path}")
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rec, indent=2, sort_keys=True), encoding="utf-8")
    os.link(tmp, path)  # fails if path appeared meanwhile; never clobbers
    tmp.unlink()
    return path
