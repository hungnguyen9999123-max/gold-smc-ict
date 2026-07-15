"""Market structure engine for HH/HL/LH/LL, BOS, CHOCH and MSS."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from pandas import DataFrame


class Trend(StrEnum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


@dataclass(slots=True, frozen=True)
class SwingPoint:
    index: int
    price: float
    kind: str


@dataclass(slots=True)
class MarketStructureResult:
    trend: Trend = Trend.NEUTRAL
    hh: bool = False
    hl: bool = False
    lh: bool = False
    ll: bool = False
    bos: bool = False
    choch: bool = False
    mss: bool = False
    swings: list[SwingPoint] = field(default_factory=list)


class MarketStructureEngine:
    def __init__(self, swing_window: int = 2) -> None:
        self.swing_window = max(1, swing_window)

    def detect_swings(self, data: DataFrame) -> list[SwingPoint]:
        if data.empty or len(data) < self.swing_window * 2 + 1:
            return []
        highs = data["high"]
        lows = data["low"]
        swings: list[SwingPoint] = []
        for idx in range(self.swing_window, len(data) - self.swing_window):
            window = slice(idx - self.swing_window, idx + self.swing_window + 1)
            if highs.iloc[idx] == highs.iloc[window].max():
                swings.append(SwingPoint(idx, float(highs.iloc[idx]), "high"))
            if lows.iloc[idx] == lows.iloc[window].min():
                swings.append(SwingPoint(idx, float(lows.iloc[idx]), "low"))
        return swings

    def classify(self, data: DataFrame) -> MarketStructureResult:
        result = MarketStructureResult()
        swings = self.detect_swings(data)
        result.swings = swings
        highs = [s for s in swings if s.kind == "high"]
        lows = [s for s in swings if s.kind == "low"]
        if len(highs) >= 2 and len(lows) >= 2:
            result.hh = highs[-1].price > highs[-2].price
            result.lh = highs[-1].price < highs[-2].price
            result.hl = lows[-1].price > lows[-2].price
            result.ll = lows[-1].price < lows[-2].price
            if result.hh and result.hl:
                result.trend = Trend.BULLISH
            elif result.lh and result.ll:
                result.trend = Trend.BEARISH
        if not data.empty and swings:
            close = float(data["close"].iloc[-1])
            last_high = highs[-1].price if highs else None
            last_low = lows[-1].price if lows else None
            if last_high is not None and close > last_high:
                result.bos = True
                result.trend = Trend.BULLISH
            if last_low is not None and close < last_low:
                result.bos = True
                result.trend = Trend.BEARISH
            if len(highs) >= 2 and len(lows) >= 2:
                result.choch = (result.hh and close < lows[-1].price) or (result.ll and close > highs[-1].price)
                result.mss = result.bos or result.choch
        return result

