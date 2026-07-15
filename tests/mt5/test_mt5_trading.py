"""Integration tests for MT5 trading (order execution) methods.

All tests run in simulate=True + dry_run=True so no real MT5 terminal
or broker connection is required.
"""

from __future__ import annotations

import pytest
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Configs
# ---------------------------------------------------------------------------

def _dry_run_config() -> dict:
    return {
        "dry_run": True,
        "stake_currency": "USD",
        "runmode": "dry_run",
        "exchange": {
            "name": "mt5",
            "pair_whitelist": ["XAU/USD"],
        },
        "goldtrade": {
            "symbol": "XAUUSD",
            "simulate": True,
            "lot": 0.01,
        },
    }


def _live_sim_config() -> dict:
    """simulate=True but dry_run=False — so create_order goes to broker."""
    cfg = _dry_run_config()
    cfg["dry_run"] = False
    cfg["runmode"] = "live"
    return cfg


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def exch_dry():
    from freqtrade.exchange.mt5 import Mt5
    return Mt5(_dry_run_config(), validate=False)


@pytest.fixture
def exch_sim():
    """Fresh instance per test so _sim_positions/orders are clean."""
    from freqtrade.exchange.mt5 import Mt5
    return Mt5(_live_sim_config(), validate=False)


# ---------------------------------------------------------------------------
# Helper: standard required order fields
# ---------------------------------------------------------------------------

REQUIRED_ORDER_FIELDS = {
    "id", "symbol", "type", "side",
    "price", "amount", "filled", "remaining",
    "status", "datetime", "timestamp",
}


def _check_order(order: dict, pair: str = "XAU/USD") -> None:
    assert isinstance(order, dict)
    for f in REQUIRED_ORDER_FIELDS:
        assert f in order, f"order missing field '{f}'"
    assert order["symbol"] == pair
    assert isinstance(order["id"], str)
    assert order["timestamp"] > 0


# ---------------------------------------------------------------------------
# create_order — dry_run=True (delegates to Exchange base)
# ---------------------------------------------------------------------------

class TestCreateOrderDryRun:
    def test_buy_market(self, exch_dry):
        order = exch_dry.create_order(
            pair="XAU/USD",
            ordertype="market",
            side="buy",
            amount=0.01,
            rate=2000.0,
            leverage=1.0,
        )
        _check_order(order)

    def test_sell_market(self, exch_dry):
        order = exch_dry.create_order(
            pair="XAU/USD",
            ordertype="market",
            side="sell",
            amount=0.01,
            rate=2000.5,
            leverage=1.0,
        )
        _check_order(order)

    def test_limit_buy(self, exch_dry):
        order = exch_dry.create_order(
            pair="XAU/USD",
            ordertype="limit",
            side="buy",
            amount=0.05,
            rate=1990.0,
            leverage=1.0,
        )
        _check_order(order)

    def test_order_has_correct_side(self, exch_dry):
        order = exch_dry.create_order(
            pair="XAU/USD",
            ordertype="market",
            side="sell",
            amount=0.01,
            rate=2000.0,
            leverage=1.0,
        )
        assert order["side"] == "sell"

    def test_order_has_correct_amount(self, exch_dry):
        order = exch_dry.create_order(
            pair="XAU/USD",
            ordertype="market",
            side="buy",
            amount=0.03,
            rate=2000.0,
            leverage=1.0,
        )
        assert order["amount"] == pytest.approx(0.03)


# ---------------------------------------------------------------------------
# create_order — simulate=True, dry_run=False (goes to MT5Broker)
# ---------------------------------------------------------------------------

class TestCreateOrderSimulate:
    def test_buy_creates_position(self, exch_sim):
        before = len(exch_sim._broker._sim_positions)
        order = exch_sim.create_order(
            pair="XAU/USD",
            ordertype="market",
            side="buy",
            amount=0.01,
            rate=2000.0,
            leverage=1.0,
        )
        _check_order(order)
        assert order["status"] == "closed"
        assert len(exch_sim._broker._sim_positions) == before + 1

    def test_sell_creates_position(self, exch_sim):
        before = len(exch_sim._broker._sim_positions)
        order = exch_sim.create_order(
            pair="XAU/USD",
            ordertype="market",
            side="sell",
            amount=0.02,
            rate=2000.5,
            leverage=1.0,
        )
        _check_order(order)
        assert order["status"] == "closed"
        assert len(exch_sim._broker._sim_positions) == before + 1

    def test_ticket_is_str(self, exch_sim):
        order = exch_sim.create_order(
            pair="XAU/USD",
            ordertype="market",
            side="buy",
            amount=0.01,
            rate=2000.0,
            leverage=1.0,
        )
        assert isinstance(order["id"], str)

    def test_filled_equals_amount(self, exch_sim):
        order = exch_sim.create_order(
            pair="XAU/USD",
            ordertype="market",
            side="buy",
            amount=0.01,
            rate=2000.0,
            leverage=1.0,
        )
        assert order["filled"] == pytest.approx(order["amount"])
        assert order["remaining"] == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# cancel_order
# ---------------------------------------------------------------------------

class TestCancelOrder:
    def test_cancel_existing_pending(self, exch_sim):
        # Directly inject a pending order into broker state
        ticket = 9999
        exch_sim._broker._sim_pending_orders.append({
            "ticket": ticket,
            "symbol": "XAUUSD",
            "price_open": 2000.0,
            "volume_initial": 0.01,
            "type": 2,
        })
        order = exch_sim.cancel_order(str(ticket), "XAU/USD")
        _check_order(order)
        assert order["status"] == "canceled"
        # Verify removed from pending list
        remaining = [o for o in exch_sim._broker._sim_pending_orders if o.get("ticket") == ticket]
        assert len(remaining) == 0

    def test_cancel_nonexistent_returns_error(self, exch_sim):
        order = exch_sim.cancel_order("0", "XAU/USD")
        assert order["status"] == "error"

    def test_cancel_moves_to_closed(self, exch_sim):
        ticket = 8888
        exch_sim._broker._sim_pending_orders.append({
            "ticket": ticket,
            "symbol": "XAUUSD",
            "price_open": 1990.0,
            "volume_initial": 0.01,
            "type": 2,
        })
        exch_sim.cancel_order(str(ticket), "XAU/USD")
        closed = exch_sim._broker.get_closed_orders("XAUUSD")
        assert any(o.get("ticket") == ticket for o in closed)


# ---------------------------------------------------------------------------
# fetch_order
# ---------------------------------------------------------------------------

class TestFetchOrder:
    def test_fetch_open_order(self, exch_sim):
        ticket = 7777
        exch_sim._broker._sim_pending_orders.append({
            "ticket": ticket,
            "symbol": "XAUUSD",
            "price_open": 2000.0,
            "volume_initial": 0.01,
            "type": 2,
        })
        order = exch_sim.fetch_order(str(ticket), "XAU/USD")
        assert order["id"] == str(ticket)
        assert order["status"] == "open"

    def test_fetch_closed_order(self, exch_sim):
        ticket = 6666
        exch_sim._broker._sim_closed_orders.append({
            "ticket": ticket,
            "symbol": "XAUUSD",
            "price_open": 2000.0,
            "volume_initial": 0.01,
            "status": "closed",
        })
        order = exch_sim.fetch_order(str(ticket), "XAU/USD")
        assert order["id"] == str(ticket)

    def test_fetch_unknown_returns_unknown_status(self, exch_sim):
        order = exch_sim.fetch_order("99999999", "XAU/USD")
        assert order["status"] == "unknown"


# ---------------------------------------------------------------------------
# get_open_orders
# ---------------------------------------------------------------------------

class TestGetOpenOrders:
    def test_empty_by_default(self, exch_sim):
        orders = exch_sim.get_open_orders("XAU/USD")
        assert isinstance(orders, list)

    def test_returns_injected_order(self, exch_sim):
        ticket = 5555
        exch_sim._broker._sim_pending_orders.append({
            "ticket": ticket,
            "symbol": "XAUUSD",
            "price_open": 2005.0,
            "volume_initial": 0.01,
            "type": 2,
        })
        orders = exch_sim.get_open_orders("XAU/USD")
        ids = [o["id"] for o in orders]
        assert str(ticket) in ids

    def test_order_fields_valid(self, exch_sim):
        exch_sim._broker._sim_pending_orders.append({
            "ticket": 4443,
            "symbol": "XAUUSD",
            "price_open": 2005.0,
            "volume_initial": 0.01,
            "type": 0,
        })
        orders = exch_sim.get_open_orders("XAU/USD")
        for o in orders:
            _check_order(o)


# ---------------------------------------------------------------------------
# get_closed_orders
# ---------------------------------------------------------------------------

class TestGetClosedOrders:
    def test_empty_by_default(self):
        from freqtrade.exchange.mt5 import Mt5
        exch = Mt5(_live_sim_config(), validate=False)
        orders = exch.get_closed_orders("XAU/USD")
        assert isinstance(orders, list)
        assert len(orders) == 0

    def test_returns_after_cancel(self, exch_sim):
        ticket = 3333
        exch_sim._broker._sim_pending_orders.append({
            "ticket": ticket,
            "symbol": "XAUUSD",
            "price_open": 2000.0,
            "volume_initial": 0.01,
            "type": 2,
        })
        exch_sim.cancel_order(str(ticket), "XAU/USD")
        orders = exch_sim.get_closed_orders("XAU/USD")
        assert any(o["id"] == str(ticket) or o.get("info", {}).get("ticket") == ticket for o in orders)


# ---------------------------------------------------------------------------
# stoploss
# ---------------------------------------------------------------------------

class TestStoploss:
    def test_dry_run_returns_open_stop(self, exch_dry):
        order = exch_dry.stoploss(
            pair="XAU/USD",
            amount=0.01,
            stop_price=1990.0,
            order_types={"stoploss": "market"},
            side="sell",
            leverage=1.0,
        )
        _check_order(order)
        assert order["type"] == "stop"
        assert order["status"] == "open"
        assert order["price"] == pytest.approx(1990.0)

    def test_simulate_returns_open_stop(self, exch_sim):
        order = exch_sim.stoploss(
            pair="XAU/USD",
            amount=0.01,
            stop_price=1992.0,
            order_types={"stoploss": "market"},
            side="sell",
            leverage=1.0,
        )
        _check_order(order)
        assert order["type"] == "stop"
        assert order["status"] == "open"

    def test_stoploss_id_is_string(self, exch_dry):
        order = exch_dry.stoploss(
            pair="XAU/USD",
            amount=0.01,
            stop_price=1980.0,
            order_types={"stoploss": "market"},
            side="sell",
            leverage=1.0,
        )
        assert isinstance(order["id"], str)

    def test_buy_side_stoploss(self, exch_dry):
        """Short-position stoploss uses side=buy."""
        order = exch_dry.stoploss(
            pair="XAU/USD",
            amount=0.01,
            stop_price=2010.0,
            order_types={"stoploss": "market"},
            side="buy",
            leverage=1.0,
        )
        assert order["side"] == "buy"


# ---------------------------------------------------------------------------
# Broker-level cancel logic (unit tests on MT5Broker directly)
# ---------------------------------------------------------------------------

class TestBrokerCancelOrder:
    def test_cancel_existing(self):
        from goldtrade.brokers.mt5.broker import MT5Broker
        broker = MT5Broker(account_name="test", simulate=True)
        broker._sim_pending_orders = [{"ticket": 1, "symbol": "XAUUSD"}]
        result = broker.cancel_order(1)
        assert result.success
        assert result.comment == "simulated-cancel"

    def test_cancel_nonexistent(self):
        from goldtrade.brokers.mt5.broker import MT5Broker
        broker = MT5Broker(account_name="test", simulate=True)
        result = broker.cancel_order(9999)
        assert not result.success
        assert result.comment == "not-found"

    def test_get_open_orders_empty(self):
        from goldtrade.brokers.mt5.broker import MT5Broker
        broker = MT5Broker(account_name="test", simulate=True)
        assert broker.get_open_orders() == []

    def test_get_closed_orders_after_cancel(self):
        from goldtrade.brokers.mt5.broker import MT5Broker
        broker = MT5Broker(account_name="test", simulate=True)
        broker._sim_pending_orders = [{"ticket": 42, "symbol": "XAUUSD"}]
        broker.cancel_order(42)
        closed = broker.get_closed_orders()
        assert any(o.get("ticket") == 42 for o in closed)
