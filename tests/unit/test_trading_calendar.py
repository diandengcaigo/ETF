"""Tests for TradingCalendar."""

from datetime import date
from pathlib import Path

import pytest

from etf_quant_lab.domain.calendar import TradingCalendar


@pytest.fixture
def tmp_data_dir(tmp_path):
    """Provide a temporary data directory for calendar cache."""
    return tmp_path


class TestTradingCalendar:
    """Trading calendar unit tests."""

    def test_is_trade_date_weekday(self, tmp_data_dir):
        """A known weekday should be recognized."""
        cal = TradingCalendar(data_dir=tmp_data_dir)
        # Force fallback calendar (no network)
        cal._generate_fallback()
        cal._loaded = True

        # Monday 2024-01-01 is a holiday, but fallback treats all weekdays as trading
        assert cal.is_trade_date(date(2024, 1, 2)) is True   # Tuesday
        assert cal.is_trade_date(date(2024, 1, 6)) is False  # Saturday

    def test_is_trade_date_weekend(self, tmp_data_dir):
        """Weekends should never be trading days."""
        cal = TradingCalendar(data_dir=tmp_data_dir)
        cal._generate_fallback()
        cal._loaded = True

        assert cal.is_trade_date(date(2024, 1, 6)) is False  # Saturday
        assert cal.is_trade_date(date(2024, 1, 7)) is False  # Sunday

    def test_shift_forward(self, tmp_data_dir):
        """Shift forward by N trading days."""
        cal = TradingCalendar(data_dir=tmp_data_dir)
        cal._generate_fallback()
        cal._loaded = True

        # Jan 2, 2024 is Tuesday (first trading day of the year in fallback)
        d = date(2024, 1, 2)
        assert cal.shift_trade_days(d, 1) == date(2024, 1, 3)   # Wed
        assert cal.shift_trade_days(d, 5) == date(2024, 1, 9)   # Tue next week

    def test_shift_backward(self, tmp_data_dir):
        """Shift backward by N trading days."""
        cal = TradingCalendar(data_dir=tmp_data_dir)
        cal._generate_fallback()
        cal._loaded = True

        d = date(2024, 1, 5)  # Friday
        assert cal.shift_trade_days(d, -1) == date(2024, 1, 4)  # Thu
        assert cal.shift_trade_days(d, -5) == date(2023, 12, 29)  # Previous Friday

    def test_shift_from_weekend(self, tmp_data_dir):
        """Shifting from a weekend should start from nearest trading day."""
        cal = TradingCalendar(data_dir=tmp_data_dir)
        cal._generate_fallback()
        cal._loaded = True

        # Saturday Jan 6 → forward to Monday Jan 8
        d = date(2024, 1, 6)  # Saturday
        assert cal.shift_trade_days(d, 0) == date(2024, 1, 8)  # Next Monday

    def test_next_trade_date(self, tmp_data_dir):
        cal = TradingCalendar(data_dir=tmp_data_dir)
        cal._generate_fallback()
        cal._loaded = True

        assert cal.next_trade_date(date(2024, 1, 1)) == date(2024, 1, 1)  # Monday
        assert cal.next_trade_date(date(2024, 1, 6)) == date(2024, 1, 8)  # Sat→Mon

    def test_prev_trade_date(self, tmp_data_dir):
        cal = TradingCalendar(data_dir=tmp_data_dir)
        cal._generate_fallback()
        cal._loaded = True

        assert cal.prev_trade_date(date(2024, 1, 2)) == date(2024, 1, 1)  # Tue→Mon
        assert cal.prev_trade_date(date(2024, 1, 7)) == date(2024, 1, 5)  # Sun→Fri

    def test_trade_dates_between(self, tmp_data_dir):
        cal = TradingCalendar(data_dir=tmp_data_dir)
        cal._generate_fallback()
        cal._loaded = True

        dates = cal.trade_dates_between(date(2024, 1, 1), date(2024, 1, 5))
        # Mon-Fri = 5 days
        assert len(dates) == 5

    def test_shift_out_of_range(self, tmp_data_dir):
        cal = TradingCalendar(data_dir=tmp_data_dir)
        cal._generate_fallback()
        cal._loaded = True

        with pytest.raises(ValueError):
            cal.shift_trade_days(date(2026, 12, 31), 10)  # beyond range

    def test_trade_date_count(self, tmp_data_dir):
        cal = TradingCalendar(data_dir=tmp_data_dir)
        cal._generate_fallback()
        cal._loaded = True

        # 2020-2026: ~7 years × ~250 trading days ≈ 1750+ (weekdays only)
        assert cal.trade_date_count > 1500


@pytest.mark.network
class TestTradingCalendarLive:
    """Live calendar tests — require network (AKShare)."""

    def test_fetch_from_akshare(self, tmp_data_dir):
        """Fetch real calendar from AKShare and verify key dates."""
        cal = TradingCalendar(data_dir=tmp_data_dir)
        # Delete any cache to force fetch
        cache = tmp_data_dir / "metadata" / "trading_calendar.parquet"
        if cache.exists():
            cache.unlink()
        cal._fetch_and_cache()
        cal._loaded = True

        # Known holidays (should NOT be trading days)
        assert not cal.is_trade_date(date(2024, 1, 1))    # New Year
        assert not cal.is_trade_date(date(2024, 2, 12))   # Spring Festival
        assert not cal.is_trade_date(date(2024, 10, 1))   # National Day

        # Known trading days (should be trading days)
        assert cal.is_trade_date(date(2024, 1, 2))        # First trading day
        assert cal.is_trade_date(date(2024, 12, 31))      # Last trading day

        # Cache should be written
        assert cache.exists()

    def test_spring_festival_boundary(self, tmp_data_dir):
        """Spring Festival 2024: Feb 9-17 closed, Feb 8 last day, Feb 19 first day."""
        cal = TradingCalendar(data_dir=tmp_data_dir)
        cache = tmp_data_dir / "metadata" / "trading_calendar.parquet"
        if cache.exists():
            cache.unlink()
        cal._fetch_and_cache()
        cal._loaded = True

        # Feb 8 (Thu) should be trading day
        assert cal.is_trade_date(date(2024, 2, 8))
        # Feb 9-17 all closed
        for d in range(9, 18):
            assert not cal.is_trade_date(date(2024, 2, d)), f"Feb {d} should be closed"
        # Feb 19 (Mon) first trading day after
        assert cal.is_trade_date(date(2024, 2, 19))
