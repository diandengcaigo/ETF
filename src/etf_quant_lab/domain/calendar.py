"""Trading calendar for A-share market (SSE/SZSE).

Provides trading day detection, date arithmetic (shift by N trading days),
and calendar caching. Primary source is AKShare's tool_trade_date_hist_sina,
with a local Parquet cache for offline use.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Set

import pandas as pd

from loguru import logger


class TradingCalendar:
    """SSE/SZSE trading calendar.

    Loads trading days from a local cache or fetches from AKShare.
    Supports date queries and trading-day arithmetic.

    Usage:
        cal = TradingCalendar(data_dir=Path("data"))
        cal.is_trade_date(date(2024, 1, 1))     # False (New Year)
        cal.shift_trade_days(date(2024, 1, 2), 5)  # 5 trading days forward
    """

    def __init__(
        self,
        data_dir: Path = Path("data"),
        cache_name: str = "trading_calendar.parquet",
    ) -> None:
        self._data_dir = data_dir
        self._cache_path = data_dir / "metadata" / cache_name
        self._trade_dates: Set[date] = set()
        self._trade_dates_sorted: list[date] = []
        self._loaded = False

    # ---- public API ----

    def ensure_loaded(self) -> None:
        """Load calendar if not already loaded."""
        if not self._loaded:
            self._load()

    def is_trade_date(self, d: date) -> bool:
        """Check if a date is a trading day."""
        self.ensure_loaded()
        return d in self._trade_dates

    def shift_trade_days(self, d: date, n: int) -> date:
        """Shift a date forward (n > 0) or backward (n < 0) by N trading days.

        If d is not a trading day, starts from the nearest trading day in the
        shift direction. For n=0, returns the nearest trading day (forward).
        """
        self.ensure_loaded()
        if not self._trade_dates_sorted:
            raise ValueError("Trading calendar is empty")

        sorted_dates = self._trade_dates_sorted

        if n >= 0:
            # Find first trading day >= d
            idx = 0
            for i, td in enumerate(sorted_dates):
                if td >= d:
                    idx = i
                    break
            else:
                raise ValueError(f"No trading day on or after {d}")
            target_idx = idx + n
        else:
            # Find last trading day <= d
            idx = len(sorted_dates) - 1
            for i in range(len(sorted_dates) - 1, -1, -1):
                if sorted_dates[i] <= d:
                    idx = i
                    break
            else:
                raise ValueError(f"No trading day on or before {d}")
            target_idx = idx + n  # n is negative

        if target_idx < 0 or target_idx >= len(sorted_dates):
            raise ValueError(
                f"Shift {n} days from {d} goes out of calendar range "
                f"[{sorted_dates[0]}, {sorted_dates[-1]}]"
            )
        return sorted_dates[target_idx]

    def next_trade_date(self, d: date) -> date:
        """Next trading day on or after d."""
        return self.shift_trade_days(d, 0)

    def prev_trade_date(self, d: date) -> date:
        """Previous trading day strictly before d."""
        self.ensure_loaded()
        for td in reversed(self._trade_dates_sorted):
            if td < d:
                return td
        raise ValueError(f"No trading day before {d}")

    def trade_dates_between(self, start: date, end: date) -> list[date]:
        """All trading days in [start, end] inclusive."""
        self.ensure_loaded()
        return [d for d in self._trade_dates_sorted if start <= d <= end]

    # ---- loading ----

    def _load(self) -> None:
        """Load trading calendar from cache or fetch from AKShare."""
        if self._try_load_cache():
            self._loaded = True
            return

        logger.info("Trading calendar cache not found, fetching from AKShare...")
        try:
            self._fetch_and_cache()
        except Exception as e:
            logger.warning(f"AKShare calendar fetch failed: {e}")
            # Fallback: generate a simple calendar (Mon-Fri, excluding known holidays)
            logger.warning("Using fallback weekday-only calendar (no holiday exclusion)")
            self._generate_fallback()

        self._loaded = True

    def _try_load_cache(self) -> bool:
        """Try to load calendar from Parquet cache. Returns True on success."""
        if not self._cache_path.exists():
            return False
        try:
            df = pd.read_parquet(self._cache_path)
            if "trade_date" not in df.columns or len(df) == 0:
                return False
            self._set_trade_dates(df["trade_date"].tolist())
            logger.info(f"Loaded {len(self._trade_dates)} trading days from cache")
            return True
        except Exception as e:
            logger.warning(f"Failed to load calendar cache: {e}")
            return False

    def _fetch_and_cache(self) -> None:
        """Fetch trading calendar from AKShare and cache to Parquet."""
        import akshare as ak

        df = ak.tool_trade_date_hist_sina()
        if df is None or len(df) == 0:
            raise RuntimeError("AKShare returned empty trading calendar")

        dates = []
        for _, row in df.iterrows():
            d = row["trade_date"]
            if isinstance(d, pd.Timestamp):
                d = d.date()
            dates.append(d)

        self._cache_path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame({"trade_date": dates}).to_parquet(self._cache_path, index=False)
        self._set_trade_dates(dates)
        logger.info(f"Fetched and cached {len(dates)} trading days")

    def _set_trade_dates(self, dates: list[date]) -> None:
        """Set the internal trading date collections."""
        self._trade_dates = set(dates)
        self._trade_dates_sorted = sorted(dates)

    def _generate_fallback(self) -> None:
        """Generate a basic weekday calendar (Mon-Fri) without holiday exclusion.

        This is a last-resort fallback. It misses Chinese holidays (Spring Festival,
        National Day, etc.) and is only suitable for approximate testing.
        """
        dates = []
        d = date(2020, 1, 1)
        end = date(2026, 12, 31)
        while d <= end:
            if d.weekday() < 5:  # Mon-Fri
                dates.append(d)
            d += timedelta(days=1)
        self._set_trade_dates(dates)
        logger.warning(f"Generated {len(dates)} weekday-only fallback calendar")

    @property
    def trade_date_count(self) -> int:
        """Total number of trading days loaded."""
        self.ensure_loaded()
        return len(self._trade_dates)
