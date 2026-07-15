"""Signal-to-trade orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from goldtrade.engines.risk import RiskDecision, RiskEngine, RiskState
from goldtrade.persistence.models import DailyStatisticModel, PositionModel, SettingModel, SignalModel
from goldtrade.persistence.session import session_scope


@dataclass(slots=True)
class TradeRequest:
    account_id: int | None
    symbol: str
    side: str
    score: int
    session: str | None
    reason: str | None = None
    metadata: dict[str, Any] | None = None


class TradeManager:
    def __init__(self, session_factory, risk_engine: RiskEngine) -> None:
        self.session_factory = session_factory
        self.risk_engine = risk_engine

    def record_signal(self, request: TradeRequest) -> dict[str, Any]:
        with session_scope(self.session_factory) as session:
            signal = SignalModel(
                account_id=request.account_id,
                symbol=request.symbol,
                direction=request.side,
                score=request.score,
                session=request.session,
                reason=request.reason,
                metadata_json=request.metadata,
                timestamp=datetime.now(tz=UTC),
            )
            session.add(signal)
            session.flush()
            return self._serialize_signal(signal)

    def list_signals(self, limit: int = 100) -> list[dict[str, Any]]:
        with session_scope(self.session_factory) as session:
            stmt = select(SignalModel).order_by(SignalModel.timestamp.desc()).limit(limit)
            return [self._serialize_signal(signal) for signal in session.scalars(stmt).all()]

    def list_positions(self, limit: int = 100) -> list[dict[str, Any]]:
        with session_scope(self.session_factory) as session:
            stmt = select(PositionModel).where(PositionModel.status == "open").limit(limit)
            return [self._serialize_position(position) for position in session.scalars(stmt).all()]

    def statistics(self) -> dict[str, Any]:
        with session_scope(self.session_factory) as session:
            count = session.scalar(select(func.count(DailyStatisticModel.id))) or 0
            profit = session.scalar(select(func.coalesce(func.sum(DailyStatisticModel.daily_profit), 0.0))) or 0.0
            enabled_setting = session.scalar(
                select(SettingModel).where(
                    SettingModel.scope == "global",
                    SettingModel.key == "trading_enabled",
                    SettingModel.account_id.is_(None),
                )
            )
            trading_enabled = True
            if enabled_setting and isinstance(enabled_setting.value, dict):
                trading_enabled = bool(enabled_setting.value.get("enabled", True))
            return {
                "daily_rows": int(count),
                "total_profit": float(profit),
                "trading_enabled": trading_enabled,
                "risk_disabled_reason": self.risk_engine.disabled_reason,
            }

    def is_trading_enabled(self, session=None) -> bool:
        if session is None:
            with session_scope(self.session_factory) as session_:
                return self.is_trading_enabled(session_)
        setting = session.scalar(
            select(SettingModel).where(
                SettingModel.scope == "global",
                SettingModel.key == "trading_enabled",
                SettingModel.account_id.is_(None),
            )
        )
        if setting is None or setting.value is None:
            return True
        if isinstance(setting.value, dict):
            return bool(setting.value.get("enabled", True))
        return True

    def evaluate(self, state: RiskState) -> RiskDecision:
        return self.risk_engine.evaluate(state)

    @staticmethod
    def _serialize_signal(signal: SignalModel) -> dict[str, Any]:
        return {
            "id": signal.id,
            "account_id": signal.account_id,
            "symbol": signal.symbol,
            "timeframe": signal.timeframe,
            "direction": signal.direction,
            "score": signal.score,
            "htf_bias": signal.htf_bias,
            "session": signal.session,
            "status": signal.status,
            "reason": signal.reason,
            "metadata": signal.metadata_json,
            "timestamp": signal.timestamp,
        }

    @staticmethod
    def _serialize_position(position: PositionModel) -> dict[str, Any]:
        return {
            "id": position.id,
            "account_id": position.account_id,
            "symbol": position.symbol,
            "side": position.side,
            "volume": position.volume,
            "entry_price": position.entry_price,
            "stop_loss": position.stop_loss,
            "take_profit": position.take_profit,
            "floating_pnl": position.floating_pnl,
            "broker_ticket": position.broker_ticket,
            "status": position.status,
            "opened_at": position.opened_at,
            "updated_at": position.updated_at,
            "metadata": position.metadata_json,
        }
