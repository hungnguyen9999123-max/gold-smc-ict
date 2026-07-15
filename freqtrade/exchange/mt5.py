"""Pseudo exchange bridge for MetaTrader 5.

Delegates to :class:`goldtrade.brokers.mt5.broker.MT5Broker` for all
real MT5 operations.  The DummyCCXT adapter satisfies the CCXT interface
expected by :class:`freqtrade.exchange.Exchange` without requiring a live
CCXT-supported exchange.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

import pandas as pd
from ccxt import TICK_SIZE

from freqtrade.constants import Config
from freqtrade.data.converter import ohlcv_to_dataframe
from freqtrade.enums import CandleType, MarginMode, RunMode, TradingMode
from freqtrade.exchange import Exchange
from freqtrade.exchange.exchange_types import FtHas
from freqtrade.exchange.exchange_utils_timeframe import timeframe_to_minutes

from goldtrade.brokers.mt5.broker import MT5Broker, MT5BrokerError

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _to_int(value: Any | None) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except Exception:
        return None


# Freqtrade timeframe name -> MT5 timeframe constant (populated lazily)
# Keys are minutes so we avoid importing MetaTrader5 at module load time.
_MINUTES_TO_MT5_TF: dict[int, Any] = {
    1: None,    # mt5.TIMEFRAME_M1
    5: None,    # mt5.TIMEFRAME_M5
    15: None,   # mt5.TIMEFRAME_M15
    30: None,   # mt5.TIMEFRAME_M30
    60: None,   # mt5.TIMEFRAME_H1
    240: None,  # mt5.TIMEFRAME_H4
    1440: None, # mt5.TIMEFRAME_D1
}


def _mt5_timeframe(timeframe: str) -> Any | None:
    """Return the MT5 timeframe constant for *timeframe* (e.g. '5m').
    Returns None if MetaTrader5 is unavailable.
    """
    try:
        import MetaTrader5 as mt5  # type: ignore
        tf_map = {
            1:    mt5.TIMEFRAME_M1,
            5:    mt5.TIMEFRAME_M5,
            15:   mt5.TIMEFRAME_M15,
            30:   mt5.TIMEFRAME_M30,
            60:   mt5.TIMEFRAME_H1,
            240:  mt5.TIMEFRAME_H4,
            1440: mt5.TIMEFRAME_D1,
        }
        minutes = timeframe_to_minutes(timeframe)
        return tf_map.get(minutes, mt5.TIMEFRAME_M5)
    except Exception:
        return None


def normalize_mt5_symbol(ft_pair: str) -> str:
    mapping = {
        "XAU/USD": "GOLD",
        "XAUUSD": "GOLD",
        "GOLD": "GOLD",
        "GOLD/USD": "GOLD",
        "GOLD/USDT": "GOLD",
        "GOLDUSD": "GOLD",
        "GOLDUSDT": "GOLD",
    }

    return mapping.get(ft_pair, ft_pair.replace("/", ""))


def from_mt5_symbol(mt5_sym: str) -> str:
    """Convert an MT5 symbol ('XAUUSD') to Freqtrade format ('XAU/USD').

    Only handles the gold case robustly; for generic pairs it inserts a /
    after the first 3 characters.
    """
    known = {
    "GOLD": "GOLD",
    "XAUUSD": "GOLD",
    "XAGUSD": "SILVER",
    "XPTUSD": "XPT/USD",
    "XPDUSD": "XPD/USD",
}
    if mt5_sym in known:
        return known[mt5_sym]
    # Heuristic: base=3 chars, quote=rest
    if len(mt5_sym) >= 6:
        return f"{mt5_sym[:3]}/{mt5_sym[3:]}"
    return mt5_sym


# ---------------------------------------------------------------------------
# DummyCCXT – satisfies the ccxt.Exchange interface used by Exchange base
# ---------------------------------------------------------------------------

class DummyCCXT:
    """Minimal shim that satisfies the attributes Exchange.__init__ reads
    from self._api and self._api_async before any real call is made."""

    def __init__(self, broker: MT5Broker | None = None, symbol: str | None = None) -> None:
        self._broker = broker
        self._symbol = symbol

        # ------------------------------------------------------------------
        # Attributes read directly by Exchange.__init__ / exchange_has /
        # features methods
        # ------------------------------------------------------------------
        self.name = "MetaTrader 5"
        self.id = "mt5"
        self.alias = False
        self.precisionMode = TICK_SIZE

        self.timeframes: dict[str, str] = {
            "1m": "1m",
            "5m": "5m",
            "15m": "15m",
            "1h": "1h",
            "4h": "4h",
            "1d": "1d",
        }
        self.options: dict[str, Any] = {"timeframes": self.timeframes}

        # Used by Exchange.exchange_has()
        self.has: dict[str, bool] = {
            "fetchTickers": True,
            "fetchTicker": True,
            "fetchOHLCV": True,
            "fetchBalance": True,
            "createOrder": True,
            "cancelOrder": True,
            "fetchOrder": True,
            "fetchOpenOrders": True,
            "fetchClosedOrders": True,
            "fetchPositions": True,
            "watchOHLCV": False,
        }

        # Used by Exchange.features() -> ohlcv_candle_limit()
        self.features: dict[str, Any] = {
            "spot": {"fetchOHLCV": {"limit": 1000}},
            "futures": {"fetchOHLCV": {"limit": 1000}},
        }

        self.markets: dict[str, Any] = {}
        self.session = None

    # ------------------------------------------------------------------
    # Interface stubs
    # ------------------------------------------------------------------

    def enable_demo_trading(self, enable: bool) -> None:
        pass

    async def close(self) -> None:
        pass

    def set_markets_from_exchange(self, exch: Any) -> None:
        if exch is not None and getattr(exch, "markets", None) is not None:
            self.markets = dict(exch.markets)

    async def load_markets(self, reload: bool = False, params: dict | None = None) -> dict[str, Any]:
        """Return the pre-seeded market dict and satisfy the ccxt-like API."""
        return self.markets

    def load_markets_sync(self, reload: bool = False, params: dict | None = None) -> dict[str, Any]:
        """Synchronous variant used by some callers."""
        return self.markets

    async def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str = "1m",
        since: int | None = None,
        limit: int | None = None,
        params: dict | None = None,
    ) -> list[list[float]]:
        """Return OHLCV bars from MT5 copy_rates_from_pos, or synthetic data
        when running in simulate mode."""
        await asyncio.sleep(0)  # yield to event loop

        if self._broker is None or self._symbol is None:
            logger.debug("DummyCCXT.fetch_ohlcv: broker/symbol not set, returning []")
            return []

        limit = limit or 1000
        mt5_sym = to_mt5_symbol(symbol) if "/" in symbol else symbol

        if self._broker._simulate:
            # Produce `limit` synthetic candles spaced by timeframe minutes.
            minutes = timeframe_to_minutes(timeframe)
            interval_ms = minutes * 60 * 1000
            now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
            # Align to the nearest completed bar
            latest_bar_ms = (now_ms // interval_ms) * interval_ms
            candles = [
                [
                    latest_bar_ms - (limit - 1 - i) * interval_ms,
                    2000.0, 2001.0, 1999.0, 2000.5, 100.0,
                ]
                for i in range(limit)
            ]
            logger.debug(
                "DummyCCXT.fetch_ohlcv [simulate]: %s bars for %s/%s",
                len(candles), mt5_sym, timeframe,
            )
            return candles

        try:
            import MetaTrader5 as mt5  # type: ignore

            mt5_tf = _mt5_timeframe(timeframe)

            if mt5_tf is None:
                logger.warning(
                    "fetch_ohlcv: invalid timeframe %s",
                    timeframe
                )
                return []

            rates = mt5.copy_rates_from_pos(
                mt5_sym,
                mt5_tf,
                0,
                limit
            )

            if rates is None or len(rates) == 0:
                logger.warning(
                    "fetch_ohlcv: no data for %s",
                    mt5_sym
                )
                return []

            result = [
                [
                    float(r[0]) * 1000,
                    float(r[1]),
                    float(r[2]),
                    float(r[3]),
                    float(r[4]),
                    float(r[5]),
                ]
                for r in rates
            ]

            return result

        except Exception as exc:
            logger.warning(
                "MT5 fetch_ohlcv failed: %s",
                exc
            )
            return []
        

            result = [
                [
                    float(r[0]) * 1000,  # time -> ms
                    float(r[1]),          # open
                    float(r[2]),          # high
                    float(r[3]),          # low
                    float(r[4]),          # close
                    float(r[5]),          # tick_volume
                ]
                for r in rates
            ]
            logger.debug(
                "fetch_ohlcv: fetched %d bars for %s/%s", len(result), mt5_sym, timeframe
            )
            return result
        except Exception as exc:
            logger.warning("MT5 fetch_ohlcv failed: %s", exc)
            return []


# ---------------------------------------------------------------------------
# Mt5 Exchange adapter
# ---------------------------------------------------------------------------

class Mt5(Exchange):
    """Freqtrade Exchange adapter for MetaTrader 5.

    Inherits the full Exchange base so the Freqtrade engine can drive it
    like any other exchange.  The CCXT layer is replaced by DummyCCXT and
    MT5Broker handles real connectivity.
    """

    id = "mt5"
    name = "MetaTrader 5"
    alias = False

    # ------------------------------------------------------------------
    # Feature flags – must be set before Exchange.__init__ calls
    # build_ft_has().
    # ------------------------------------------------------------------
    _ft_has: FtHas = {
        "stoploss_on_exchange": False,
        "stop_price_param": "stopPrice",
        "stop_price_prop": "stopPrice",
        "stoploss_order_types": {},
        "stoploss_blocks_assets": False,
        "order_time_in_force": ["GTC", "FOK", "IOC"],
        "trades_pagination": "id",
        "trades_pagination_arg": "fromId",
        "trades_has_history": False,
        "fetch_orders_limit_minutes": None,
        "l2_limit_range": None,
        "ws_enabled": False,
        "has_delisting": False,
        "supports_demo_trading": False,
        "always_require_api_keys": False,
        # Provide a sensible candle limit so ohlcv_candle_limit() works
        # without falling through to the ccxt features dict.
        "ohlcv_candle_limit": 1000,
    }

    _supported_trading_mode_margin_pairs = [(TradingMode.SPOT, MarginMode.NONE)]

    def __init__(
        self,
        config: Config,
        *,
        exchange_config: dict[str, Any] | None = None,
        validate: bool = True,
        load_leverage_tiers: bool = False,
    ) -> None:
        exchange_config = exchange_config or config.get("exchange", {})
        goldtrade_config: dict[str, Any] = config.get("goldtrade", {})
        # Accept both the dedicated ``goldtrade`` section and the MT5 fields
        # commonly kept in Freqtrade's ``exchange`` block.  This keeps
        # existing GoldTrade configurations live-capable instead of silently
        # falling back to in-process simulation.
        broker_config = {**exchange_config, **goldtrade_config}

        # Build broker *before* calling super().__init__ so that _init_ccxt
        # can pass it to DummyCCXT.
        self._pair: str = exchange_config.get(
            "pair_whitelist",
            [broker_config.get("pair", "GOLD")],
        )[0]
        self._symbol: str = broker_config.get("symbol", "GOLD")
        # Backtesting must remain isolated from the terminal and reproducible;
        # dry/live modes honour the configured broker simulation setting.
        simulate = (
            True
            if config.get("runmode") == RunMode.BACKTEST
            else bool(broker_config.get("simulate", True))
        )
        self._broker = MT5Broker(
            account_name=broker_config.get("account_name", exchange_config.get("name", "mt5")),
            login=_to_int(exchange_config.get("login")),
            password=exchange_config.get("password"),
            server=exchange_config.get("server"),
            path=exchange_config.get("path"),
            symbol=self._symbol,
            volume=float(broker_config.get("lot", broker_config.get("volume", 0.01))),
            simulate=simulate,
        )

        # Pre-seed markets so get_markets() works even when validate=False.
        # reload_markets() will overwrite this with enriched data in normal runs.
        self._markets: dict[str, Any] = {
            self._pair: {
                "id": self._symbol,
                "symbol": self._pair,
                "base": self._pair.split("/")[0] if "/" in self._pair else self._pair[:3],
                "quote": self._pair.split("/")[1] if "/" in self._pair else self._pair[3:],
                "active": True,
                "spot": True,
                "margin": False,
                "swap": False,
                "future": False,
                "precision": {"price": 0.01, "amount": 0.01},
                "limits": {
                    "price": {"min": 0.01, "max": None},
                    "amount": {"min": 0.01, "max": None},
                    "cost": {"min": 0.0001, "max": None},
                },
                "maker": 0.0,
                "taker": 0.0,
                "contractSize": 1.0,
                "spread": 0.0,
                "info": {},
            }
        }
        fallback_markets = dict(self._markets)

        # Delegate to Exchange.__init__ which calls _init_ccxt, reload_markets,
        # validate_config, etc.
        super().__init__(
            config,
            exchange_config=exchange_config,
            validate=validate,
            load_leverage_tiers=load_leverage_tiers,
        )

        # Utility commands such as ``download-data`` and ``list-markets``
        # intentionally resolve exchanges with ``validate=False``.  In that
        # path Exchange.__init__ does not call reload_markets() and resets the
        # pre-seeded map, so the configured MT5 instrument was reported as
        # unavailable.  Retain the static map and expose it through the CCXT
        # shim until a later reload enriches it from the terminal.
        if not self._markets:
            self._markets = fallback_markets
            if hasattr(self, "_api") and self._api is not None:
                self._api.markets = self._markets

    # ------------------------------------------------------------------
    # CCXT bridge
    # ------------------------------------------------------------------

    def _init_ccxt(
        self,
        exchange_config: dict[str, Any],
        sync: bool,
        ccxt_kwargs: dict[str, Any],
    ) -> DummyCCXT:  # type: ignore[override]
        """Return a DummyCCXT instead of a real ccxt exchange object."""
        return DummyCCXT(
            broker=getattr(self, "_broker", None),
            symbol=getattr(self, "_symbol", None),
        )

    # ------------------------------------------------------------------
    # Startup validation stubs – Exchange.validate_config() calls these.
    # We allow everything; real validation is skipped because MT5 doesn't
    # follow CCXT market/timeframe conventions.
    # ------------------------------------------------------------------

    def validate_config(self, config: Config) -> None:  # type: ignore[override]
        """Accept any config without raising; MT5 has no notion of CCXT markets."""
        pass

    def validate_timeframes(self, timeframe: str | None) -> None:  # type: ignore[override]
        """MT5 supports all standard timeframes – no validation needed."""
        pass

    def get_pair_quote_currency(self, pair: str) -> str:
        """Treat MT5 gold pairs as USD-settled instruments."""
        if not pair:
            return "USD"
        if "/" in pair:
            return pair.split("/", 1)[1].upper()
        if pair.upper().startswith("XAU"):
            return "USD"
        return "USD"

    def get_pair_base_currency(self, pair: str) -> str:
        """Return the base currency for an MT5 pair, preserving GOLD/USD style."""
        if not pair:
            return "GOLD"
        if "/" in pair:
            return pair.split("/", 1)[0].upper()
        if pair.upper().startswith("XAU"):
            return "XAU"
        return pair.upper()

    def validate_ordertypes(self, order_types: dict) -> None:  # type: ignore[override]
        pass

    def validate_order_time_in_force(self, order_time_in_force: dict) -> None:  # type: ignore[override]
        pass

    def validate_pricing(self, pricing: dict) -> None:  # type: ignore[override]
        pass

    def validate_orderflow(self, exchange_config: dict) -> None:  # type: ignore[override]
        pass

    def validate_demo_trading(self, exchange_config: dict) -> None:  # type: ignore[override]
        pass

    def validate_freqai(self, config: Config) -> None:  # type: ignore[override]
        pass

    def validate_required_startup_candles(
        self, startup_candles: int, timeframe: str
    ) -> int:  # type: ignore[override]
        if startup_candles > 0:
            logger.info(
                "MT5: startup_candle_count=%s for timeframe=%s", startup_candles, timeframe
            )
        return startup_candles

    def ft_additional_exchange_init(self) -> None:
        """No extra CCXT-level init required for MT5."""
        pass

    # ------------------------------------------------------------------
    # Market management
    # ------------------------------------------------------------------

    def reload_markets(  # type: ignore[override]
        self,
        force: bool = False,
        *,
        load_leverage_tiers: bool = True,
    ) -> None:
        """Connect broker and populate self._markets with live symbol_info data."""
        self._broker.connect()
        # The broker may resolve a provider-specific terminal alias (for
        # example XM's GOLD for logical XAUUSD) during connection.
        self._symbol = self._broker.symbol

        # Build market dict - enriched from MT5 when not simulating
        market = self._build_market_from_symbol_info(self._pair, self._symbol)
        self._markets = {self._pair: market}

        # Exchange.markets is a property backed by self._api.markets; patch it
        # so the inherited property getter returns our dict.
        if hasattr(self, "_api") and self._api is not None:
            self._api.markets = self._markets

        self._leverage_tiers: dict[str, list] = {}
        logger.info(
            "MT5 markets reloaded. pair=%s symbol=%s simulate=%s",
            self._pair, self._symbol, self._broker._simulate,
        )

    def market_is_tradable(self, market: dict[str, Any]) -> bool:  # type: ignore[override]
        """Every market in our static set is tradable."""
        return market.get("active", True) is not False

    def market_is_active(self, market: dict[str, Any]) -> bool:
        return market.get("active", True) is not False

    # ------------------------------------------------------------------
    # Symbol mapping helpers (public API)
    # ------------------------------------------------------------------

    def to_mt5_symbol(self, ft_pair: str) -> str:
        """Convert Freqtrade pair to MT5 symbol."""
        if ft_pair == self._pair:
            return self._symbol

        return normalize_mt5_symbol(ft_pair)

    def from_mt5_symbol(self, mt5_sym: str) -> str:
        """Convert 'XAUUSD' -> 'XAU/USD'."""
        if mt5_sym == self._symbol:
            return self._pair
        return from_mt5_symbol(mt5_sym)

    # ------------------------------------------------------------------
    # Market management
    # ------------------------------------------------------------------

    def _build_market_from_symbol_info(self, pair: str, mt5_sym: str) -> dict[str, Any]:
        """Attempt to enrich market data from mt5.symbol_info(). Falls back
        to sensible defaults when running in simulate mode or if MT5 is
        unavailable."""
        precision_price = 0.01
        precision_amount = 0.01
        min_amount = 0.01
        contract_size = 1.0
        volume_step = 0.01
        spread = 0.0

        if not self._broker._simulate:
            try:
                import MetaTrader5 as mt5  # type: ignore

                info = mt5.symbol_info(mt5_sym)
                if info is not None:
                    digits = getattr(info, "digits", 2)
                    precision_price = 10 ** (-digits)
                    vol_min = float(getattr(info, "volume_min", 0.01))
                    vol_step = float(getattr(info, "volume_step", 0.01))
                    min_amount = vol_min
                    volume_step = vol_step
                    precision_amount = vol_step
                    contract_size = float(getattr(info, "trade_contract_size", 1.0))
                    spread = float(getattr(info, "spread", 0)) * precision_price
                    logger.debug(
                        "get_markets: enriched %s from symbol_info (digits=%d, vol_min=%.2f)",
                        mt5_sym, digits, vol_min,
                    )
                else:
                    logger.warning("get_markets: mt5.symbol_info('%s') returned None", mt5_sym)
            except Exception as exc:
                logger.warning("get_markets: symbol_info failed for %s: %s", mt5_sym, exc)

        return {
            "id": mt5_sym,
            "symbol": pair,
            "base": pair.split("/")[0] if "/" in pair else pair[:3],
            "quote": pair.split("/")[1] if "/" in pair else pair[3:],
            "active": True,
            "spot": True,
            "margin": False,
            "swap": False,
            "future": False,
            "precision": {
                "price": precision_price,
                "amount": precision_amount,
            },
            "limits": {
                "price": {"min": precision_price, "max": None},
                "amount": {"min": min_amount, "max": None},
                "cost": {"min": min_amount * precision_price, "max": None},
            },
            "maker": 0.0,
            "taker": 0.0,
            "contractSize": contract_size,
            "spread": spread,
            "info": {},
        }

    def get_markets(  # type: ignore[override]
        self,
        base_currencies: list[str] | None = None,
        quote_currencies: list[str] | None = None,
        spot_only: bool = False,
        margin_only: bool = False,
        futures_only: bool = False,
        tradable_only: bool = True,
        active_only: bool = False,
    ) -> dict[str, dict[str, Any]]:
        """Return the MT5 market dictionary, optionally filtered.
        The market data is enriched from mt5.symbol_info() when available."""
        markets = dict(self._markets)
        if base_currencies:
            markets = {k: v for k, v in markets.items() if v.get("base") in base_currencies}
        if quote_currencies:
            markets = {k: v for k, v in markets.items() if v.get("quote") in quote_currencies}
        if active_only:
            markets = {k: v for k, v in markets.items() if v.get("active", True)}
        logger.debug("get_markets: returning %d markets", len(markets))
        return markets

    # ------------------------------------------------------------------
    # Pricing helpers
    # ------------------------------------------------------------------

    def get_fee(  # type: ignore[override]
        self,
        symbol: str,
        order_type: str = "",
        side: str = "",
        amount: float = 1,
        price: float = 1,
        taker_or_maker: str = "maker",
    ) -> float:
        return 0.0

    def price_to_precision(  # type: ignore[override]
        self, pair: str, price: float, *, rounding_mode: int = 1
    ) -> float:
        return round(price, 2)

    def amount_to_precision(self, pair: str, amount: float) -> float:  # type: ignore[override]
        return round(amount, 2)

    # ------------------------------------------------------------------
    # Ticker / rate
    # ------------------------------------------------------------------

    def get_tickers(  # type: ignore[override]
        self,
        symbols: list[str] | None = None,
        *,
        cached: bool = False,
        market_type: TradingMode | None = None,
    ) -> dict[str, Any]:
        """Return a ticker dict keyed by Freqtrade pair symbol.
        Uses mt5.symbol_info_tick() in live mode; returns synthetic data
        when simulate=True."""
        now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
        now_iso = datetime.now(tz=UTC).isoformat()

        if self._broker._simulate:
            ticker: dict[str, Any] = {
                "symbol": self._pair,
                "timestamp": now_ms,
                "datetime": now_iso,
                "bid": 2000.0,
                "ask": 2000.5,
                "last": 2000.25,
                "high": 2001.0,
                "low": 1999.0,
                "open": 2000.0,
                "close": 2000.25,
                "quoteVolume": 1_000_000.0,
                "baseVolume": 1_000_000.0,
                "percentage": 0.0,
            }
            logger.debug("get_tickers [simulate]: %s", ticker)
            return {self._pair: ticker}

        try:
            import MetaTrader5 as mt5  # type: ignore

            tick = mt5.symbol_info_tick(self._symbol)
            if tick is None:
                logger.warning("get_tickers: symbol_info_tick('%s') returned None", self._symbol)
                return {}

            # Also grab day stats from symbol_info for high/low/open
            info = mt5.symbol_info(self._symbol)
            high = float(getattr(info, "session_price_settlement", 0.0) or 0.0)
            low = high
            open_price = float(getattr(tick, "last", 0.0))
            if info is not None:
                # Use trade_tick_value as a proxy when session H/L not available
                high = max(
                    float(getattr(info, "session_high", 0.0) or 0.0),
                    float(getattr(tick, "ask", 0.0)),
                )
                low = min(
                    float(getattr(info, "session_low", 0.0) or 0.0) or high,
                    float(getattr(tick, "bid", 0.0)),
                )

            bid = float(getattr(tick, "bid", 0.0))
            ask = float(getattr(tick, "ask", 0.0))
            last = float(getattr(tick, "last", 0.0)) or (bid + ask) / 2
            vol = float(getattr(tick, "volume", 0.0) or 1_000_000.0)

            ticker = {
                "symbol": self._pair,
                "timestamp": now_ms,
                "datetime": now_iso,
                "bid": bid,
                "ask": ask,
                "last": last,
                "high": high,
                "low": low,
                "open": open_price,
                "close": last,
                "quoteVolume": vol,
                "baseVolume": vol,
                "percentage": 0.0,
            }
            logger.debug(
                "get_tickers: %s bid=%.2f ask=%.2f last=%.2f",
                self._pair, bid, ask, last,
            )
            return {self._pair: ticker}
        except Exception as exc:
            logger.warning("get_tickers failed: %s", exc)
            return {}

    def get_rate(  # type: ignore[override]
        self,
        pair: str,
        refresh: bool,
        side: str,
        is_short: bool,
        order_book: Any | None = None,
        ticker: Any | None = None,
    ) -> float:
        """Return the current bid (for sells/shorts) or ask (for buys) price."""
        if self._broker._simulate:
            # Simulated spread: bid=2000.0, ask=2000.5
            rate = 2000.0 if side in ("sell", "bid") or is_short else 2000.5
            logger.debug("get_rate [simulate]: pair=%s side=%s -> %.2f", pair, side, rate)
            return rate

        try:
            import MetaTrader5 as mt5  # type: ignore

            tick = mt5.symbol_info_tick(self._symbol)
            if tick is None:
                logger.warning("get_rate: symbol_info_tick returned None, defaulting to 0.0")
                return 0.0
            rate = float(tick.bid if side in ("sell", "bid") or is_short else tick.ask)
            logger.debug("get_rate: pair=%s side=%s -> %.5f", pair, side, rate)
            return rate
        except Exception as exc:
            logger.warning("get_rate failed: %s", exc)
            return 0.0

    # ------------------------------------------------------------------
    # Balance / account info
    # ------------------------------------------------------------------

    def get_balances(  # type: ignore[override]
        self, params: dict | None = None
    ) -> dict[str, Any]:
        """Return account balances in a CCXT-compatible dict.

        Supports simulate, demo, and real MT5 accounts.
        All three share the same mt5.account_info() API; the only
        difference is the ``is_demo`` field in the broker's account_info.
        """
        try:
            info = self._broker.get_account_info()
        except Exception as exc:
            logger.error("get_balances: get_account_info failed: %s", exc)
            info = {
                "account_name": self._broker.account_name,
                "balance": 0.0,
                "equity": 0.0,
                "free_margin": 0.0,
                "margin": 0.0,
                "profit": 0.0,
                "credit": 0.0,
                "currency": "USD",
                "leverage": 1,
                "is_demo": self._broker._simulate,
            }

        currency = info.get("currency", "USD")
        balance = float(info.get("balance", 0.0))
        equity = float(info.get("equity", 0.0))
        free_margin = float(info.get("free_margin", 0.0))
        margin = float(info.get("margin", 0.0))
        credit = float(info.get("credit", 0.0))
        profit = float(info.get("profit", 0.0))
        is_demo = bool(info.get("is_demo", self._broker._simulate))

        logger.debug(
            "get_balances: %s balance=%.2f equity=%.2f free_margin=%.2f is_demo=%s",
            currency, balance, equity, free_margin, is_demo,
        )

        return {
            "info": info,
            "account_info": info,
            "is_demo": is_demo,
            currency: {
                "free": free_margin,
                "used": margin,
                "total": equity,
                "balance": balance,
                "equity": equity,
                "credit": credit,
                "profit": profit,
            },
        }

    # ------------------------------------------------------------------
    # Positions
    # ------------------------------------------------------------------

    @staticmethod
    def _position_to_ft(pos: dict[str, Any], pair: str) -> dict[str, Any]:
        """Translate a broker position dict to the Freqtrade position shape."""
        side = pos.get("side", "buy")
        volume = float(pos.get("volume", 0.0))
        price_open = float(pos.get("price_open", 0.0))
        price_current = float(pos.get("price_current", price_open))
        profit = float(pos.get("profit", 0.0))

        return {
            "id": str(pos.get("ticket", 0)),
            "symbol": pair,
            "contracts": volume,
            "contractSize": 1.0,
            "entryPrice": price_open,
            "markPrice": price_current,
            "notional": price_current * volume,
            "leverage": 1.0,
            "unrealizedPnl": profit,
            "realizedPnl": 0.0,
            "side": side,
            "percentage": (
                ((price_current - price_open) / price_open * 100)
                if price_open > 0 else 0.0
            ),
            "marginType": "isolated",
            "collateral": 0.0,
            "maintenanceMarginPercentage": 0.0,
            "liquidationPrice": None,
            "sl": pos.get("sl", 0.0),
            "tp": pos.get("tp", 0.0),
            "info": pos.get("info", pos),
        }

    def fetch_positions(  # type: ignore[override]
        self,
        symbols: list[str] | None = None,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Return open positions from MT5, converted to Freqtrade format.

        Supports simulate, demo, and real MT5 accounts.

        :param symbols: List of Freqtrade pair symbols to filter by.
                        If None, returns positions for the configured symbol.
        :param params:  Unused (kept for interface compatibility).
        """
        # Resolve which MT5 symbols to query
        if symbols:
            mt5_symbols = [self.to_mt5_symbol(s) for s in symbols]
        else:
            mt5_symbols = [self._symbol]

        result = []
        for mt5_sym in mt5_symbols:
            ft_pair = self.from_mt5_symbol(mt5_sym)
            raw = self._broker.fetch_positions(mt5_sym)
            for pos in raw:
                result.append(self._position_to_ft(pos, ft_pair))

        logger.info(
            "fetch_positions: %d positions for symbols=%s simulate=%s",
            len(result), mt5_symbols, self._broker._simulate,
        )
        return result

    def get_positions(self) -> list[dict[str, Any]]:  # type: ignore[override]
        """Return open positions for the configured pair."""
        return self.fetch_positions()

    # ------------------------------------------------------------------
    # Pricing helpers
    # ------------------------------------------------------------------

    def get_fee(  # type: ignore[override]
        self,
        symbol: str,
        order_type: str = "",
        side: str = "",
        amount: float = 1,
        price: float = 1,
        taker_or_maker: str = "maker",
    ) -> float:
        """Return the effective fee rate for MT5.

        MT5 brokers typically charge via spread, not explicit fees.
        In simulate mode returns 0.0.  In live mode we compute the
        spread-based cost from mt5.symbol_info() if available.
        """
        if self._broker._simulate:
            logger.debug("get_fee [simulate]: returning 0.0")
            return 0.0

        try:
            import MetaTrader5 as mt5  # type: ignore

            info = mt5.symbol_info(self.to_mt5_symbol(symbol))
            if info is None:
                return 0.0
            digits = getattr(info, "digits", 2)
            spread = float(getattr(info, "spread", 0))
            pip_value = 10 ** (-digits)
            spread_cost = spread * pip_value
            # Convert spread cost to rate (fraction of price)
            fee_rate = spread_cost / price if price > 0 else 0.0
            logger.debug(
                "get_fee: symbol=%s spread=%d pip=%.5f fee_rate=%.6f",
                symbol, int(spread), pip_value, fee_rate,
            )
            return fee_rate
        except Exception as exc:
            logger.warning("get_fee failed: %s", exc)
            return 0.0

    def price_to_precision(  # type: ignore[override]
        self, pair: str, price: float, *, rounding_mode: int = 1
    ) -> float:
        """Round price to the precision of the configured symbol."""
        market = self._markets.get(pair, {})
        digits = -1  # fallback: 2 decimal places
        prec = market.get("precision", {}).get("price", 0.01)
        if prec and prec > 0:
            import math
            digits = max(0, -int(math.floor(math.log10(prec))))
        return round(price, max(0, digits))

    def amount_to_precision(self, pair: str, amount: float) -> float:  # type: ignore[override]
        """Round lot size to the volume_step of the configured symbol."""
        market = self._markets.get(pair, {})
        prec = market.get("precision", {}).get("amount", 0.01)
        if prec and prec > 0:
            import math
            digits = max(0, -int(math.floor(math.log10(prec))))
            return round(amount, digits)
        return round(amount, 2)



    # ------------------------------------------------------------------
    # Order execution  (BUY / SELL / CLOSE / CANCEL / STOPLOSS)
    # ------------------------------------------------------------------

    @staticmethod
    def _order_dict(
        order_id: str | int,
        pair: str,
        ordertype: str,
        side: str,
        amount: float,
        price: float | None,
        status: str,
        sl: float | None = None,
        tp: float | None = None,
        raw: dict | None = None,
    ) -> dict[str, Any]:
        """Build a standardised Freqtrade order dict."""
        now = datetime.now(tz=UTC)
        return {
            "id": str(order_id),
            "clientOrderId": str(order_id),
            "symbol": pair,
            "type": ordertype,
            "side": side,
            "price": price,
            "amount": amount,
            "cost": (price or 0.0) * amount,
            "average": price,
            "filled": amount if status == "closed" else 0.0,
            "remaining": 0.0 if status == "closed" else amount,
            "status": status,
            "fee": {"cost": 0.0, "currency": "USD"},
            "trades": [],
            "stopLossPrice": sl,
            "takeProfitPrice": tp,
            "datetime": now.isoformat(),
            "timestamp": int(now.timestamp() * 1000),
            "lastTradeTimestamp": int(now.timestamp() * 1000),
            "info": raw or {},
        }

    def create_order(  # type: ignore[override]
        self,
        *,
        pair: str,
        ordertype: str,
        side: str,
        amount: float,
        rate: float,
        leverage: float,
        time_in_force: str = "GTC",
        reduceOnly: bool = False,
        initial_order: bool = True,
    ) -> dict[str, Any]:
        """Place a market or limit BUY/SELL order on MT5.

        In *dry_run* mode the order is synthetic (handled by Exchange base's
        dry-run open-order dict).  In simulate mode the MT5Broker creates an
        in-memory position.  In live mode it calls mt5.order_send().
        """
        sl: float | None = None
        tp: float | None = None

        logger.info(
            "create_order: %s %s %s amount=%.4f rate=%.5f leverage=%.1f",
            ordertype, side, pair, amount, rate, leverage,
        )

        if self._config.get("dry_run"):
            # Exchange base class manages dry-run orders internally.
            # We still need to return a valid order dict so FreqtradeBot
            # can record the trade.  Delegate to the parent dry-run handler.
            order = super().create_order(
                pair=pair,
                ordertype=ordertype,
                side=side,
                amount=amount,
                rate=rate,
                leverage=leverage,
                time_in_force=time_in_force,
                reduceOnly=reduceOnly,
                initial_order=initial_order,
            )
            logger.debug("create_order [dry_run]: %s", order)
            return order

        fn = self._broker.buy if side == "buy" else self._broker.sell
        result = fn(volume=amount, price=rate, sl=sl, tp=tp)
        if not result.success:
            from freqtrade.exceptions import ExchangeError
            raise ExchangeError(
                f"MT5 order_send failed: {result.comment} (retcode={result.retcode})"
            )

        order = self._order_dict(
            order_id=result.ticket or "0",
            pair=pair,
            ordertype=ordertype,
            side=side,
            amount=amount,
            price=rate,
            status="closed",  # MT5 market orders fill immediately
            sl=sl,
            tp=tp,
            raw=result.raw,
        )
        logger.info(
            "create_order: filled ticket=%s side=%s amount=%.4f @ %.5f",
            result.ticket, side, amount, rate,
        )
        return order

    def cancel_order(  # type: ignore[override]
        self,
        order_id: str,
        pair: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Cancel a pending limit/stop order by order_id (ticket)."""
        ticket = int(order_id)
        logger.info("cancel_order: ticket=%s pair=%s", ticket, pair)

        result = self._broker.cancel_order(ticket)
        status = "canceled" if result.success else "error"
        if not result.success:
            logger.warning(
                "cancel_order: failed for ticket=%s comment=%s", ticket, result.comment
            )
        return self._order_dict(
            order_id=order_id,
            pair=pair,
            ordertype="limit",
            side="",
            amount=0.0,
            price=None,
            status=status,
        )

    def fetch_order(  # type: ignore[override]
        self,
        order_id: str,
        pair: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Look up a single order by ticket across open and closed orders."""
        ticket = int(order_id)
        logger.debug("fetch_order: ticket=%s pair=%s", ticket, pair)

        mt5_sym = self.to_mt5_symbol(pair)

        # Check open orders first
        for o in self._broker.get_open_orders(mt5_sym):
            if o.get("ticket") == ticket or o.get("order") == ticket:
                return self._order_dict(
                    order_id=order_id, pair=pair, ordertype="limit",
                    side="buy", amount=float(o.get("volume_initial", 0)),
                    price=float(o.get("price_open", 0)),
                    status="open", raw=o,
                )

        # Fall back to history
        for o in self._broker.get_closed_orders(mt5_sym):
            if o.get("ticket") == ticket or o.get("order") == ticket:
                return self._order_dict(
                    order_id=order_id, pair=pair, ordertype="market",
                    side="buy", amount=float(o.get("volume_initial", 0)),
                    price=float(o.get("price_open", 0)),
                    status="closed", raw=o,
                )

        # Unable to find — return a safe default
        logger.warning("fetch_order: ticket=%s not found in open/closed orders", ticket)
        return self._order_dict(
            order_id=order_id, pair=pair, ordertype="market",
            side="", amount=0.0, price=None, status="unknown",
        )

    def get_open_orders(  # type: ignore[override]
        self,
        pair: str,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Return all open (pending) pending orders for *pair*."""
        mt5_sym = self.to_mt5_symbol(pair)
        raw = self._broker.get_open_orders(mt5_sym)
        result = []
        for o in raw:
            ticket = o.get("ticket") or o.get("order")
            result.append(self._order_dict(
                order_id=str(ticket) if ticket is not None else "0",
                pair=pair,
                ordertype="limit",
                side="buy" if o.get("type", 0) in (0, 2) else "sell",
                amount=float(o.get("volume_initial", 0)),
                price=float(o.get("price_open", 0)),
                status="open",
                raw=o,
            ))
        logger.debug("get_open_orders: pair=%s -> %d orders", pair, len(result))
        return result

    def get_closed_orders(  # type: ignore[override]
        self,
        pair: str,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Return historical (filled/cancelled) orders for *pair*."""
        mt5_sym = self.to_mt5_symbol(pair)
        raw = self._broker.get_closed_orders(mt5_sym)
        result = []
        for o in raw:
            ticket = o.get("ticket") or o.get("order")
            result.append(self._order_dict(
                order_id=str(ticket) if ticket is not None else "0",
                pair=pair,
                ordertype="market",
                side="buy" if o.get("type", 0) in (0, 2) else "sell",
                amount=float(o.get("volume_initial", 0)),
                price=float(o.get("price_open", 0) or 0),
                status=o.get("status", "closed"),
                raw=o,
            ))
        logger.debug("get_closed_orders: pair=%s -> %d orders", pair, len(result))
        return result

    def stoploss(  # type: ignore[override]
        self,
        *,
        pair: str,
        amount: float,
        stop_price: float,
        order_types: dict,
        side: str,
        leverage: float,
    ) -> dict[str, Any]:
        """Place a stop-loss order.

        In dry-run mode returns a synthetic open stop order dict.
        In simulate/live mode calls MT5Broker._send() with the stop as the
        requested price — MT5 stops are set as SL on the position, not as
        standalone pending orders, so we record it as a 'stop' order here.
        """
        logger.info(
            "stoploss: pair=%s amount=%.4f stop=%.5f side=%s leverage=%.1f",
            pair, amount, stop_price, side, leverage,
        )

        if self._config.get("dry_run"):
            # Return a synthetic 'open' stop order compatible with Freqtrade
            return self._order_dict(
                order_id=f"dry-sl-{int(datetime.now(tz=UTC).timestamp())}",
                pair=pair,
                ordertype="stop",
                side=side,
                amount=amount,
                price=stop_price,
                status="open",
            )

        # Live / simulate: attach SL via a market order with sl= parameter
        fn = self._broker.sell if side == "sell" else self._broker.buy
        result = fn(volume=amount, price=stop_price, sl=stop_price)

        if not result.success:
            from freqtrade.exceptions import ExchangeError
            raise ExchangeError(
                f"MT5 stoploss order_send failed: {result.comment} (retcode={result.retcode})"
            )

        return self._order_dict(
            order_id=result.ticket or "0",
            pair=pair,
            ordertype="stop",
            side=side,
            amount=amount,
            price=stop_price,
            status="open",
            raw=result.raw,
        )



    # ------------------------------------------------------------------
    # OHLCV / historic data
    # ------------------------------------------------------------------

    def get_historic_ohlcv(  # type: ignore[override]
        self,
        pair: str,
        timeframe: str,
        since_ms: int,
        candle_type: CandleType,
        is_new_pair: bool = False,
        until_ms: int | None = None,
    ) -> pd.DataFrame:
        """Fetch OHLCV bars directly via mt5.copy_rates_from_pos() and return
        a Freqtrade-compatible DataFrame.  Falls back to synthetic candles in
        simulate mode.

        :param pair:         Freqtrade pair symbol (e.g. 'XAU/USD')
        :param timeframe:    Timeframe string (e.g. '5m')
        :param since_ms:     Ignored for MT5 (MT5 counts from current bar)
        :param candle_type:  Candle type (spot only for MT5)
        :param is_new_pair:  Unused
        :param until_ms:     Unused
        :return:             DataFrame with columns: date, open, high, low, close, volume
        """
        mt5_sym = self.to_mt5_symbol(pair)

        logger.warning(
            "DEBUG MT5 SYMBOL: pair=%s | _pair=%s | _symbol=%s | broker_symbol=%s | resolved=%s",
            pair,
            self._pair,
            self._symbol,
            self._broker.symbol,
            mt5_sym,
        )
        limit = self.ohlcv_candle_limit(timeframe, candle_type, since_ms)
        logger.info(
            "get_historic_ohlcv: pair=%s symbol=%s tf=%s limit=%d simulate=%s",
            pair, mt5_sym, timeframe, limit, self._broker._simulate,
        )

        if self._broker._simulate:
            minutes = timeframe_to_minutes(timeframe)
            interval_ms = minutes * 60 * 1000
            now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
            latest = (now_ms // interval_ms) * interval_ms
            raw = [
                [
                    latest - (limit - 1 - i) * interval_ms,
                    2000.0, 2001.0, 1999.0, 2000.5, 100.0,
                ]
                for i in range(limit)
            ]
            logger.debug("get_historic_ohlcv [simulate]: %d bars", len(raw))
        else:
            try:
                if not self._broker.connected:
                    self._broker.connect()

                import MetaTrader5 as mt5  # type: ignore

                mt5_tf = _mt5_timeframe(timeframe)
                if mt5_tf is None:
                    logger.error(
                        "get_historic_ohlcv: unsupported timeframe '%s'", timeframe
                    )
                    return pd.DataFrame(
                        columns=["date", "open", "high", "low", "close", "volume"]
                    )

                rates = mt5.copy_rates_from_pos(mt5_sym, mt5_tf, 0, limit)
                if rates is None or len(rates) == 0:
                    logger.warning(
                        "get_historic_ohlcv: no data from MT5 for %s/%s",
                        mt5_sym, timeframe,
                    )
                    return pd.DataFrame(
                        columns=["date", "open", "high", "low", "close", "volume"]
                    )

                raw = [
                    [
                        float(r[0]) * 1000,
                        float(r[1]),
                        float(r[2]),
                        float(r[3]),
                        float(r[4]),
                        float(r[5]),
                    ]
                    for r in rates
                ]
                logger.info(
                    "get_historic_ohlcv: fetched %d bars for %s/%s",
                    len(raw), mt5_sym, timeframe,
                )
            except Exception as exc:
                logger.error("get_historic_ohlcv failed for %s: %s", pair, exc)
                return pd.DataFrame(
                    columns=["date", "open", "high", "low", "close", "volume"]
                )

        return ohlcv_to_dataframe(
            raw,
            timeframe,
            pair,
            fill_missing=False,
            drop_incomplete=self._ohlcv_partial_candle,
        )

    # ------------------------------------------------------------------
    # Disconnect (called by Exchange.__del__ via close())
    # ------------------------------------------------------------------

    def close(self) -> None:  # type: ignore[override]
        """Clean shutdown: disconnect broker then call base close."""
        try:
            self._broker.disconnect()
        except Exception:
            pass
        super().close()
