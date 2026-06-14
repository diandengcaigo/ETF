"""DuckDB View — read-only query layer over Parquet files.

Creates DuckDB views over normalized Parquet data for fast SQL queries.
Follows D2 decision: only CREATE VIEW, never CREATE TABLE.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd


class DuckDBView:
    """Read-only DuckDB view over normalized Parquet data.

    Usage:
        view = DuckDBView(data_dir=Path("data"))
        view.ensure_views()
        bars = view.get_bars("SH.510300", date(2024, 1, 1), date(2024, 6, 30))
    """

    def __init__(self, data_dir: Path = Path("data")) -> None:
        self._data_dir = data_dir
        self._normalized_dir = data_dir / "normalized" / "daily_bars"
        self._conn = None

    @property
    def conn(self):
        """Lazy-init DuckDB connection."""
        if self._conn is None:
            import duckdb
            self._conn = duckdb.connect()
            self._conn.execute("SET enable_progress_bar = false")
        return self._conn

    @property
    def is_available(self) -> bool:
        """Check if normalized data exists."""
        return self._normalized_dir.exists() and any(
            self._normalized_dir.glob("*.parquet")
        )

    def ensure_views(self) -> None:
        """Create DuckDB views over normalized data.

        Creates:
          - daily_bars: SELECT * FROM read_parquet('data/normalized/daily_bars/*.parquet')
        """
        if not self.is_available:
            return

        self.conn.execute(f"""
            CREATE OR REPLACE VIEW daily_bars AS
            SELECT * FROM read_parquet('{self._normalized_dir}/*.parquet')
        """)

    def get_bars(
        self,
        symbol: str,
        start: date,
        end: date,
        as_of: Optional[datetime] = None,
    ) -> pd.DataFrame:
        """Query daily bars via DuckDB with PIT constraint.

        Args:
            symbol: ETF symbol (e.g., 'SH.510300')
            start: Start date
            end: End date
            as_of: Optional PIT cutoff

        Returns:
            DataFrame with columns: trade_date, open, high, low, close, volume, amount
        """
        self.ensure_views()

        query = f"""
            SELECT trade_date, open, high, low, close, volume, amount
            FROM daily_bars
            WHERE symbol = '{symbol}'
              AND trade_date >= '{start.isoformat()}'
              AND trade_date <= '{end.isoformat()}'
        """

        if as_of is not None and "available_at" in self._get_columns():
            query += f" AND available_at <= '{as_of.isoformat()}'"

        query += " ORDER BY trade_date"

        try:
            return self.conn.execute(query).df()
        except Exception:
            return pd.DataFrame()

    def _get_columns(self) -> list[str]:
        """Get columns of the daily_bars view."""
        try:
            result = self.conn.execute("DESCRIBE daily_bars").fetchall()
            return [r[0] for r in result]
        except Exception:
            return []

    def run_query(self, sql: str) -> pd.DataFrame:
        """Run an arbitrary SQL query against views."""
        self.ensure_views()
        return self.conn.execute(sql).df()

    def benchmark(self) -> dict:
        """Simple performance benchmark: DuckDB vs pandas read_parquet."""
        import time

        if not self.is_available:
            return {"error": "No normalized data available"}

        # DuckDB query
        t0 = time.monotonic()
        self.ensure_views()
        result_db = self.conn.execute(
            "SELECT COUNT(*) as n FROM daily_bars"
        ).fetchone()
        duckdb_time = time.monotonic() - t0

        # pandas fallback
        t0 = time.monotonic()
        frames = [pd.read_parquet(f) for f in self._normalized_dir.glob("*.parquet")]
        _ = pd.concat(frames, ignore_index=True)  # measure read time
        pandas_time = time.monotonic() - t0

        return {
            "total_rows": result_db[0] if result_db else 0,
            "duckdb_seconds": round(duckdb_time, 4),
            "pandas_seconds": round(pandas_time, 4),
            "speedup": round(pandas_time / duckdb_time, 1) if duckdb_time > 0 else 0,
        }

    def close(self) -> None:
        """Close DuckDB connection."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None
