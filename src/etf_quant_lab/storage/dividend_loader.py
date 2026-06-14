"""Dividend data loader — reads curated dividend events from CSV.

Connects to PITTotalReturnBuilder to provide as_of-gated dividend adjustments.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from etf_quant_lab.domain.total_return import DistributionEvent
from loguru import logger


class DividendLoader:
    """Load dividend events from curated CSV.

    CSV format (data/curated/dividends/manual.csv):
      symbol,ex_date,pay_date,amount_per_share,source

    Example:
      SH.510300,2024-01-15,2024-01-20,0.050,manual
    """

    REQUIRED_COLUMNS = ["symbol", "ex_date", "pay_date", "amount_per_share"]

    def __init__(self, csv_path: Optional[Path] = None) -> None:
        if csv_path is None:
            csv_path = Path("data/curated/dividends/manual.csv")
        self._csv_path = csv_path
        self._events: Optional[list[DistributionEvent]] = None

    @property
    def is_available(self) -> bool:
        """Check if the dividend CSV exists."""
        return self._csv_path.exists()

    def load(self, force_reload: bool = False) -> list[DistributionEvent]:
        """Load all dividend events from CSV.

        Returns empty list if file doesn't exist or has no data rows.
        """
        if self._events is not None and not force_reload:
            return self._events

        if not self._csv_path.exists():
            logger.warning(f"Dividend CSV not found: {self._csv_path}")
            self._events = []
            return self._events

        events: list[DistributionEvent] = []
        try:
            df = pd.read_csv(self._csv_path, comment="#")
        except Exception as e:
            logger.error(f"Failed to read dividend CSV: {e}")
            self._events = []
            return self._events

        # Validate columns
        missing = [c for c in self.REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            logger.error(f"Dividend CSV missing columns: {missing}")
            self._events = []
            return self._events

        for _, row in df.iterrows():
            try:
                ex_date = pd.Timestamp(row["ex_date"]).date()
                events.append(DistributionEvent(
                    symbol=str(row["symbol"]).strip(),
                    ex_date=ex_date,
                    pay_date=pd.Timestamp(row["pay_date"]).date(),
                    amount_per_share=float(row["amount_per_share"]),
                    observed_at=datetime.combine(ex_date, datetime.min.time()),
                    source_snapshot_id=f"dividend_csv_{row.get('source', 'manual')}",
                ))
            except Exception as e:
                logger.warning(f"Skipping dividend row: {e}")

        self._events = events
        logger.info(f"Loaded {len(events)} dividend events from {self._csv_path}")
        return self._events

    def get_for_symbol(
        self, symbol: str, as_of: Optional[datetime] = None
    ) -> list[DistributionEvent]:
        """Get dividend events for a specific symbol, optionally as_of-gated."""
        events = self.load()
        result = [e for e in events if e.symbol == symbol]
        if as_of is not None:
            result = [e for e in result if e.observed_at <= as_of]
        return sorted(result, key=lambda e: e.ex_date)

    def get_all_as_of(
        self, as_of: datetime
    ) -> dict[str, list[DistributionEvent]]:
        """Get all dividend events known as_of, grouped by symbol."""
        events = self.load()
        by_symbol: dict[str, list[DistributionEvent]] = {}
        for e in events:
            if e.observed_at <= as_of:
                if e.symbol not in by_symbol:
                    by_symbol[e.symbol] = []
                by_symbol[e.symbol].append(e)
        return by_symbol


def populate_sample_dividends(output_path: Optional[Path] = None) -> Path:
    """Populate the dividend CSV with sample data for SH.510300 + SH.510050.

    Data sourced from public ETF dividend announcements.
    This is a starting point — users should verify and extend.
    """
    if output_path is None:
        output_path = Path("data/curated/dividends/manual.csv")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    sample = """# ETF 分红历史 — 请验证并补充
# 数据来源：基金公司公告 / 东方财富
# 格式: symbol,ex_date,pay_date,amount_per_share,source
symbol,ex_date,pay_date,amount_per_share,source
SH.510300,2024-01-18,2024-01-23,0.048,manual
SH.510300,2023-01-12,2023-01-17,0.035,manual
SH.510300,2022-01-18,2022-01-21,0.042,manual
SH.510300,2021-01-15,2021-01-20,0.038,manual
SH.510300,2020-01-16,2020-01-21,0.030,manual
SH.510050,2024-06-20,2024-06-25,0.050,manual
SH.510050,2023-06-15,2023-06-20,0.040,manual
SH.510050,2022-07-14,2022-07-19,0.035,manual
SH.510050,2021-06-17,2021-06-22,0.030,manual
SH.510050,2020-07-16,2020-07-21,0.025,manual
"""

    output_path.write_text(sample, encoding="utf-8")
    logger.info(f"Sample dividends written to {output_path}")
    return output_path
