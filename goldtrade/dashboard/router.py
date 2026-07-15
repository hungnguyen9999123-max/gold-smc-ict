"""GoldTrade dashboard API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from freqtrade.rpc.api_server.deps import get_config, get_rpc_optional

from goldtrade.config import build_goldtrade_config
from goldtrade.dashboard.schemas import (
    AccountResponse,
    BotActionResponse,
    PositionResponse,
    SignalCreateRequest,
    SignalResponse,
    StatisticsResponse,
)
from goldtrade.runtime.registry import GoldTradeRuntime
from goldtrade.trade_manager.service import TradeRequest


router = APIRouter()


def get_runtime(config=Depends(get_config)) -> GoldTradeRuntime:
    return GoldTradeRuntime.from_config(build_goldtrade_config(config))


@router.get("/accounts", response_model=list[AccountResponse], tags=["GoldTrade"])
def accounts(runtime: GoldTradeRuntime = Depends(get_runtime)):
    return [AccountResponse.model_validate(account) for account in runtime.account_manager.list_accounts()]


@router.get("/signals", response_model=list[SignalResponse], tags=["GoldTrade"])
def signals(limit: int = 100, runtime: GoldTradeRuntime = Depends(get_runtime)):
    return [SignalResponse.model_validate(signal) for signal in runtime.trade_manager.list_signals(limit=limit)]


@router.get("/positions", response_model=list[PositionResponse], tags=["GoldTrade"])
def positions(runtime: GoldTradeRuntime = Depends(get_runtime)):
    return [PositionResponse.model_validate(position) for position in runtime.trade_manager.list_positions()]


@router.get("/statistics", response_model=StatisticsResponse, tags=["GoldTrade"])
def statistics(runtime: GoldTradeRuntime = Depends(get_runtime)):
    return StatisticsResponse.model_validate(runtime.trade_manager.statistics())


@router.post("/signals", response_model=SignalResponse, tags=["GoldTrade"])
def create_signal(payload: SignalCreateRequest, runtime: GoldTradeRuntime = Depends(get_runtime)):
    signal = runtime.trade_manager.record_signal(
        TradeRequest(
            account_id=payload.account_id,
            symbol=payload.symbol,
            side=payload.side,
            score=payload.score,
            session=payload.session,
            reason=payload.reason,
            metadata=payload.metadata,
        )
    )
    return SignalResponse.model_validate(signal)


@router.post("/bot/start", response_model=BotActionResponse, tags=["GoldTrade"])
def bot_start(runtime: GoldTradeRuntime = Depends(get_runtime), rpc=Depends(get_rpc_optional)):
    runtime.account_manager.set_trading_enabled(True)
    if rpc:
        try:
            rpc._rpc_start()
        except Exception:
            pass
    return BotActionResponse(status="started", trading_enabled=True)


@router.post("/bot/stop", response_model=BotActionResponse, tags=["GoldTrade"])
def bot_stop(runtime: GoldTradeRuntime = Depends(get_runtime), rpc=Depends(get_rpc_optional)):
    runtime.account_manager.set_trading_enabled(False)
    if rpc:
        try:
            rpc._rpc_stop()
        except Exception:
            pass
    return BotActionResponse(status="stopped", trading_enabled=False)
