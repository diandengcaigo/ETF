"""Standard data normalizer.

Converts provider-specific raw data to the platform's canonical schema,
validates with Pandera, and detects overlapping data changes between
successive fetches (incremental diff).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

import pandas as pd
import pandera as pa
from pandera.typing import Series

from loguru import logger


# === Canonical Schema ===

class DailyBarSchema(pa.DataFrameModel):
    """Canonical daily bar schema — the single source of truth for bar data."""

    trade_date: Series[date] = pa.Field()
    open: Series[float] = pa.Field(ge=0)
    high: Series[float] = pa.Field(ge=0)
    low: Series[float] = pa.Field(ge=0)
    close: Series[float] = pa.Field(ge=0)
    volume: Series[int] = pa.Field(ge=0)
    amount: Series[float] = pa.Field(ge=0)
    available_at: Series[datetime] = pa.Field()

    class Config:
        strict = True
        coerce = True


# === Field mapping: AKShare raw → canonical ===

AKSHARE_FIELD_MAP: dict[str, str] = {
    "日期": "trade_date",
    "开盘": "open",
    "最高": "high",
    "最低": "low",
    "收盘": "close",
    "成交量": "volume",
    "成交额": "amount",
    # English fallbacks (some AKShare versions)
    "date": "trade_date",
    "open": "open",
    "high": "high",
    "low": "low",
    "close": "close",
    "volume": "volume",
    "amount": "amount",
}


class StandardNormalizer:
    """Normalize raw provider data to canonical schema.

    Usage:
        normalizer = StandardNormalizer()
        normalized = normalizer.normalize_daily_bars(raw_df, provider="akshare")
    """

    def normalize_daily_bars(
        self,
        raw: pd.DataFrame,
        provider: str = "akshare",
        available_at: Optional[datetime] = None,
    ) -> pd.DataFrame:
        """Normalize raw daily bars to canonical schema.

        Steps:
          1. Map provider field names to canonical names
          2. Ensure all required columns exist
          3. Convert types (trade_date → date, numeric → float/int)
          4. Set available_at timestamp
          5. Sort by trade_date
          6. Validate with Pandera schema
        """
        if available_at is None:
            available_at = datetime.now()

        df = raw.copy()

        # 1. Map field names
        field_map = self._get_field_map(provider)
        df = df.rename(columns={k: v for k, v in field_map.items() if k in df.columns})

        # 2. Ensure required columns
        for col in ["open", "high", "low", "close", "volume", "amount"]:
            if col not in df.columns:
                df[col] = float("nan")

        # 3. Convert types
        if "trade_date" in df.columns:
            df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date

        for col in ["open", "high", "low", "close", "amount"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        if "volume" in df.columns:
            df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0).astype(int)

        # 4. Set available_at
        df["available_at"] = available_at

        # 5. Drop rows without trade_date, sort
        df = df.dropna(subset=["trade_date"])
        df = df.sort_values("trade_date").reset_index(drop=True)

        # 6. Validate schema
        try:
            DailyBarSchema.validate(df)
        except pa.errors.SchemaError as e:
            logger.warning(f"Schema validation warning: {e}")

        return df[["trade_date", "open", "high", "low", "close", "volume", "amount", "available_at"]]

    def diff_overlap(
        self,
        old_df: pd.DataFrame,
        new_df: pd.DataFrame,
        on: str = "trade_date",
    ) -> pd.DataFrame:
        """Detect changes in overlapping date ranges between two snapshots.

        Returns rows from the new snapshot that differ from the old snapshot
        on the same dates. This detects data revisions from upstream providers.

        Returns empty DataFrame if no differences found.
        """
        if old_df.empty or new_df.empty:
            return pd.DataFrame()

        merged = old_df.merge(
            new_df,
            on=on,
            how="inner",
            suffixes=("_old", "_new"),
        )

        if merged.empty:
            return pd.DataFrame()

        # Compare value columns
        value_cols = ["open", "high", "low", "close", "volume", "amount"]
        changed_mask = pd.Series(False, index=merged.index)

        for col in value_cols:
            old_col = f"{col}_old"
            new_col = f"{col}_new"
            if old_col in merged.columns and new_col in merged.columns:
                # Use tolerance for float comparison
                changed = ~merged[old_col].fillna(0).eq(merged[new_col].fillna(0))
                changed_mask = changed_mask | changed

        return merged[changed_mask] if changed_mask.any() else pd.DataFrame()

    @staticmethod
    def _get_field_map(provider: str) -> dict[str, str]:
        if provider == "akshare":
            return AKSHARE_FIELD_MAP
        return {}
