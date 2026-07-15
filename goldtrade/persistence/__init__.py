"""GoldTrade persistence models."""

from .models import (
    AccountModel,
    DailyStatisticModel,
    PositionModel,
    SettingModel,
    SignalModel,
)
from .session import create_session_factory, ensure_goldtrade_tables

