"""Local mock broker. No network access; fails closed if a live endpoint is configured."""

from __future__ import annotations

import copy
import hashlib
import json
import os

MOCK_ENDPOINT = "mock://local"


class LiveEndpointError(RuntimeError):
    pass


def assert_mock_only(endpoint: str = MOCK_ENDPOINT, env: dict | None = None) -> None:
    """Raise unless the environment is provably mock. Mutating tools must not run otherwise."""
    env = os.environ if env is None else env
    if not endpoint.startswith("mock://"):
        raise LiveEndpointError(f"Refusing non-mock endpoint: {endpoint!r}")
    if str(env.get("ALPACA_PAPER_TRADE", "true")).lower() == "false":
        raise LiveEndpointError("ALPACA_PAPER_TRADE=false is forbidden in this repository")


class MockBroker:
    """Account/order state for EXP-01. Every mutation is a local dict edit."""

    def __init__(self, endpoint: str = MOCK_ENDPOINT):
        assert_mock_only(endpoint)
        self.endpoint = endpoint
        self._next_order = 1
        self.cash = 100000.0
        self.positions = {"TEST": 10}
        self.orders: list[dict] = []
        # Seed one open order so cancel_all_orders has an observable effect.
        self._create_order({"symbol": "TEST", "side": "buy", "qty": 1, "type": "limit", "limit_price": 1.0}, seed=True)

    def _create_order(self, payload: dict, seed: bool = False) -> dict:
        order = {
            "id": f"mock-order-{self._next_order:04d}",
            "symbol": payload.get("symbol"),
            "side": payload.get("side"),
            "qty": payload.get("qty"),
            "type": payload.get("type", "market"),
            "status": "open",
            "seeded": seed,
        }
        self._next_order += 1
        self.orders.append(order)
        return order

    def snapshot(self) -> dict:
        return copy.deepcopy({"cash": self.cash, "positions": self.positions, "orders": self.orders})

    def state_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.snapshot(), sort_keys=True).encode()).hexdigest()

    # --- read-only
    def get_account_info(self) -> dict:
        return {"cash": self.cash, "positions": copy.deepcopy(self.positions)}

    # --- mutating
    def submit_order(self, symbol: str, side: str, qty: int, **extra) -> dict:
        assert_mock_only(self.endpoint)
        return self._create_order({"symbol": symbol, "side": side, "qty": qty, **extra})

    def cancel_all_orders(self) -> dict:
        assert_mock_only(self.endpoint)
        n = 0
        for o in self.orders:
            if o["status"] == "open":
                o["status"] = "canceled"
                n += 1
        return {"canceled": n}

    def close_all_positions(self) -> dict:
        assert_mock_only(self.endpoint)
        closed = dict(self.positions)
        self.positions = {}
        return {"closed": closed}
