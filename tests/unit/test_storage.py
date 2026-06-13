"""Tests for RawStore and StandardNormalizer."""

import uuid
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

from etf_quant_lab.storage.raw_store import RawSnapshotStore, RawSnapshot
from etf_quant_lab.storage.normalizer import StandardNormalizer


class TestRawSnapshotStore:
    """Raw snapshot store unit tests."""

    @pytest.fixture
    def store(self, tmp_path):
        return RawSnapshotStore(data_dir=tmp_path)

    @pytest.fixture
    def sample_df(self):
        return pd.DataFrame({
            "日期": ["2024-01-02", "2024-01-03"],
            "开盘": [3.5, 3.46],
            "最高": [3.51, 3.47],
            "最低": [3.45, 3.43],
            "收盘": [3.46, 3.44],
            "成交量": [1000000, 2000000],
            "成交额": [3500000, 6900000],
        })

    def test_save_and_load(self, store, sample_df):
        """Save a snapshot and load it back."""
        snap = store.save(
            provider="akshare",
            entity="daily_bars",
            symbol="SH.510300",
            df=sample_df,
        )

        # Load back
        loaded = store.load(
            snapshot_id=snap.snapshot_id,
            provider="akshare",
            entity="daily_bars",
            symbol="SH.510300",
        )
        assert len(loaded) == 2
        assert loaded["收盘"].iloc[0] == 3.46

    def test_snapshot_metadata(self, store, sample_df):
        snap = store.save(
            provider="akshare",
            entity="daily_bars",
            symbol="SH.510300",
            df=sample_df,
        )
        assert snap.provider == "akshare"
        assert snap.symbol == "SH.510300"
        assert snap.row_count == 2
        assert len(snap.snapshot_id) == 12  # hex uuid
        assert len(snap.response_hash) == 16

    def test_immutable(self, store, sample_df):
        """Loading and re-saving should not affect original."""
        snap1 = store.save(provider="akshare", entity="test", symbol="A", df=sample_df)

        # Modify the dataframe in memory and save again
        df2 = sample_df.copy()
        df2["收盘"] = [99.0, 99.0]
        snap2 = store.save(provider="akshare", entity="test", symbol="A", df=df2)

        # Original snapshot should be unchanged
        loaded1 = store.load(snap1.snapshot_id, "akshare", "test", "A")
        assert loaded1["收盘"].iloc[0] == 3.46  # original value

        # New snapshot has new values
        loaded2 = store.load(snap2.snapshot_id, "akshare", "test", "A")
        assert loaded2["收盘"].iloc[0] == 99.0

    def test_list_snapshots(self, store, sample_df):
        store.save(provider="akshare", entity="daily_bars", symbol="SH.510300", df=sample_df)
        store.save(provider="akshare", entity="daily_bars", symbol="SH.510050", df=sample_df)

        all_snaps = store.list_snapshots()
        assert len(all_snaps) == 2

        filtered = store.list_snapshots(symbol="SH.510300")
        assert len(filtered) == 1


class TestNormalizer:
    """Standard normalizer unit tests."""

    @pytest.fixture
    def normalizer(self):
        return StandardNormalizer()

    @pytest.fixture
    def raw_akshare_df(self):
        return pd.DataFrame({
            "日期": ["2024-01-02", "2024-01-03"],
            "开盘": [3.50, 3.46],
            "最高": [3.51, 3.47],
            "最低": [3.45, 3.43],
            "收盘": [3.46, 3.44],
            "成交量": [1000000, 2000000],
            "成交额": [3500000.0, 6900000.0],
        })

    def test_normalize_basic(self, normalizer, raw_akshare_df):
        result = normalizer.normalize_daily_bars(
            raw_akshare_df,
            provider="akshare",
            available_at=datetime(2024, 1, 2, 20, 0),
        )
        assert list(result.columns) == [
            "trade_date", "open", "high", "low", "close", "volume", "amount", "available_at"
        ]
        assert result["trade_date"].iloc[0] == date(2024, 1, 2)
        assert result["close"].iloc[0] == 3.46
        assert result["volume"].iloc[0] == 1000000
        assert result["available_at"].iloc[0] == datetime(2024, 1, 2, 20, 0)

    def test_normalize_sorts_by_date(self, normalizer):
        """Unordered input should be sorted by trade_date."""
        raw = pd.DataFrame({
            "日期": ["2024-01-05", "2024-01-02", "2024-01-10"],
            "开盘": [3.0, 1.0, 5.0],
            "最高": [3.0, 1.0, 5.0],
            "最低": [3.0, 1.0, 5.0],
            "收盘": [3.0, 1.0, 5.0],
            "成交量": [100, 200, 300],
            "成交额": [300, 200, 500],
        })
        result = normalizer.normalize_daily_bars(raw)
        assert result["trade_date"].iloc[0] == date(2024, 1, 2)
        assert result["trade_date"].iloc[-1] == date(2024, 1, 10)

    def test_diff_no_changes(self, normalizer):
        """Identical overlapping data should produce empty diff."""
        old = pd.DataFrame({
            "trade_date": [date(2024, 1, 2)],
            "open": [3.5], "high": [3.6], "low": [3.4],
            "close": [3.5], "volume": [100], "amount": [350],
        })
        new = old.copy()
        diff = normalizer.diff_overlap(old, new)
        assert len(diff) == 0

    def test_diff_detects_change(self, normalizer):
        """Changed close price should be detected."""
        old = pd.DataFrame({
            "trade_date": [date(2024, 1, 2)],
            "open": [3.5], "high": [3.6], "low": [3.4],
            "close": [3.5], "volume": [100], "amount": [350],
        })
        new = old.copy()
        new["close"] = [3.8]  # changed!
        diff = normalizer.diff_overlap(old, new)
        assert len(diff) > 0

    def test_diff_empty_inputs(self, normalizer):
        """Empty DataFrames should not crash."""
        empty = pd.DataFrame()
        df = pd.DataFrame({"trade_date": [date(2024, 1, 2)], "close": [1.0]})
        assert len(normalizer.diff_overlap(empty, df)) == 0
        assert len(normalizer.diff_overlap(df, empty)) == 0
