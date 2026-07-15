"""Pydantic models for the GoldTrade dashboard API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AccountResponse(BaseModel):
    id: int
    name: str
    broker: str
    platform: str
    login: str | None = None
    server: str | None = None
    currency: str = "USD"
    balance: float = 0.0
    equity: float = 0.0
    drawdown: float = 0.0
    risk_enabled: bool = True
    is_active: bool = True
    metadata: dict[str, Any] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SignalResponse(BaseModel):
    id: int
    account_id: int | None = None
    symbol: str
    timeframe: str
    direction: str
    score: int
    htf_bias: str | None = None
    session: str | None = None
    status: str
    reason: str | None = None
    metadata: dict[str, Any] | None = None
    timestamp: datetime


class PositionResponse(BaseModel):
    id: int
    account_id: int | None = None
    symbol: str
    side: str
    volume: float
    entry_price: float
    stop_loss: float | None = None
    take_profit: float | None = None
    floating_pnl: float = 0.0
    broker_ticket: str | None = None
    status: str
    opened_at: datetime
    updated_at: datetime
    metadata: dict[str, Any] | None = None


class StatisticsResponse(BaseModel):
    daily_rows: int = 0
    total_profit: float = 0.0
    trading_enabled: bool = True
    risk_disabled_reason: str | None = None


class BotActionResponse(BaseModel):
    status: str
    trading_enabled: bool = False
    reason: str | None = None


class SignalCreateRequest(BaseModel):
    account_id: int | None = None
    symbol: str = "XAUUSD"
    side: str
    score: int = Field(ge=0, le=100)
    session: str | None = None
    reason: str | None = None
    metadata: dict[str, Any] | None = None

