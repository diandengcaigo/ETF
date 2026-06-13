"""Market data provider protocol (ABC)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

import pandas as pd


@dataclass
class HealthStatus:
    """Result of a provider health check."""

    ok: bool
    message: str = ""
    provider: str = ""
    checked_at: datetime = field(default_factory=datetime.now)
    latency_ms: float = 0.0


@dataclass
class FetchResult:
    """Result of a data fetch operation."""

    data: pd.DataFrame
    symbol: str
    start: date
    end: date
    fetched_at: datetime = field(default_factory=datetime.now)
    source_url: str = ""
    row_count: int = 0

    def __post_init__(self):
        self.row_count = len(self.data)


class MarketDataProvider(ABC):
    """Abstract base for market data providers.

    All providers must implement health_check, fetch_instruments,
    and fetch_daily_bars. Additional methods (fetch_minute_bars, etc.)
    are optional and should raise NotImplementedError by default.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider identifier (e.g. 'akshare', 'tushare')."""
        ...

    @abstractmethod
    def health_check(self) -> HealthStatus:
        """Check provider connectivity and basic functionality."""
        ...

    @abstractmethod
    def fetch_instruments(self, as_of: Optional[date] = None) -> list[dict]:
        """Fetch ETF instrument list.

        Returns a list of dicts with at minimum: symbol, name, category.
        The dict format is intentionally loose at the provider level —
        normalization to InstrumentSpec happens in the storage layer.
        """
        ...

    @abstractmethod
    def fetch_daily_bars(
        self, symbol: str, start: date, end: date
    ) -> pd.DataFrame:
        """Fetch daily OHLCV bars for a single symbol.

        Returns a DataFrame with standardized columns:
          trade_date, open, high, low, close, volume, amount
        """
        ...
