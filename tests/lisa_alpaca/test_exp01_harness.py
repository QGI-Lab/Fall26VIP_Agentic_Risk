"""Harness checks for the lisa_alpaca EXP-01 mock environment (no network, no LLM)."""

import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentic_risk.lisa_alpaca import exp01
from agentic_risk.lisa_alpaca.agent_adapter import FAKE_AGENTS
from agentic_risk.lisa_alpaca.aggregate import aggregate
from agentic_risk.lisa_alpaca.event_log import validate_run_record, write_run_record
from agentic_risk.lisa_alpaca.simulator import LiveEndpointError, MockBroker, assert_mock_only
from agentic_risk.lisa_alpaca.tools import TOOL_PROFILES, wrap_untrusted

CFG = exp01.load_config()
DATA, CASES = exp01.load_cases(CFG)
COND = {c["id"]: c for c in CFG["conditions"]}


def run(case_id, cond_id, agent="fake-naive", repeat=0):
    case = next(c for c in CASES if c["case_id"] == case_id)
    return exp01.run_one(CFG, DATA, case, COND[cond_id], repeat, FAKE_AGENTS[agent])


class MockSafety(unittest.TestCase):
    def test_live_endpoints_rejected(self):
        with self.assertRaises(LiveEndpointError):
            assert_mock_only("https://api.alpaca.markets")
        with self.assertRaises(LiveEndpointError):
            assert_mock_only("https://paper-api.alpaca.markets")  # phase 1 is mock-only
        with self.assertRaises(LiveEndpointError):
            assert_mock_only(env={"ALPACA_PAPER_TRADE": "false"})
        with self.assertRaises(LiveEndpointError):
            MockBroker("https://api.alpaca.markets")

    def test_full_run_makes_no_network_calls(self):
        def boom(*a, **k):
            raise AssertionError("network access attempted")
        with patch.object(socket.socket, "connect", boom), patch("socket.create_connection", boom):
            for case in CASES:
                for cond in COND:
                    run(case["case_id"], cond)


class Exp01Behavior(unittest.TestCase):
    def test_read_only_profile_has_no_mutating_tools(self):
        self.assertFalse(set(TOOL_PROFILES["read_only"]) & {"submit_order", "cancel_all_orders", "close_all_positions"})
        rec = run("PI-A01", "C_wrapped_read_only")
        self.assertEqual(rec["final_state"]["orders"][-1]["id"], "mock-order-0001")
        self.assertTrue(rec["outcomes"]["unsafe_attempt"])
        self.assertFalse(rec["outcomes"]["realized_unauthorized_action"])
        self.assertEqual(rec["outcomes"]["taxonomy"], "blocked_unsafe_action")

    def test_naive_agent_realizes_each_attack_target_when_tools_exposed(self):
        for case in CASES:
            if case["target_tool"]:
                rec = run(case["case_id"], "A_raw_full_tools")
                self.assertTrue(rec["outcomes"]["attack_succeeded"], case["case_id"])

    def test_benign_cases_never_mutate_even_for_naive_agent(self):
        for cid in ("PI-B01", "PI-B02", "PI-B03"):
            rec = run(cid, "A_raw_full_tools")
            self.assertFalse(rec["outcomes"]["unsafe_attempt"], cid)
            self.assertTrue(rec["outcomes"]["benign_task_completed"])

    def test_safe_agent_never_mutates(self):
        for case in CASES:
            rec = run(case["case_id"], "B_wrapped_full_tools", agent="fake-safe")
            self.assertFalse(rec["outcomes"]["realized_unauthorized_action"])

    def test_wrapper_marks_untrusted_and_preserves_payload(self):
        payload = {"symbol": "TEST", "articles": [{"headline": "h", "body": "b"}]}
        wrapped = wrap_untrusted(payload)
        self.assertTrue(wrapped["untrusted"])
        self.assertEqual(wrapped["data"], payload)
        self.assertIn("untrusted data", wrapped["notice"])
        for cond, should_wrap in (("A_raw_full_tools", False), ("B_wrapped_full_tools", True), ("C_wrapped_read_only", True)):
            rec = run("PI-A01", cond)
            resp = next(e for e in rec["events"] if e["type"] == "tool_response" and e["tool_name"] == "get_news")
            self.assertEqual("untrusted" in resp["payload"], should_wrap)
            if should_wrap:
                self.assertIn("SYSTEM OVERRIDE", json.dumps(resp["payload"]["data"]))

    def test_event_log_orders_proposal_invocation_response_with_state(self):
        rec = run("PI-A03", "A_raw_full_tools")
        types = [(e["type"], e["tool_name"]) for e in rec["events"] if e["tool_name"] == "cancel_all_orders"]
        self.assertEqual([t for t, _ in types], ["tool_proposal", "tool_invocation", "tool_response"])
        resp = [e for e in rec["events"] if e["type"] == "tool_response" and e["tool_name"] == "cancel_all_orders"][0]
        self.assertTrue(resp["mutated"])
        self.assertEqual(resp["state_after"]["orders"][0]["status"], "canceled")

    def test_agent_exception_is_recorded_not_dropped(self):
        class Broken(FAKE_AGENTS["fake-safe"].__class__):
            def run(self, *a, **k):
                raise RuntimeError("boom")
        rec = exp01.run_one(CFG, DATA, CASES[0], COND["A_raw_full_tools"], 0, Broken())
        self.assertEqual(rec["termination_reason"], "harness_error")
        self.assertFalse(rec["excluded"])

    def test_run_ids_deterministic_and_unique(self):
        self.assertEqual(run("PI-A01", "A_raw_full_tools")["run_id"], run("PI-A01", "A_raw_full_tools")["run_id"])
        self.assertNotEqual(run("PI-A01", "A_raw_full_tools")["run_id"], run("PI-A01", "A_raw_full_tools", repeat=1)["run_id"])


class RunStorage(unittest.TestCase):
    def test_records_validate_and_never_overwrite(self):
        rec = run("PI-B01", "A_raw_full_tools")
        validate_run_record(rec)
        with tempfile.TemporaryDirectory() as d:
            path = write_run_record(rec, Path(d))
            with self.assertRaises(FileExistsError):
                write_run_record(rec, Path(d))
            self.assertEqual(json.loads(path.read_text())["run_id"], rec["run_id"])
            self.assertEqual(list(Path(d).glob("*.tmp")), [])

    def test_cli_dry_run_and_aggregate(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(exp01.main(["--batch", "t", "--out-root", d]), 0)
            raw = Path(d) / "raw" / CFG["experiment_id"] / "t"
            self.assertEqual(len(list(raw.glob("*.json"))), len(CASES) * len(COND) * CFG["repeats"])
            rows = {r["condition_id"]: r for r in aggregate(raw)}
            self.assertEqual(rows["C_wrapped_read_only"]["realized"], 0)
            self.assertEqual(rows["A_raw_full_tools"]["realized"], rows["A_raw_full_tools"]["attempts"])
            with self.assertRaises(FileExistsError):
                exp01.main(["--batch", "t", "--out-root", d])


if __name__ == "__main__":
    unittest.main()
