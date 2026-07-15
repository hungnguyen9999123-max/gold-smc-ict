import pandas as pd

from user_data.strategies.SMCICTStrategy import SMCICTStrategy


def test_populate_entry_trend_emits_long_signal_for_core_bullish_setup():
    strategy = SMCICTStrategy({"stake_currency": "USD", "exchange": {"name": "mt5"}})

    dataframe = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-07-15 12:00:00", "2026-07-15 12:05:00"]),
            "open": [100.0, 101.0],
            "high": [101.0, 102.0],
            "low": [99.0, 100.0],
            "close": [100.5, 101.5],
            "structure_trend": ["bullish", "bullish"],
            "bos": [0, 0],
            "mss": [0, 1],
            "sweep_low": [0, 1],
            "sweep_high": [0, 0],
            "killzone": ["off_session", "new_york"],
            "fvg_bullish": [0, 0],
            "fvg_bearish": [0, 0],
            "ob_bullish": [0, 0],
            "ob_bearish": [0, 0],
            "ote_bullish": [0.0, 0.0],
            "ote_bearish": [0.0, 0.0],
        }
    )

    result = strategy.populate_entry_trend(dataframe, {"pair": "GOLD"})

    assert result.iloc[1]["enter_long"] == 1
    assert result.iloc[1]["enter_short"] == 0
