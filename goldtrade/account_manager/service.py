"""Multi-account management service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from goldtrade.persistence.models import AccountModel, SettingModel
from goldtrade.persistence.session import session_scope


@dataclass(slots=True)
class AccountSpec:
    name: str
    broker: str
    platform: str = "MetaTrader 5"
    login: str | None = None
    server: str | None = None
    currency: str = "USD"
    risk_enabled: bool = True
    is_active: bool = True
    metadata: dict[str, Any] | None = None


class AccountManager:
    def __init__(self, session_factory) -> None:
        self.session_factory = session_factory

    def list_accounts(self, active_only: bool = False) -> list[dict[str, Any]]:
        with session_scope(self.session_factory) as session:
            stmt = select(AccountModel)
            if active_only:
                stmt = stmt.where(AccountModel.is_active.is_(True))
            return [self._serialize(account) for account in session.scalars(stmt).all()]

    def upsert_account(self, spec: AccountSpec) -> dict[str, Any]:
        with session_scope(self.session_factory) as session:
            account = session.scalar(
                select(AccountModel).where(
                    AccountModel.broker == spec.broker,
                    AccountModel.name == spec.name,
                )
            )
            if account is None:
                account = AccountModel(name=spec.name, broker=spec.broker)
                session.add(account)
            account.platform = spec.platform
            account.login = spec.login
            account.server = spec.server
            account.currency = spec.currency
            account.risk_enabled = spec.risk_enabled
            account.is_active = spec.is_active
            account.metadata_json = spec.metadata
            session.flush()
            return self._serialize(account)

    def set_trading_enabled(self, enabled: bool, scope: str = "global") -> None:
        with session_scope(self.session_factory) as session:
            setting = session.scalar(
                select(SettingModel).where(
                    SettingModel.scope == scope,
                    SettingModel.key == "trading_enabled",
                    SettingModel.account_id.is_(None),
                )
            )
            if setting is None:
                setting = SettingModel(scope=scope, key="trading_enabled", value={"enabled": enabled})
                session.add(setting)
            else:
                setting.value = {"enabled": enabled}

    def is_trading_enabled(self, scope: str = "global") -> bool:
        with session_scope(self.session_factory) as session:
            setting = session.scalar(
                select(SettingModel).where(
                    SettingModel.scope == scope,
                    SettingModel.key == "trading_enabled",
                    SettingModel.account_id.is_(None),
                )
            )
            if setting is None or setting.value is None:
                return True
            if isinstance(setting.value, dict):
                return bool(setting.value.get("enabled", True))
            return True

    @staticmethod
    def _serialize(account: AccountModel) -> dict[str, Any]:
        return {
            "id": account.id,
            "name": account.name,
            "broker": account.broker,
            "platform": account.platform,
            "login": account.login,
            "server": account.server,
            "currency": account.currency,
            "balance": account.balance,
            "equity": account.equity,
            "drawdown": account.drawdown,
            "risk_enabled": account.risk_enabled,
            "is_active": account.is_active,
            "metadata": account.metadata_json,
            "created_at": account.created_at,
            "updated_at": account.updated_at,
        }
