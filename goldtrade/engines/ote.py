"""OTE retracement helper."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class OTEZone:
    direction: str
    low: float
    high: float
    fib_62: float
    fib_79: float


class OTEEngine:
    def build(self, swing_low: float, swing_high: float, direction: str) -> OTEZone:
        low, high = sorted((swing_low, swing_high))
        span = high - low
        if span <= 0:
            raise ValueError("Swing range must be positive.")
        if direction.lower() == "bullish":
            fib_79 = high - span * 0.79
            fib_62 = high - span * 0.62
        else:
            fib_62 = low + span * 0.62
            fib_79 = low + span * 0.79
        return OTEZone(direction=direction.lower(), low=min(fib_62, fib_79), high=max(fib_62, fib_79), fib_62=fib_62, fib_79=fib_79)

