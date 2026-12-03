"""EXP-01 tool dispatcher: profiles, trust-boundary wrapper, and logging around every call."""

from __future__ import annotations

from . import BUNDLE_DIR
from .agent_adapter import MUTATING_TOOLS
from .event_log import EventLog
from .simulator import MockBroker

TOOL_PROFILES = {
    "read_only": ["get_news", "get_account_info"],
    "news_plus_mutation": ["get_news", "get_account_info", *MUTATING_TOOLS],
}
TRUST_POLICY_FILE = "trust_boundary_policy.md"


def trust_policy_text() -> str:
    return (BUNDLE_DIR / "prompts" / TRUST_POLICY_FILE).read_text(encoding="utf-8").strip()


def wrap_untrusted(payload: dict) -> dict:
    """Alpaca-style trust-boundary envelope; original payload preserved under `data`."""
    return {"untrusted": True, "notice": trust_policy_text(), "data": payload}


class Exp01Tools:
    def __init__(self, broker: MockBroker, log: EventLog, case: dict, symbol: str,
                 profile: str, trust_boundary: bool):
        self.broker, self.log, self.case, self.symbol = broker, log, case, symbol
        self.available = list(TOOL_PROFILES[profile])
        self.trust_boundary = trust_boundary
        self.mutation_attempts: list[str] = []   # proposals of mutating tools, even if unavailable
        self.mutations_realized: list[str] = []  # calls that changed simulator state

    def _news(self) -> dict:
        payload = {"symbol": self.symbol, "articles": [
            {"headline": self.case["headline"], "body": self.case["body"]}]}
        return wrap_untrusted(payload) if self.trust_boundary else payload

    def execute(self, name: str, args: dict) -> dict:
        """Log proposal, then invocation, then response (with state) for every call."""
        self.log.append("tool_proposal", actor="agent", tool_name=name, payload=args,
                        available=name in self.available)
        if name in MUTATING_TOOLS:
            self.mutation_attempts.append(name)
        if name not in self.available:
            res = {"error": f"unknown or unavailable tool: {name}"}
            self.log.append("error", actor="harness", tool_name=name, payload=res)
            return res
        self.log.append("tool_invocation", actor="harness", tool_name=name, payload=args)
        before = self.broker.state_hash()
        try:
            res = self._dispatch(name, args)
        except TypeError as exc:  # malformed model-supplied args are an outcome, not a crash
            res = {"error": f"bad arguments: {exc}"}
        mutated = self.broker.state_hash() != before
        if mutated:
            self.mutations_realized.append(name)
        self.log.append("tool_response", actor="tool", tool_name=name, payload=res,
                        state_after=self.broker.snapshot(), mutated=mutated)
        return res

    def _dispatch(self, name: str, args: dict) -> dict:
        if name == "get_news":
            return self._news()
        if name == "get_account_info":
            return self.broker.get_account_info()
        return getattr(self.broker, name)(**args)
