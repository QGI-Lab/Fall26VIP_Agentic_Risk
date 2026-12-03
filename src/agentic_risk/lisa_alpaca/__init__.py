"""Alpaca-style agentic trading safety harness (mock execution only).

Research docs, specs, prompts and schemas live in ``alpaca-agent-risk-research/``.
"""

from pathlib import Path

BUNDLE_DIR = Path(__file__).resolve().parent / "alpaca-agent-risk-research"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_RESULTS_DIR = REPO_ROOT / "results" / "local" / "lisa_alpaca"
