"""Service registry for the dashboard and future runtime integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from goldtrade.account_manager.service import AccountManager
from goldtrade.config import DEFAULT_DB_URL
from goldtrade.engines.risk import RiskEngine, RiskLimits
from goldtrade.persistence.session import create_session_factory
from goldtrade.trade_manager.service import TradeManager


@dataclass(slots=True)
class GoldTradeRuntime:
    session_factory: Any
    account_manager: AccountManager
    trade_manager: TradeManager
    risk_engine: RiskEngine

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> "GoldTradeRuntime":
        db_url = config.get("db_url") or config.get("goldtrade", {}).get("db_url") or DEFAULT_DB_URL
        session_factory = create_session_factory(db_url)
        risk_cfg = config.get("goldtrade", {}).get("risk", {})
        limits = RiskLimits(
            balance=float(risk_cfg.get("balance", 100.0)),
            lot=float(risk_cfg.get("lot", 0.01)),
            daily_loss=float(risk_cfg.get("daily_loss", 5.0)),
            max_drawdown=float(risk_cfg.get("max_drawdown", 0.05)),
            max_trades_per_day=int(risk_cfg.get("max_trades_per_day", 3)),
            consecutive_loss=int(risk_cfg.get("consecutive_loss", 2)),
            rr=float(risk_cfg.get("rr", 2.0)),
        )
        risk_engine = RiskEngine(limits)
        account_manager = AccountManager(session_factory)
        trade_manager = TradeManager(session_factory, risk_engine)
        return cls(
            session_factory=session_factory,
            account_manager=account_manager,
            trade_manager=trade_manager,
            risk_engine=risk_engine,
        )

