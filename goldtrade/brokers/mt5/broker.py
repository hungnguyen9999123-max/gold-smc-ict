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
        symbol: str = "XAUUSD",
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
        self.connected = True
        return True

    def disconnect(self) -> None:
        if self._simulate:
            self.connected = False
            return
        if mt5 is not None:
            mt5.shutdown()
        self.connected = False

    def get_balance(self) -> dict[str, Any]:
        if self._simulate or mt5 is None:
            return {
                "account_name": self.account_name,
                "balance": self._sim_balance,
                "equity": self._sim_equity,
                "free_margin": self._sim_equity,
                "currency": "USD",
                "timestamp": datetime.now(tz=UTC),
            }
        info = mt5.account_info()
        if info is None:
            raise MT5BrokerError(f"Unable to read account balance for {self.account_name}.")
        return {
            "account_name": self.account_name,
            "balance": float(info.balance),
            "equity": float(info.equity),
            "free_margin": float(info.margin_free),
            "currency": getattr(info, "currency", "USD"),
            "timestamp": datetime.now(tz=UTC),
        }

    def get_positions(self) -> list[dict[str, Any]]:
        if self._simulate or mt5 is None:
            return [position.__dict__ for position in self._sim_positions]
        positions = mt5.positions_get(symbol=self.symbol)
        if positions is None:
            return []
        return [position._asdict() for position in positions]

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

