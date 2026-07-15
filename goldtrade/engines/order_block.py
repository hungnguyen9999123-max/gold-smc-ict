"""Order block detection."""

from __future__ import annotations

from dataclasses import dataclass, field

from pandas import DataFrame


@dataclass(slots=True, frozen=True)
class OrderBlock:
    direction: str
    index: int
    top: float
    bottom: float
    strength: float


@dataclass(slots=True)
class OrderBlockResult:
    blocks: list[OrderBlock] = field(default_factory=list)


class OrderBlockEngine:
    def __init__(self, impulse_multiplier: float = 1.5) -> None:
        self.impulse_multiplier = impulse_multiplier

    def detect(self, data: DataFrame) -> OrderBlockResult:
        result = OrderBlockResult()
        if data.empty or len(data) < 5:
            return result
        ranges = (data["high"] - data["low"]).rolling(5).mean().fillna(0.0)
        for idx in range(2, len(data)):
            candle_range = float(data["high"].iloc[idx] - data["low"].iloc[idx])
            if ranges.iloc[idx] <= 0:
                continue
            impulse = candle_range >= float(ranges.iloc[idx]) * self.impulse_multiplier
            if not impulse:
                continue
            prev = data.iloc[idx - 1]
            if prev["close"] < prev["open"] and data["close"].iloc[idx] > data["open"].iloc[idx]:
                result.blocks.append(
                    OrderBlock("bullish", idx - 1, float(prev["high"]), float(prev["low"]), candle_range)
                )
            if prev["close"] > prev["open"] and data["close"].iloc[idx] < data["open"].iloc[idx]:
                result.blocks.append(
                    OrderBlock("bearish", idx - 1, float(prev["high"]), float(prev["low"]), candle_range)
                )
        return result

