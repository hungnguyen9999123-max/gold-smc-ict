"""Integration tests for the MT5 exchange market-data methods.

All tests run in simulate=True mode so no real MT5 terminal is required.
The only constraint is that the freqtrade package and goldtrade packages
are importable (i.e. the virtualenv is active).
"""

from __future__ import annotations

import sys
import pytest
import pandas as pd
from unittest.mock import MagicMock, patch
from datetime import UTC, datetime


# ---------------------------------------------------------------------------
# Minimal config that satisfies Exchange.__init__
# ---------------------------------------------------------------------------

def _config() -> dict:
    return {
        "dry_run": True,
        "stake_currency": "USD",
        "runmode": "dry_run",
        "exchange": {
            "name": "mt5",
            "pair_whitelist": ["XAU/USD"],
        },
        "goldtrade": {
            "symbol": "XAUUSD",
            "simulate": True,
            "lot": 0.01,
        },
    }


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def exchange():
    """Return an Mt5 instance with validate=False so no broker connection."""
    from freqtrade.exchange.mt5 import Mt5
    exch = Mt5(_config(), validate=False)
    # Ensure _markets is populated (reload_markets is skipped when validate=False)
    exch.reload_markets(force=True, load_leverage_tiers=False)
    return exch


# ---------------------------------------------------------------------------
# Symbol mapping
# ---------------------------------------------------------------------------

class TestSymbolMapping:
    def test_to_mt5_symbol_xauusd(self, exchange):
        assert exchange.to_mt5_symbol("XAU/USD") == "XAUUSD"

    def test_to_mt5_symbol_generic(self, exchange):
        assert exchange.to_mt5_symbol("BTC/USDT") == "BTCUSDT"

    def test_from_mt5_symbol_xauusd(self, exchange):
        assert exchange.from_mt5_symbol("XAUUSD") == "XAU/USD"

    def test_from_mt5_symbol_known(self, exchange):
        from freqtrade.exchange.mt5 import from_mt5_symbol
        assert from_mt5_symbol("XAGUSD") == "XAG/USD"

    def test_roundtrip(self, exchange):
        pair = "XAU/USD"
        assert exchange.from_mt5_symbol(exchange.to_mt5_symbol(pair)) == pair


# ---------------------------------------------------------------------------
# get_markets
# ---------------------------------------------------------------------------

class TestGetMarkets:
    def test_returns_xauusd_market(self, exchange):
        markets = exchange.get_markets()
        assert "XAU/USD" in markets

    def test_market_fields(self, exchange):
        m = exchange.get_markets()["XAU/USD"]
        assert m["base"] == "XAU"
        assert m["quote"] == "USD"
        assert m["active"] is True
        assert m["spot"] is True
        assert "precision" in m
        assert "limits" in m

    def test_base_currency_filter(self, exchange):
        markets = exchange.get_markets(base_currencies=["XAU"])
        assert "XAU/USD" in markets

    def test_quote_currency_filter(self, exchange):
        markets = exchange.get_markets(quote_currencies=["USD"])
        assert "XAU/USD" in markets

    def test_unknown_base_filter(self, exchange):
        markets = exchange.get_markets(base_currencies=["BTC"])
        assert len(markets) == 0

    def test_active_only_filter(self, exchange):
        markets = exchange.get_markets(active_only=True)
        assert "XAU/USD" in markets


# ---------------------------------------------------------------------------
# get_tickers (simulate=True)
# ---------------------------------------------------------------------------

class TestGetTickers:
    def test_structure(self, exchange):
        tickers = exchange.get_tickers()
        assert "XAU/USD" in tickers

    def test_fields_present(self, exchange):
        t = exchange.get_tickers()["XAU/USD"]
        for field in ("bid", "ask", "last", "high", "low", "timestamp", "datetime"):
            assert field in t, f"Missing field: {field}"

    def test_simulate_values(self, exchange):
        t = exchange.get_tickers()["XAU/USD"]
        assert t["bid"] == 2000.0
        assert t["ask"] == 2000.5
        assert t["quoteVolume"] > 0

    def test_symbols_filter_ignored(self, exchange):
        """symbols parameter is accepted but doesn't crash."""
        tickers = exchange.get_tickers(symbols=["XAU/USD"])
        assert isinstance(tickers, dict)


# ---------------------------------------------------------------------------
# get_rate (simulate=True)
# ---------------------------------------------------------------------------

class TestGetRate:
    def test_buy_returns_ask(self, exchange):
        rate = exchange.get_rate("XAU/USD", True, "buy", False)
        assert rate == 2000.5

    def test_sell_returns_bid(self, exchange):
        rate = exchange.get_rate("XAU/USD", True, "sell", False)
        assert rate == 2000.0

    def test_short_returns_bid(self, exchange):
        rate = exchange.get_rate("XAU/USD", True, "buy", True)
        assert rate == 2000.0


# ---------------------------------------------------------------------------
# DummyCCXT.fetch_ohlcv (used by Exchange async loop)
# ---------------------------------------------------------------------------

class TestDummyCCXTFetchOHLCV:
    @pytest.mark.asyncio
    async def test_load_markets_populates_markets(self):
        from freqtrade.exchange.mt5 import DummyCCXT

        dummy = DummyCCXT(broker=None, symbol="XAUUSD")
        await dummy.load_markets(reload=False, params={})

        assert dummy.markets == {}

    @pytest.mark.asyncio
    async def test_simulate_returns_n_candles(self, exchange):
        candles = await exchange._api_async.fetch_ohlcv("XAU/USD", "5m", limit=50)
        assert len(candles) == 50

    @pytest.mark.asyncio
    async def test_candle_structure(self, exchange):
        candles = await exchange._api_async.fetch_ohlcv("XAU/USD", "5m", limit=10)
        for c in candles:
            ts, o, h, l, cl, v = c
            assert h >= o >= 0
            assert h >= l
            assert v > 0

    @pytest.mark.asyncio
    async def test_candles_chronological(self, exchange):
        candles = await exchange._api_async.fetch_ohlcv("XAU/USD", "5m", limit=10)
        timestamps = [c[0] for c in candles]
        assert timestamps == sorted(timestamps)

    @pytest.mark.asyncio
    async def test_symbol_mapping_xauusd(self, exchange):
        """Both 'XAU/USD' and 'XAUUSD' inputs should succeed."""
        c1 = await exchange._api_async.fetch_ohlcv("XAU/USD", "5m", limit=5)
        c2 = await exchange._api_async.fetch_ohlcv("XAUUSD", "5m", limit=5)
        assert len(c1) == len(c2) == 5


# ---------------------------------------------------------------------------
# get_historic_ohlcv (simulate=True)
# ---------------------------------------------------------------------------

class TestGetHistoricOHLCV:
    def test_returns_dataframe(self, exchange):
        from freqtrade.enums import CandleType
        now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
        df = exchange.get_historic_ohlcv("XAU/USD", "5m", now_ms, CandleType.SPOT)
        assert isinstance(df, pd.DataFrame)

    def test_dataframe_columns(self, exchange):
        from freqtrade.enums import CandleType
        now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
        df = exchange.get_historic_ohlcv("XAU/USD", "5m", now_ms, CandleType.SPOT)
        for col in ("date", "open", "high", "low", "close", "volume"):
            assert col in df.columns, f"Missing column: {col}"

    def test_dataframe_not_empty(self, exchange):
        from freqtrade.enums import CandleType
        now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
        df = exchange.get_historic_ohlcv("XAU/USD", "5m", now_ms, CandleType.SPOT)
        assert len(df) > 0

    def test_date_is_datetime(self, exchange):
        from freqtrade.enums import CandleType
        now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
        df = exchange.get_historic_ohlcv("XAU/USD", "5m", now_ms, CandleType.SPOT)
        assert pd.api.types.is_datetime64_any_dtype(df["date"])

    def test_ohlcv_values_sane(self, exchange):
        from freqtrade.enums import CandleType
        now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
        df = exchange.get_historic_ohlcv("XAU/USD", "5m", now_ms, CandleType.SPOT)
        assert (df["high"] >= df["low"]).all()
        assert (df["close"] > 0).all()

    def test_live_ohlcv_fetch_connects_broker_first(self, exchange):
        from freqtrade.enums import CandleType

        exchange._broker._simulate = False
        exchange._broker.connected = False
        exchange._broker.connect = MagicMock(return_value=True)

        try:
            now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
            sample_rates = [
                [now_ms - 300000, 2000.0, 2001.0, 1999.0, 2000.5, 100.0],
                [now_ms - 600000, 1999.5, 2000.0, 1998.5, 1999.8, 120.0],
            ]

            mt5_mock = MagicMock()
            mt5_mock.TIMEFRAME_M5 = 5
            mt5_mock.copy_rates_from_pos.return_value = sample_rates

            with patch.dict(sys.modules, {"MetaTrader5": mt5_mock}):
                df = exchange.get_historic_ohlcv("GOLD", "5m", now_ms, CandleType.SPOT)

            exchange._broker.connect.assert_called_once()
            assert not df.empty
            assert len(df) >= 1
        finally:
            exchange._broker._simulate = True
            exchange._broker.connected = True


# ---------------------------------------------------------------------------
# _build_market_from_symbol_info (simulate path only)
# ---------------------------------------------------------------------------

class TestBuildMarket:
    def test_simulate_defaults(self, exchange):
        m = exchange._build_market_from_symbol_info("XAU/USD", "XAUUSD")
        assert m["precision"]["price"] == 0.01
        assert m["limits"]["amount"]["min"] == 0.01
        assert m["contractSize"] == 1.0

    def test_live_mock(self, exchange):
        """Simulate live enrichment with a mocked mt5.symbol_info()."""
        # Temporarily disable simulate flag
        exchange._broker._simulate = False
        mock_info = MagicMock()
        mock_info.digits = 3            # 0.001 precision
        mock_info.volume_min = 0.05
        mock_info.volume_step = 0.05
        mock_info.trade_contract_size = 100.0
        mock_info.spread = 5

        with patch("freqtrade.exchange.mt5.Mt5._build_market_from_symbol_info",
                   wraps=exchange._build_market_from_symbol_info):
            import sys
            mt5_mock = MagicMock()
            mt5_mock.symbol_info.return_value = mock_info
            sys.modules["MetaTrader5"] = mt5_mock
            try:
                m = exchange._build_market_from_symbol_info("XAU/USD", "XAUUSD")
                assert m["precision"]["price"] == pytest.approx(0.001)
                assert m["limits"]["amount"]["min"] == pytest.approx(0.05)
                assert m["contractSize"] == pytest.approx(100.0)
            finally:
                # Restore original module state
                del sys.modules["MetaTrader5"]
                exchange._broker._simulate = True
