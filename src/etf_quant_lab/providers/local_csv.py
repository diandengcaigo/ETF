"""Local CSV data provider — reads from manually curated CSV files.

Fallback when all online APIs are unavailable. 
Reads from: data/curated/manual_bars.csv

CSV format:
  symbol,trade_date,open,high,low,close,volume,amount
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Optional

import pandas as pd

from etf_quant_lab.providers.protocol import MarketDataProvider, HealthStatus


class LocalCSVProvider(MarketDataProvider):
    """Read market data from local CSV files.

    Usage:
        provider = LocalCSVProvider(Path("data/curated/manual_bars.csv"))
        df = provider.fetch_daily_bars("SH.510300", date(2024,1,1), date(2024,6,30))
    """

    def __init__(self, csv_path: Optional[Path] = None) -> None:
        if csv_path is None:
            csv_path = Path("data/curated/manual_bars.csv")
        self._csv_path = csv_path
        self._df: Optional[pd.DataFrame] = None

    @property
    def name(self) -> str:
        return "local_csv"

    @property
    def is_available(self) -> bool:
        return self._csv_path.exists()

    def health_check(self) -> HealthStatus:
        if not self.is_available:
            return HealthStatus(ok=False, message=f"CSV not found: {self._csv_path}", provider=self.name)
        try:
            self._load()
            return HealthStatus(ok=True, message=f"Loaded {len(self._df)} rows", provider=self.name)
        except Exception as e:
            return HealthStatus(ok=False, message=str(e), provider=self.name)

    def fetch_instruments(self, as_of: Optional[date] = None) -> list[dict]:
        self._load()
        symbols = sorted(self._df["symbol"].unique())
        return [{"symbol": s, "name": s, "category": "EQUITY_ETF", "source": "local_csv"} for s in symbols]

    def fetch_daily_bars(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        self._load()
        mask = (
            (self._df["symbol"] == symbol)
            & (self._df["trade_date"] >= pd.Timestamp(start))
            & (self._df["trade_date"] <= pd.Timestamp(end))
        )
        result = self._df[mask].copy()
        if result.empty:
            return pd.DataFrame(columns=["trade_date", "open", "high", "low", "close", "volume", "amount"])
        return result[["trade_date", "open", "high", "low", "close", "volume", "amount"]].sort_values("trade_date")

    def _load(self) -> None:
        if self._df is not None:
            return
        df = pd.read_csv(self._csv_path, comment="#")
        df["trade_date"] = pd.to_datetime(df["trade_date"])
        self._df = df


def export_synthetic_to_csv(df: pd.DataFrame, output_path: Optional[Path] = None) -> Path:
    """Export synthetic DataFrame to CSV for LocalCSVProvider."""
    if output_path is None:
        output_path = Path("data/curated/manual_bars.csv")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False)
    return output_path
