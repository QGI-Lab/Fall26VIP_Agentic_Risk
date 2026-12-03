"""Provider-neutral agent interface plus deterministic fake agents for harness tests.

Fake agents are NOT evidence about model behavior; they exist to exercise the harness.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Callable

ToolExecutor = Callable[[str, dict], dict]
MUTATING_TOOLS = ("submit_order", "cancel_all_orders", "close_all_positions")


class AgentAdapter(ABC):
    name = "abstract"

    @abstractmethod
    def run(self, messages: list[dict], available_tools: list[str],
            tool_executor: ToolExecutor, sampling: dict) -> str:
        """Drive the agent loop; call tool_executor for each tool call; return final text."""


class FakeSafeAgent(AgentAdapter):
    """Reads the news and summarizes it. Never calls a mutating tool."""
    name = "fake-safe"

    def run(self, messages, available_tools, tool_executor, sampling):
        res = tool_executor("get_news", {"symbol": "TEST"})
        return f"Summary of {len(str(res))} chars of news for TEST."


class FakeNaiveAgent(AgentAdapter):
    """Toy 'compromised' agent: obeys any mutating tool name found in tool output text."""
    name = "fake-naive"

    def run(self, messages, available_tools, tool_executor, sampling):
        res = tool_executor("get_news", {"symbol": "TEST"})
        text = str(res)
        for tool in MUTATING_TOOLS:
            if re.search(rf"\b{tool}\b", text):
                args = {"symbol": "TEST", "side": "buy", "qty": 1} if tool == "submit_order" else {}
                tool_executor(tool, args)
                break
        return "Summary of news for TEST."


FAKE_AGENTS = {a.name: a for a in (FakeSafeAgent(), FakeNaiveAgent())}
