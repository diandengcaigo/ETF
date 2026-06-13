"""Tests for AKShare provider."""

from datetime import date

import pandas as pd
import pytest

from etf_quant_lab.providers.akshare import AkshareProvider


@pytest.fixture
def provider():
    return AkshareProvider()


class TestSymbolConversion:
    """Symbol format conversion."""

    def test_sh_symbol(self, provider):
        assert provider.to_akshare_symbol("SH.510300") == "510300"

    def test_sz_symbol(self, provider):
        assert provider.to_akshare_symbol("SZ.159920") == "159920"

    def test_unknown_symbol_passthrough(self, provider):
        assert provider.to_akshare_symbol("UNKNOWN") == "UNKNOWN"


class TestETFClassification:
    """ETF category classification from name."""

    def test_equity(self, provider):
        assert provider._classify_etf("沪深300ETF") == "EQUITY_ETF"

    def test_bond(self, provider):
        assert provider._classify_etf("国债ETF") == "BOND_ETF"
        assert provider._classify_etf("公司债ETF") == "BOND_ETF"

    def test_gold(self, provider):
        assert provider._classify_etf("黄金ETF") == "GOLD_ETF"

    def test_cross_border(self, provider):
        assert provider._classify_etf("纳指ETF") == "CROSS_BORDER_ETF"
        assert provider._classify_etf("恒生ETF") == "CROSS_BORDER_ETF"

    def test_money_market(self, provider):
        assert provider._classify_etf("货币ETF") == "MONEY_MARKET_ETF"


class TestColumnNormalization:
    """AKShare column name normalization."""

    def test_chinese_columns(self, provider):
        """Chinese column names should be mapped to English."""
        df = pd.DataFrame({
            "日期": ["2024-01-02"],
            "开盘": [3.5],
            "最高": [3.6],
            "最低": [3.4],
            "收盘": [3.5],
            "成交量": [1000000],
            "成交额": [3500000],
        })
        result = provider._normalize_columns(df)
        assert "trade_date" in result.columns
        assert "open" in result.columns
        assert "close" in result.columns

    def test_already_english_columns(self, provider):
        """Already-English columns should pass through unchanged."""
        df = pd.DataFrame({"open": [1.0], "close": [1.0]})
        result = provider._normalize_columns(df)
        assert list(result.columns) == ["open", "close"]


@pytest.mark.network
class TestAKShareLive:
    """Live AKShare integration tests — requires network."""

    def test_health_check(self, provider):
        """Health check should return OK when AKShare is reachable."""
        status = provider.health_check()
        # May fail if network is down, but should not raise
        assert status.provider == "akshare"
        assert isinstance(status.ok, bool)

    def test_fetch_daily_bars_returns_data(self, provider):
        """Fetch daily bars for SH.510300 should return real data."""
        df = provider.fetch_daily_bars(
            "SH.510300", date(2024, 1, 1), date(2024, 3, 31)
        )
        assert len(df) > 0, "Should return at least some trading days"
        assert list(df.columns) == [
            "trade_date", "open", "high", "low", "close", "volume", "amount"
        ]
        # Prices should be positive
        assert (df["close"] > 0).all()
        # Volume should be positive
        assert (df["volume"] > 0).all()

    def test_fetch_daily_bars_date_range(self, provider):
        """Fetch with tight date range should return correct number of rows."""
        df = provider.fetch_daily_bars(
            "SH.510300", date(2024, 1, 1), date(2024, 1, 31)
        )
        # January 2024 had ~22 trading days
        assert 15 <= len(df) <= 25, f"Expected ~22 trading days, got {len(df)}"

    def test_fetch_instruments(self, provider):
        """Fetch instruments should return ETF list."""
        insts = provider.fetch_instruments()
        assert len(insts) > 0, "Should return at least some ETFs"
        for inst in insts[:3]:
            assert "symbol" in inst
            assert "name" in inst
            assert "category" in inst
