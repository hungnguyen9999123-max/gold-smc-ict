"""GoldTrade AI defaults and configuration helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


DEFAULT_DB_URL = "postgresql://postgres:PASSWORD@localhost:5432/goldtrade"
DEFAULT_SYMBOL = "XAUUSD"
DEFAULT_TIMEFRAME = "5m"
DEFAULT_BROKER = "XM"
DEFAULT_PLATFORM = "MetaTrader 5"


@dataclass(slots=True)
class RiskDefaults:
    balance: float = 100.0
    lot: float = 0.01
    daily_loss: float = 5.0
    max_drawdown: float = 0.05
    max_trades_per_day: int = 3
    consecutive_loss: int = 2
    rr: float = 2.0


@dataclass(slots=True)
class GoldTradeDefaults:
    broker: str = DEFAULT_BROKER
    platform: str = DEFAULT_PLATFORM
    symbol: str = DEFAULT_SYMBOL
    timeframe: str = DEFAULT_TIMEFRAME
    db_url: str = DEFAULT_DB_URL
    enabled: bool = True
    accounts: list[dict[str, Any]] = field(default_factory=list)
    risk: RiskDefaults = field(default_factory=RiskDefaults)


def build_goldtrade_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a normalized GoldTrade configuration overlay."""
    config = dict(config or {})
    exchange = config.setdefault("exchange", {})
    exchange.setdefault("name", "mt5")
    exchange.setdefault("pair_whitelist", ["XAU/USD"])
    exchange.setdefault("broker_name", DEFAULT_BROKER)
    exchange.setdefault("platform", DEFAULT_PLATFORM)
    gt = config.setdefault("goldtrade", {})
    gt.setdefault("broker", DEFAULT_BROKER)
    gt.setdefault("platform", DEFAULT_PLATFORM)
    gt.setdefault("symbol", DEFAULT_SYMBOL)
    gt.setdefault("timeframe", DEFAULT_TIMEFRAME)
    gt.setdefault("enabled", True)
    gt.setdefault("accounts", [])
    gt.setdefault(
        "risk",
        {
            "balance": 100.0,
            "lot": 0.01,
            "daily_loss": 5.0,
            "max_drawdown": 0.05,
            "max_trades_per_day": 3,
            "consecutive_loss": 2,
            "rr": 2.0,
        },
    )
    config.setdefault("db_url", DEFAULT_DB_URL)
    config.setdefault("stake_currency", "USD")
    config.setdefault("fiat_display_currency", "USD")
    config.setdefault("timeframe", DEFAULT_TIMEFRAME)
    config.setdefault("pair_whitelist", [DEFAULT_SYMBOL])
    return config
