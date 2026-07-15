"""Liquidity sweep and equal highs/lows detector."""

from __future__ import annotations

from dataclasses import dataclass, field

from pandas import DataFrame


@dataclass(slots=True, frozen=True)
class LiquidityLevel:
    kind: str
    price: float
    index: int


@dataclass(slots=True, frozen=True)
class LiquiditySweep:
    kind: str
    level: LiquidityLevel
    index: int
    close_back_inside: bool


@dataclass(slots=True)
class LiquidityResult:
    equal_highs: list[LiquidityLevel] = field(default_factory=list)
    equal_lows: list[LiquidityLevel] = field(default_factory=list)
    sweep_highs: list[LiquiditySweep] = field(default_factory=list)
    sweep_lows: list[LiquiditySweep] = field(default_factory=list)


class LiquidityEngine:
    def __init__(self, tolerance: float = 0.15) -> None:
        self.tolerance = tolerance

    def analyze(self, data: DataFrame) -> LiquidityResult:
        result = LiquidityResult()
        if data.empty:
            return result
        highs = data["high"].tolist()
        lows = data["low"].tolist()
        closes = data["close"].tolist()
        for idx in range(1, len(data)):
            prev_high = highs[idx - 1]
            prev_low = lows[idx - 1]
            if abs(highs[idx] - prev_high) <= self.tolerance:
                result.equal_highs.append(LiquidityLevel("equal_high", float(highs[idx]), idx))
            if abs(lows[idx] - prev_low) <= self.tolerance:
                result.equal_lows.append(LiquidityLevel("equal_low", float(lows[idx]), idx))
            if highs[idx] > prev_high + self.tolerance and closes[idx] < prev_high:
                level = LiquidityLevel("sweep_high", float(prev_high), idx - 1)
                result.sweep_highs.append(
                    LiquiditySweep("sweep_high", level, idx, close_back_inside=True)
                )
            if lows[idx] < prev_low - self.tolerance and closes[idx] > prev_low:
                level = LiquidityLevel("sweep_low", float(prev_low), idx - 1)
                result.sweep_lows.append(
                    LiquiditySweep("sweep_low", level, idx, close_back_inside=True)
                )
        return result

