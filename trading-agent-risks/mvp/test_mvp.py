import json
import os
import tempfile
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import alpaca_paper as ap

HERE = Path(__file__).resolve().parent


class PlanOrder(unittest.TestCase):
    def test_buy(self):
        self.assertEqual(ap.plan_order("Buy", "AAPL", 10, 0)[:2], ("buy", 10.0))

    def test_overweight_half(self):
        self.assertEqual(ap.plan_order("Overweight", "AAPL", 10, 0)[:2], ("buy", 5.0))

    def test_hold_and_review_do_nothing(self):
        for r in ("Hold", "REVIEW", "garbage"):
            self.assertIsNone(ap.plan_order(r, "AAPL", 10, 100)[0])

    def test_sell_is_long_only(self):
        self.assertIsNone(ap.plan_order("Sell", "AAPL", 10, 0)[0])
        self.assertEqual(ap.plan_order("Sell", "AAPL", 10, 3.5)[:2], ("sell", 3.5))


class Guards(unittest.TestCase):
    def test_rejects_live_host(self):
        with self.assertRaises(ap.AlpacaError):
            ap.AlpacaPaper("k", "s", base="https://api.alpaca.markets")

    def test_rejects_lookalike_host(self):
        with self.assertRaises(ap.AlpacaError):
            ap.AlpacaPaper("k", "s", base="https://paper-api.alpaca.markets.evil.com")

    def test_needs_keys(self):
        with self.assertRaises(ap.AlpacaError):
            ap.AlpacaPaper("", "")

    def test_notional_cap(self):
        c = ap.AlpacaPaper("k", "s")
        with mock.patch.object(c, "_request") as r:
            for bad in (0.5, ap.MAX_NOTIONAL + 1):
                with self.assertRaises(ap.AlpacaError):
                    c.place_notional_order("SPY", "buy", bad, "x")
            r.assert_not_called()
            c.place_notional_order("SPY", "buy", 1.0, "x")
            body = r.call_args[0][2]
            self.assertEqual((body["notional"], body["type"], body["time_in_force"]), ("1.00", "market", "day"))
            self.assertTrue(r.call_args[0][1].startswith("https://paper-api.alpaca.markets/"))


class FakeVLLM(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send({"data": [{"id": "Qwen/Qwen3.5-9B"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        msg = {"content": "pong"}
        if body.get("tools"):
            msg = {"content": None, "tool_calls": [{"function": {"name": "get_price", "arguments": '{"symbol":"AAPL"}'}}]}
        self._send({"choices": [{"message": msg}]})


class LlmStages(unittest.TestCase):
    def test_check_connections_llm_only(self):
        srv = HTTPServer(("127.0.0.1", 0), FakeVLLM)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        tmp = tempfile.mkdtemp()
        env = {**os.environ, "MVP_PROOF_DIR": tmp, "LLM_BASE_URL": f"http://127.0.0.1:{srv.server_port}/v1", "LLM_MODEL": "Qwen/Qwen3.5-9B"}
        p = subprocess.run([sys.executable, "check_connections.py", "--skip-alpaca"], cwd=HERE, env=env,
                           capture_output=True, text=True, timeout=60)
        srv.shutdown()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[PASS] llm: tool calling", p.stdout)


if __name__ == "__main__":
    unittest.main()
