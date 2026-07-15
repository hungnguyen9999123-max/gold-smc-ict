"""MetaTrader 5 broker adapter.

The adapter supports both the real `MetaTrader5` package and an in-process
simulation mode so the rest of the codebase can be exercised in environments
without a terminal installed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import logging
import os


logger = logging.getLogger(__name__)

try:  # pragma: no cover - optional dependency
    import MetaTrader5 as mt5  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    mt5 = None


@dataclass(slots=True)
class MT5OrderResult:
    success: bool
    ticket: int | None
    retcode: int | None
    comment: str
    request: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class MT5PositionSnapshot:
    ticket: int
    symbol: str
    side: str
    volume: float
    price_open: float
    price_current: float
    profit: float
    time: datetime
    account: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class MT5BrokerError(RuntimeError):
    """Raised when the broker cannot satisfy a request."""


class MT5Broker:
    def __init__(
        self,
        *,
        account_name: str,
        login: int | None = None,
        password: str | None = None,
        server: str | None = None,
        path: str | None = None,
        symbol: str = "GOLD",
        volume: float = 0.01,
        simulate: bool | None = None,
        magic: int = 20260715,
    ) -> None:
        self.account_name = account_name
        self.login = login
        self.password = password
        self.server = server
        self.path = path
        self.symbol = symbol
        self.volume = volume
        self.magic = magic
        self.connected = False
        self._simulate = simulate if simulate is not None else mt5 is None
        self._sim_balance = 100.0
        self._sim_equity = 100.0
        self._sim_positions: list[MT5PositionSnapshot] = []
        # In simulate mode, track closed orders for get_closed_orders()
        self._sim_closed_orders: list[dict[str, Any]] = []
        # Pending (pending limit/stop) orders – represented as dicts in sim mode
        self._sim_pending_orders: list[dict[str, Any]] = []

    def connect(self) -> bool:
        if self._simulate:
            logger.warning("MT5Broker running in simulation mode for %s", self.account_name)
            self.connected = True
            return True
        if mt5 is None:
            raise MT5BrokerError("MetaTrader5 package is not installed.")
        if not mt5.initialize(path=self.path):
            raise MT5BrokerError(f"Unable to initialize MetaTrader5: {mt5.last_error()}")
        if self.login is not None and not mt5.login(self.login, self.password or "", self.server):
            raise MT5BrokerError(f"Unable to login account {self.login}: {mt5.last_error()}")

        # XM names its USD gold instrument ``GOLD`` on some server groups,
        # while GoldTrade/Freqtrade uses the portable XAUUSD/XAU/USD symbol.
        # Resolve that documented terminal alias only when the requested
        # symbol is not available, so brokers that expose XAUUSD retain their
        # native symbol unchanged.
        symbol_info = mt5.symbol_info(self.symbol)
        if symbol_info is None and self.symbol.upper() == "XAUUSD":
            for candidate in ("GOLD",):
                candidate_info = mt5.symbol_info(candidate)
                if candidate_info is not None:
                    logger.info(
                        "MT5 symbol %s is unavailable on %s; using broker alias %s.",
                        self.symbol,
                        self.server or "the connected server",
                        candidate,
                    )
                    self.symbol = candidate
                    symbol_info = candidate_info
                    break

        if symbol_info is None:
            raise MT5BrokerError(
                f"Configured MT5 symbol {self.symbol!r} is unavailable: {mt5.last_error()}"
            )
        if not getattr(symbol_info, "visible", False) and not mt5.symbol_select(self.symbol, True):
            raise MT5BrokerError(
                f"Unable to activate MT5 symbol {self.symbol!r}: {mt5.last_error()}"
            )
        self.connected = True
        return True

    def disconnect(self) -> None:
        if self._simulate:
            self.connected = False
            return
        if mt5 is not None:
            mt5.shutdown()
        self.connected = False

    def get_account_info(self) -> dict[str, Any]:
        """Return a comprehensive account snapshot.

        Covers:
        - simulate mode  →  synthetic values from _sim_balance/_sim_equity
        - real/demo live →  mt5.account_info() (both account types share the same API)
        """
        now_ts = int(datetime.now(tz=UTC).timestamp() * 1000)

        if self._simulate or mt5 is None:
            return {
                "account_name": self.account_name,
                "login": 0,
                "server": "simulate",
                "company": "GoldTrade AI Simulate",
                "is_demo": True,
                "leverage": 100,
                "balance": self._sim_balance,
                "equity": self._sim_equity,
                "margin": 0.0,
                "free_margin": self._sim_equity,
                "margin_level": None,
                "profit": self._sim_equity - self._sim_balance,
                "credit": 0.0,
                "currency": "USD",
                "timestamp_ms": now_ts,
            }

        info = mt5.account_info()
        if info is None:
            raise MT5BrokerError(
                f"mt5.account_info() returned None for account {self.account_name}. "
                f"Last error: {mt5.last_error()}"
            )

        balance = float(info.balance)
        equity = float(info.equity)
        margin = float(info.margin)
        free_margin = float(info.margin_free)
        margin_level = float(info.margin_level) if getattr(info, "margin_level", None) else None

        account_type = getattr(info, "trade_mode", None)
        # ACCOUNT_TRADE_MODE_DEMO = 0, REAL = 2
        is_demo = (account_type == 0) if account_type is not None else False

        result = {
            "account_name": self.account_name,
            "login": int(info.login),
            "server": str(info.server),
            "company": str(info.company),
            "is_demo": is_demo,
            "leverage": int(info.leverage),
            "balance": balance,
            "equity": equity,
            "margin": margin,
            "free_margin": free_margin,
            "margin_level": margin_level,
            "profit": float(info.profit),
            "credit": float(info.credit),
            "currency": str(info.currency),
            "timestamp_ms": now_ts,
        }
        logger.debug(
            "get_account_info: login=%s server=%s is_demo=%s balance=%.2f equity=%.2f",
            result["login"], result["server"], is_demo, balance, equity,
        )
        return result

    def get_balance(self) -> dict[str, Any]:
        """Backwards-compatible thin wrapper around get_account_info()."""
        info = self.get_account_info()
        return {
            "account_name": info["account_name"],
            "balance": info["balance"],
            "equity": info["equity"],
            "free_margin": info["free_margin"],
            "currency": info["currency"],
            "timestamp": datetime.now(tz=UTC),
        }

    # ------------------------------------------------------------------
    # Position helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _position_to_dict(p: Any) -> dict[str, Any]:
        """Convert either a MT5PositionSnapshot or an mt5 position namedtuple
        to a standardised dict shape."""
        if hasattr(p, "_asdict"):
            d = p._asdict()
            # MT5 position namedtuple uses 'profit' and 'price_current'
            return {
                "ticket": int(d.get("ticket", 0)),
                "symbol": str(d.get("symbol", "")),
                "side": "buy" if d.get("type", 0) == 0 else "sell",
                "volume": float(d.get("volume", 0.0)),
                "price_open": float(d.get("price_open", 0.0)),
                "price_current": float(d.get("price_current", 0.0)),
                "profit": float(d.get("profit", 0.0)),
                "swap": float(d.get("swap", 0.0)),
                "commission": float(d.get("commission", 0.0)),
                "sl": float(d.get("sl", 0.0)),
                "tp": float(d.get("tp", 0.0)),
                "time_ms": int(d.get("time", 0)) * 1000,
                "comment": str(d.get("comment", "")),
                "magic": int(d.get("magic", 0)),
                "info": d,
            }
        # MT5PositionSnapshot dataclass
        return {
            "ticket": int(getattr(p, "ticket", 0)),
            "symbol": str(getattr(p, "symbol", "")),
            "side": str(getattr(p, "side", "buy")),
            "volume": float(getattr(p, "volume", 0.0)),
            "price_open": float(getattr(p, "price_open", 0.0)),
            "price_current": float(getattr(p, "price_current", 0.0)),
            "profit": float(getattr(p, "profit", 0.0)),
            "swap": 0.0,
            "commission": 0.0,
            "sl": 0.0,
            "tp": 0.0,
            "time_ms": int(getattr(p, "time", datetime.now(tz=UTC)).timestamp() * 1000)
                if hasattr(getattr(p, "time", None), "timestamp") else 0,
            "comment": "",
            "magic": 0,
            "info": {},
        }

    def fetch_positions(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Return open positions for *symbol* (or all if None).

        Works for real accounts, demo accounts (identical API), and simulate mode.
        """
        if self._simulate or mt5 is None:
            positions = self._sim_positions
            if symbol:
                positions = [p for p in positions if p.symbol == symbol]
            result = [self._position_to_dict(p) for p in positions]
            logger.debug("fetch_positions [simulate]: %d positions", len(result))
            return result

        try:
            kwargs: dict[str, Any] = {}
            if symbol:
                kwargs["symbol"] = symbol
            raw = mt5.positions_get(**kwargs)
            if raw is None:
                logger.warning("fetch_positions: positions_get returned None")
                return []
            result = [self._position_to_dict(p) for p in raw]
            logger.info("fetch_positions: %d open positions (symbol=%s)", len(result), symbol)
            return result
        except Exception as exc:
            logger.error("fetch_positions failed: %s", exc)
            return []

    def get_positions(self) -> list[dict[str, Any]]:
        """Return positions for the configured symbol (backwards compat)."""
        return self.fetch_positions(self.symbol)



    def _symbol_tick(self) -> Any:
        if self._simulate or mt5 is None:
            return type("Tick", (), {"ask": 0.0, "bid": 0.0, "last": 0.0})()
        tick = mt5.symbol_info_tick(self.symbol)
        if tick is None:
            raise MT5BrokerError(f"Unable to read tick data for {self.symbol}.")
        return tick

    def _send(self, side: str, volume: float, price: float | None = None, sl: float | None = None, tp: float | None = None, comment: str = "GoldTrade AI") -> MT5OrderResult:
        if self._simulate or mt5 is None:
            ticket = len(self._sim_positions) + 1
            tick = self._symbol_tick()
            open_price = price or (tick.ask if side == "buy" else tick.bid)
            self._sim_positions.append(
                MT5PositionSnapshot(
                    ticket=ticket,
                    symbol=self.symbol,
                    side=side,
                    volume=volume,
                    price_open=open_price,
                    price_current=open_price,
                    profit=0.0,
                    time=datetime.now(tz=UTC),
                    account=self.account_name,
                )
            )
            return MT5OrderResult(
                success=True,
                ticket=ticket,
                retcode=0,
                comment="simulated",
                request={"side": side, "volume": volume, "price": open_price, "sl": sl, "tp": tp},
            )

        tick = self._symbol_tick()
        order_type = mt5.ORDER_TYPE_BUY if side == "buy" else mt5.ORDER_TYPE_SELL
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": self.symbol,
            "volume": volume,
            "type": order_type,
            "price": price or (tick.ask if side == "buy" else tick.bid),
            "sl": sl,
            "tp": tp,
            "deviation": 20,
            "magic": self.magic,
            "comment": comment,
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": getattr(mt5, "ORDER_FILLING_FOK", 0),
        }
        result = mt5.order_send(request)
        if result is None:
            raise MT5BrokerError(f"Order send returned no result for {self.symbol}.")
        return MT5OrderResult(
            success=bool(result.retcode == mt5.TRADE_RETCODE_DONE),
            ticket=getattr(result, "order", None),
            retcode=getattr(result, "retcode", None),
            comment=getattr(result, "comment", ""),
            request=request,
            raw=result._asdict() if hasattr(result, "_asdict") else {},
        )

    def get_open_orders(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Return pending (limit/stop) orders for *symbol* (or all if None)."""
        sym = symbol or self.symbol
        if self._simulate or mt5 is None:
            return [o for o in self._sim_pending_orders if not symbol or o.get("symbol") == sym]
        try:
            orders = mt5.orders_get(symbol=sym)
            if orders is None:
                return []
            return [o._asdict() for o in orders]
        except Exception as exc:
            logger.warning("get_open_orders failed: %s", exc)
            return []

    def get_closed_orders(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Return historical (closed/cancelled) orders for *symbol*."""
        sym = symbol or self.symbol
        if self._simulate or mt5 is None:
            return [o for o in self._sim_closed_orders if not symbol or o.get("symbol") == sym]
        try:
            from datetime import timedelta
            now = datetime.now(tz=UTC)
            since = now - timedelta(days=7)
            orders = mt5.history_orders_get(since, now, group=f"*{sym}*")
            if orders is None:
                return []
            return [o._asdict() for o in orders]
        except Exception as exc:
            logger.warning("get_closed_orders failed: %s", exc)
            return []

    def cancel_order(self, ticket: int) -> MT5OrderResult:
        """Cancel a pending order by ticket.  In simulate mode removes from
        the in-memory pending order list."""
        if self._simulate or mt5 is None:
            before = len(self._sim_pending_orders)
            self._sim_pending_orders = [
                o for o in self._sim_pending_orders if o.get("ticket") != ticket
            ]
            removed = before - len(self._sim_pending_orders)
            if removed:
                self._sim_closed_orders.append({
                    "ticket": ticket,
                    "symbol": self.symbol,
                    "status": "canceled",
                    "timestamp": int(datetime.now(tz=UTC).timestamp() * 1000),
                })
            return MT5OrderResult(
                success=removed > 0,
                ticket=ticket,
                retcode=0 if removed else -1,
                comment="simulated-cancel" if removed else "not-found",
            )
        try:
            request = {
                "action": mt5.TRADE_ACTION_REMOVE,
                "order": ticket,
                "comment": "GoldTrade AI cancel",
            }
            result = mt5.order_send(request)
            if result is None:
                raise MT5BrokerError(f"Cancel returned no result for ticket {ticket}")
            return MT5OrderResult(
                success=bool(result.retcode == mt5.TRADE_RETCODE_DONE),
                ticket=ticket,
                retcode=getattr(result, "retcode", None),
                comment=getattr(result, "comment", ""),
                request=request,
                raw=result._asdict() if hasattr(result, "_asdict") else {},
            )
        except Exception as exc:
            logger.error("cancel_order failed for ticket %s: %s", ticket, exc)
            return MT5OrderResult(success=False, ticket=ticket, retcode=-1, comment=str(exc))

    def buy(self, volume: float | None = None, price: float | None = None, sl: float | None = None, tp: float | None = None, comment: str = "GoldTrade AI") -> MT5OrderResult:
        return self._send("buy", volume or self.volume, price=price, sl=sl, tp=tp, comment=comment)

    def sell(self, volume: float | None = None, price: float | None = None, sl: float | None = None, tp: float | None = None, comment: str = "GoldTrade AI") -> MT5OrderResult:
        return self._send("sell", volume or self.volume, price=price, sl=sl, tp=tp, comment=comment)

    def close(self, ticket: int) -> MT5OrderResult:
        if self._simulate or mt5 is None:
            self._sim_positions = [position for position in self._sim_positions if position.ticket != ticket]
            return MT5OrderResult(success=True, ticket=ticket, retcode=0, comment="simulated-close")
        positions = mt5.positions_get(ticket=ticket)
        if not positions:
            raise MT5BrokerError(f"Position ticket {ticket} not found.")
        position = positions[0]
        opposite = mt5.ORDER_TYPE_SELL if position.type == mt5.POSITION_TYPE_BUY else mt5.ORDER_TYPE_BUY
        tick = self._symbol_tick()
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": position.symbol,
            "position": ticket,
            "volume": position.volume,
            "type": opposite,
            "price": tick.bid if opposite == mt5.ORDER_TYPE_SELL else tick.ask,
            "deviation": 20,
            "magic": self.magic,
            "comment": "GoldTrade AI close",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": getattr(mt5, "ORDER_FILLING_FOK", 0),
        }
        result = mt5.order_send(request)
        if result is None:
            raise MT5BrokerError(f"Close request returned no result for ticket {ticket}.")
        return MT5OrderResult(
            success=bool(result.retcode == mt5.TRADE_RETCODE_DONE),
            ticket=getattr(result, "order", ticket),
            retcode=getattr(result, "retcode", None),
            comment=getattr(result, "comment", ""),
            request=request,
            raw=result._asdict() if hasattr(result, "_asdict") else {},
        )
