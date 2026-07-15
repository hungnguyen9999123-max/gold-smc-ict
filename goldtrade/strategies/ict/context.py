"""ICT confluence helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from goldtrade.engines.killzone import KillZoneEngine


@dataclass(slots=True, frozen=True)
class SessionBias:
    session: str
    premium: bool
    discount: bool


@dataclass(slots=True, frozen=True)
class ICTContext:
    session: str
    is_killzone: bool
    bias: SessionBias


class ICTSessionEngine:
    def __init__(self) -> None:
        self._killzone = KillZoneEngine()

    def analyze(self, moment: datetime, midpoint: float, price: float) -> ICTContext:
        session = self._killzone.current_session(moment)
        bias = SessionBias(
            session=session,
            premium=price > midpoint,
            discount=price < midpoint,
        )
        return ICTContext(session=session, is_killzone=self._killzone.is_killzone(moment), bias=bias)

