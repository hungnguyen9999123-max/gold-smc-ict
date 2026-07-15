"""Pseudo exchange bridge for MetaTrader 5.

The class intentionally keeps the surface area small and stable so the rest of
the Freqtrade engine can be reused with MT5/XAUUSD while the heavy lifting is
delegated to :class:`goldtrade.brokers.mt5.broker.MT5Broker`.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from ccxt import TICK_SIZE

from freqtrade.enums import MarginMode, TradingMode
from goldtrade.brokers.mt5.broker import MT5Broker, MT5BrokerError


logger = logging.getLogger(__name__)


class Mt5:
    id = "mt5"
    name = "MetaTrader 5"
    alias = False
    precisionMode = TICK_SIZE
    precision_mode_price = TICK_SIZE
    _supported_trading_mode_margin_pairs = [(TradingMode.SPOT, MarginMode.NONE)]

    def __init__(
        self,
        config: dict[str, Any],
        *,
        exchange_config: dict[str, Any] | None = None,
        validate: bool = True,
        load_leverage_tiers: bool = False,
    ) -> None:
        exchange_config = exchange_config or config.get("exchange", {})
        goldtrade_config = config.get("goldtrade", {})
        self._config = config
        self._options = {
            "funding_fee_timeframe": "1h",
            "mark_ohlcv_timeframe": "1h",
            "mark_ohlcv_price": "mark",
            "uses_leverage_tiers": False,
        }
        self._pair = exchange_config.get("pair_whitelist", [goldtrade_config.get("pair", "XAU/USD")])[0]
        self._symbol = goldtrade_config.get("symbol", "XAUUSD")
        self._broker = MT5Broker(
            account_name=goldtrade_config.get("account_name", exchange_config.get("name", "mt5")),
            login=_to_int(exchange_config.get("login")),
            password=exchange_config.get("password"),
            server=exchange_config.get("server"),
            path=exchange_config.get("path"),
            symbol=self._symbol,
            volume=float(goldtrade_config.get("lot", 0.01)),
            simulate=bool(goldtrade_config.get("simulate", True)),
        )
        self._markets = {
            self._pair: {
                "id": self._symbol,
                "symbol": self._pair,
                "base": "XAU",
                "quote": "USD",
                "active": True,
                "spot": True,
                "swap": False,
                "future": False,
                "precision": {"price": 0.01, "amount": 0.01},
                "limits": {"price": {"min": 0.01}, "amount": {"min": 0.01}},
                "maker": 0.0,
                "taker": 0.0,
                "contractSize": 1,
            }
        }
        self.markets = self._markets
        self._leverage_tiers: dict[str, list] = {}
        if validate:
            self._broker.connect()

    def disconnect(self) -> None:
        self._broker.disconnect()

    shutdown = disconnect

    def get_option(self, key: str, default: Any | None = None) -> Any | None:
        return self._options.get(key, default)

    def get_markets(
        self,
        base_currencies: list[str] | None = None,
        quote_currencies: list[str] | None = None,
        active_only: bool = True,
    ) -> dict[str, dict[str, Any]]:
        markets = dict(self._markets)
        if base_currencies:
            markets = {k: v for k, v in markets.items() if v.get("base") in base_currencies}
        if quote_currencies:
            markets = {k: v for k, v in markets.items() if v.get("quote") in quote_currencies}
        if active_only:
            markets = {k: v for k, v in markets.items() if v.get("active", True)}
        return markets

    def market_is_active(self, market: dict[str, Any]) -> bool:
        return market.get("active", True) is not False

    def get_fee(self, symbol: str, taker_or_maker: str | None = None) -> float:
        return 0.0

    def validate_required_startup_candles(self, startup_candles: int, timeframe: str) -> None:
        if startup_candles > 0:
            logger.info("MT5 startup candle requirement set to %s candles for %s.", startup_candles, timeframe)

    def get_precision_price(self, pair: str) -> float:
        return self._markets.get(pair, {}).get("precision", {}).get("price", 0.01)

    def price_to_precision(self, pair: str, price: float) -> float:
        return round(price, 2)

    def amount_to_precision(self, pair: str, amount: float) -> float:
        return round(amount, 2)

    def fetch_balance(self) -> dict[str, Any]:
        return self._broker.get_balance()

    def get_balance(self) -> dict[str, Any]:
        return self.fetch_balance()

    def get_positions(self) -> list[dict[str, Any]]:
        return self._broker.get_positions()

    def get_ticker(self, pair: str) -> dict[str, Any]:
        tick = self._broker._symbol_tick()
        return {
            "symbol": pair,
            "timestamp": datetime.now(tz=UTC).timestamp() * 1000,
            "datetime": datetime.now(tz=UTC).isoformat(),
            "bid": float(getattr(tick, "bid", 0.0)),
            "ask": float(getattr(tick, "ask", 0.0)),
            "last": float(getattr(tick, "last", 0.0)),
        }

    def get_rate(self, pair: str, *, side: str | None = None, is_short: bool = False, refresh: bool = True) -> float:
        tick = self._broker._symbol_tick()
        return float(tick.bid if side == "bid" or is_short else tick.ask)

    def create_order(
        self,
        pair: str,
        order_type: str,
        side: str,
        amount: float,
        price: float | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        params = params or {}
        if side == "buy":
            result = self._broker.buy(volume=amount, price=price, sl=params.get("stop_loss"), tp=params.get("take_profit"))
        else:
            result = self._broker.sell(volume=amount, price=price, sl=params.get("stop_loss"), tp=params.get("take_profit"))
        if not result.success:
            raise MT5BrokerError(result.comment or "MT5 order request failed.")
        return {
            "id": result.ticket,
            "symbol": pair,
            "type": order_type,
            "side": side,
            "price": price,
            "amount": amount,
            "filled": amount,
            "remaining": 0.0,
            "status": "closed",
            "datetime": datetime.now(tz=UTC).isoformat(),
            "timestamp": int(datetime.now(tz=UTC).timestamp() * 1000),
            "info": result.raw,
        }

    def cancel_order(self, order_id: str, pair: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"id": order_id, "symbol": pair, "status": "canceled"}

    def close_position(self, ticket: int) -> dict[str, Any]:
        result = self._broker.close(ticket)
        if not result.success:
            raise MT5BrokerError(result.comment or "Unable to close MT5 position.")
        return {"ticket": ticket, "status": "closed", "info": result.raw}

    def close(self, ticket: int | None = None) -> dict[str, Any] | None:
        if ticket is None:
            self.disconnect()
            return None
        return self.close_position(ticket)

    def reload_markets(self, force: bool = False, *, base_currencies: list[str] | None = None, quote_currencies: list[str] | None = None) -> dict[str, dict[str, Any]]:
        return self.get_markets(base_currencies=base_currencies, quote_currencies=quote_currencies, active_only=not force)

    def combine_funding_and_mark(self, funding_rates, mark_rates, futures_funding_rate=None):
        return mark_rates


def _to_int(value: Any | None) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except Exception:
        return None
