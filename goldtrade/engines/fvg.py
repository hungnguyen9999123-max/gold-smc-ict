"""Fair Value Gap detection."""

from __future__ import annotations

from dataclasses import dataclass, field

from pandas import DataFrame


@dataclass(slots=True, frozen=True)
class FairValueGap:
    direction: str
    start_index: int
    end_index: int
    top: float
    bottom: float


@dataclass(slots=True)
class FVGResult:
    gaps: list[FairValueGap] = field(default_factory=list)


class FVGEngine:
    def detect(self, data: DataFrame) -> FVGResult:
        result = FVGResult()
        if data.empty or len(data) < 3:
            return result
        highs = data["high"].tolist()
        lows = data["low"].tolist()
        for idx in range(2, len(data)):
            if lows[idx] > highs[idx - 2]:
                result.gaps.append(
                    FairValueGap("bullish", idx - 2, idx, top=float(lows[idx]), bottom=float(highs[idx - 2]))
                )
            if highs[idx] < lows[idx - 2]:
                result.gaps.append(
                    FairValueGap("bearish", idx - 2, idx, top=float(lows[idx - 2]), bottom=float(highs[idx]))
                )
        return result

