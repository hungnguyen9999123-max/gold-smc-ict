"""Risk engine and trading guardrails."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class RiskLimits:
    balance: float = 100.0
    lot: float = 0.01
    daily_loss: float = 5.0
    max_drawdown: float = 0.05
    max_trades_per_day: int = 3
    consecutive_loss: int = 2
    rr: float = 2.0


@dataclass(slots=True)
class RiskState:
    balance: float = 100.0
    equity: float = 100.0
    daily_profit: float = 0.0
    drawdown: float = 0.0
    trades_today: int = 0
    consecutive_losses: int = 0
    trading_enabled: bool = True


@dataclass(slots=True)
class RiskDecision:
    allowed: bool
    disabled: bool
    reason: str | None = None


class RiskEngine:
    def __init__(self, limits: RiskLimits | None = None) -> None:
        self.limits = limits or RiskLimits()
        self._disabled_reason: str | None = None

    @property
    def disabled_reason(self) -> str | None:
        return self._disabled_reason

    def disable_trading(self, reason: str) -> RiskDecision:
        self._disabled_reason = reason
        return RiskDecision(allowed=False, disabled=True, reason=reason)

    def evaluate(self, state: RiskState) -> RiskDecision:
        if not state.trading_enabled:
            return self.disable_trading("Trading is disabled.")
        if state.daily_profit <= -abs(self.limits.daily_loss):
            return self.disable_trading("Daily loss limit reached.")
        if state.drawdown >= self.limits.max_drawdown:
            return self.disable_trading("Max drawdown reached.")
        if state.trades_today >= self.limits.max_trades_per_day:
            return self.disable_trading("Max trades per day reached.")
        if state.consecutive_losses >= self.limits.consecutive_loss:
            return self.disable_trading("Consecutive loss limit reached.")
        self._disabled_reason = None
        return RiskDecision(allowed=True, disabled=False, reason=None)

