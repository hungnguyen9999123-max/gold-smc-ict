"""SMC + ICT strategy scaffold.

This strategy can be used as a reference implementation for a future Freqtrade
strategy file or as the basis for a native GoldTrade signal generator.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
from pandas import DataFrame

from freqtrade.strategy.interface import IStrategy

from goldtrade.engines.fvg import FVGEngine
from goldtrade.engines.killzone import KillZoneEngine
from goldtrade.engines.liquidity import LiquidityEngine
from goldtrade.engines.market_structure import MarketStructureEngine, Trend
from goldtrade.engines.order_block import OrderBlockEngine
from goldtrade.engines.ote import OTEEngine


class SMCICTStrategy(IStrategy):
    timeframe = "5m"
    startup_candle_count = 50
    can_short = False
    process_only_new_candles = True
    minimal_roi = {"0": 0.02}
    stoploss = -0.005
    use_custom_stoploss = False
    use_exit_signal = True
    ignore_roi_if_entry_signal = True
    order_types = {
        "entry": "market",
        "exit": "market",
        "stoploss": "market",
        "stoploss_on_exchange": False,
        "stoploss_on_exchange_interval": 60,
    }
    order_time_in_force = {"entry": "GTC", "exit": "GTC"}

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._ms = MarketStructureEngine()
        self._liq = LiquidityEngine()
        self._fvg = FVGEngine()
        self._ob = OrderBlockEngine()
        self._ote = OTEEngine()
        self._killzone = KillZoneEngine()

    def populate_indicators(self, dataframe: DataFrame, metadata: dict[str, Any]) -> DataFrame:
        if dataframe.empty:
            return dataframe
        ms = self._ms.classify(dataframe)
        liq = self._liq.analyze(dataframe)
        fvg = self._fvg.detect(dataframe)
        ob = self._ob.detect(dataframe)
        dataframe = dataframe.copy()
        dataframe["structure_trend"] = ms.trend.value
        dataframe["bos"] = int(ms.bos)
        dataframe["choch"] = int(ms.choch)
        dataframe["mss"] = int(ms.mss)
        dataframe["sweep_low"] = 0
        dataframe["sweep_high"] = 0
        if liq.sweep_lows:
            dataframe.loc[dataframe.index[liq.sweep_lows[-1].index], "sweep_low"] = 1
        if liq.sweep_highs:
            dataframe.loc[dataframe.index[liq.sweep_highs[-1].index], "sweep_high"] = 1
        dataframe["fvg_bullish"] = 0
        dataframe["fvg_bearish"] = 0
        for gap in fvg.gaps:
            column = "fvg_bullish" if gap.direction == "bullish" else "fvg_bearish"
            dataframe.loc[dataframe.index[gap.end_index], column] = 1
        dataframe["ob_bullish"] = 0
        dataframe["ob_bearish"] = 0
        for block in ob.blocks:
            column = "ob_bullish" if block.direction == "bullish" else "ob_bearish"
            dataframe.loc[dataframe.index[block.index], column] = 1
        dataframe["killzone"] = dataframe["date"].apply(
    lambda x: self._killzone.current_session(
        x.to_pydatetime()
    )
)
        dataframe["ote_bullish"] = 0.0
        dataframe["ote_bearish"] = 0.0
        swing_low = float(dataframe["low"].rolling(10, min_periods=1).min().iloc[-1])
        swing_high = float(dataframe["high"].rolling(10, min_periods=1).max().iloc[-1])
        try:
            ote_bull = self._ote.build(swing_low, swing_high, "bullish")
            ote_bear = self._ote.build(swing_low, swing_high, "bearish")
            dataframe.loc[:, "ote_bullish"] = ote_bull.low
            dataframe.loc[:, "ote_bearish"] = ote_bear.high
        except ValueError:
            dataframe.loc[:, "ote_bullish"] = 0.0
            dataframe.loc[:, "ote_bearish"] = 0.0
        return dataframe

    def _score(self, row: pd.Series) -> int:
        score = 0
        score += 10 if row.get("bos", 0) else 0
        score += 20 if row.get("mss", 0) else 0
        score += 15 if row.get("fvg_bullish", 0) or row.get("fvg_bearish", 0) else 0
        score += 15 if row.get("ob_bullish", 0) or row.get("ob_bearish", 0) else 0
        score += 20 if row.get("sweep_low", 0) or row.get("sweep_high", 0) else 0
        score += 10 if row.get("ote_bullish", 0) or row.get("ote_bearish", 0) else 0
        score += 10 if row.get("killzone") in {"london", "new_york"} else 0
        return score

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict[str, Any]) -> DataFrame:
        dataframe = dataframe.copy()
        dataframe["enter_long"] = 0
        dataframe["enter_short"] = 0
        for idx, row in dataframe.iterrows():
            score = self._score(row)
            # bullish = (
            #     row.get("structure_trend") == Trend.BULLISH.value
            #     and row.get("sweep_low", 0) == 1
            #     and row.get("mss", 0) == 1
            #     and row.get("killzone") == "new_york"
            #     and score >= 50
            # )
            # bearish = (
            #     row.get("structure_trend") == Trend.BEARISH.value
            #     and row.get("sweep_high", 0) == 1
            #     and row.get("mss", 0) == 1
            #     and row.get("killzone") in {"london", "new_york"}
            #     and score >= 50
            # )
            bullish = (
    row.get("structure_trend") == Trend.BULLISH.value
    and score >= 40
)

bearish = (
    row.get("structure_trend") == Trend.BEARISH.value
    and score >= 40
)
            if bullish:
                dataframe.at[idx, "enter_long"] = 1
            if bearish:
                dataframe.at[idx, "enter_short"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict[str, Any]) -> DataFrame:
        dataframe = dataframe.copy()
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        dataframe.loc[
            (dataframe["structure_trend"] == Trend.BEARISH.value) | (dataframe["killzone"] == "off_session"),
            "exit_long",
        ] = 1
        dataframe.loc[
            (dataframe["structure_trend"] == Trend.BULLISH.value) | (dataframe["killzone"] == "off_session"),
            "exit_short",
        ] = 1
        print(
    dataframe[
        [
            "date",
            "structure_trend",
            "bos",
            "mss",
            "sweep_low",
            "sweep_high",
            "fvg_bullish",
            "ob_bullish",
            "killzone",
            "enter_long"
        ]
    ].tail(30)
)
        return dataframe
