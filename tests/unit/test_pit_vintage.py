"""Tests for PIT Total Return, VintageView, and Gate A evidence."""

from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

from etf_quant_lab.domain.total_return import (
    PITTotalReturnBuilder,
    DistributionEvent,
)
from etf_quant_lab.storage.vintage_view import VintageView, GateAEvidence


class TestDistributionEvent:
    def test_create(self):
        d = DistributionEvent(
            symbol="SH.510300",
            ex_date=date(2024, 6, 15),
            pay_date=date(2024, 6, 20),
            amount_per_share=0.05,
            observed_at=datetime(2024, 6, 10, 8, 0),
        )
        assert d.symbol == "SH.510300"
        assert d.amount_per_share == 0.05


class TestPITTotalReturn:
    """Point-in-time total return computation."""

    @pytest.fixture
    def builder(self):
        return PITTotalReturnBuilder()

    @pytest.fixture
    def sample_prices(self):
        """Simple price series: 100 for 5 days."""
        return pd.DataFrame({
            "trade_date": [
                date(2024, 6, 10),
                date(2024, 6, 11),
                date(2024, 6, 12),
                date(2024, 6, 13),
                date(2024, 6, 14),
            ],
            "close": [100.0, 101.0, 102.0, 103.0, 104.0],
        })

    def test_no_dividends(self, builder, sample_prices):
        """Without dividends, total return = close price."""
        result = builder.build(
            prices=sample_prices,
            dividends=[],
            as_of=datetime(2024, 6, 30, 18, 0),
            symbol="TEST",
        )
        assert "close_total_return_pit" in result.df.columns
        pd.testing.assert_series_equal(
            result.df["close_total_return_pit"],
            result.df["close"],
            check_names=False,
        )

    def test_dividend_not_yet_observed(self, builder, sample_prices):
        """Dividend observed AFTER as_of should NOT be factored in."""
        div = DistributionEvent(
            symbol="TEST",
            ex_date=date(2024, 6, 12),
            pay_date=date(2024, 6, 18),
            amount_per_share=1.0,  # 1% dividend
            observed_at=datetime(2024, 6, 20, 8, 0),  # observed AFTER cutoff
        )
        result = builder.build(
            prices=sample_prices,
            dividends=[div],
            as_of=datetime(2024, 6, 15, 18, 0),  # cutoff before observation
            symbol="TEST",
        )
        # Should be same as close (dividend not yet known)
        pd.testing.assert_series_equal(
            result.df["close_total_return_pit"],
            result.df["close"],
            check_names=False,
        )

    def test_dividend_factored_in(self, builder, sample_prices):
        """Dividend observed BEFORE as_of should be factored in after ex_date."""
        div = DistributionEvent(
            symbol="TEST",
            ex_date=date(2024, 6, 12),
            pay_date=date(2024, 6, 18),
            amount_per_share=1.0,  # 1% dividend
            observed_at=datetime(2024, 6, 10, 8, 0),  # observed BEFORE cutoff
        )
        result = builder.build(
            prices=sample_prices,
            dividends=[div],
            as_of=datetime(2024, 6, 30, 18, 0),
            symbol="TEST",
        )

        # Before ex_date: same as close
        before = result.df[result.df["trade_date"] < date(2024, 6, 12)]
        for _, row in before.iterrows():
            assert row["close_total_return_pit"] == row["close"]

        # On and after ex_date: adjusted upward
        after = result.df[result.df["trade_date"] >= date(2024, 6, 12)]
        for _, row in after.iterrows():
            # Dividend yield on ex_date uses close on ex_date (June 12 = 102.0)
            expected = row["close"] * (1.0 + 1.0 / 102.0)
            assert abs(row["close_total_return_pit"] - expected) < 1e-4

    def test_different_as_of_different_result(self, builder, sample_prices):
        """Same data, different as_of → different adjusted values."""
        div = DistributionEvent(
            symbol="TEST",
            ex_date=date(2024, 6, 12),
            pay_date=date(2024, 6, 18),
            amount_per_share=1.0,
            observed_at=datetime(2024, 6, 11, 8, 0),
        )
        r1 = builder.build(sample_prices, [div], as_of=datetime(2024, 6, 10, 18, 0))
        r2 = builder.build(sample_prices, [div], as_of=datetime(2024, 6, 30, 18, 0))

        # r1 (as_of before observation): no dividend factored
        # r2 (as_of after observation): dividend factored
        after_ex_date = date(2024, 6, 12)
        v1 = r1.df[r1.df["trade_date"] == after_ex_date]["close_total_return_pit"].iloc[0]
        v2 = r2.df[r2.df["trade_date"] == after_ex_date]["close_total_return_pit"].iloc[0]
        assert v1 != v2  # Different because different as_of

    def test_empty_prices(self, builder):
        result = builder.build(
            prices=pd.DataFrame(),
            dividends=[],
            as_of=datetime.now(),
        )
        assert len(result.df) == 0

    def test_verification_hash(self, builder, sample_prices):
        """Same inputs should produce same verification hash."""
        r1 = builder.build(sample_prices, [], as_of=datetime(2024, 6, 30, 18, 0))
        r2 = builder.build(sample_prices, [], as_of=datetime(2024, 6, 30, 18, 0))
        assert r1.verification_hash == r2.verification_hash


class TestVintageView:
    """Vintage-aware data reading."""

    def test_no_data_file(self, tmp_path):
        view = VintageView(data_dir=tmp_path)
        bars = view.get_bars("SH.510300", as_of=datetime.now())
        assert len(bars) == 0

    def test_pit_filter(self, tmp_path):
        """Only rows with available_at ≤ as_of should be returned."""
        # Create test data
        norm_dir = tmp_path / "normalized" / "daily_bars"
        norm_dir.mkdir(parents=True)

        df = pd.DataFrame({
            "trade_date": [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)],
            "close": [100.0, 101.0, 102.0],
            "available_at": [
                datetime(2024, 1, 2, 20, 0),
                datetime(2024, 1, 3, 20, 0),
                datetime(2024, 1, 5, 20, 0),  # Available after as_of!
            ],
        })
        df.to_parquet(norm_dir / "SH.510300.parquet")

        view = VintageView(data_dir=tmp_path)
        # as_of = Jan 4: should NOT include Jan 4 row (available Jan 5)
        bars = view.get_bars("SH.510300", as_of=datetime(2024, 1, 4, 18, 0))
        assert len(bars) == 2  # Only Jan 2 and Jan 3
        assert bars["trade_date"].max() == date(2024, 1, 3)

    def test_date_range_filter(self, tmp_path):
        """Start/end filters should work."""
        norm_dir = tmp_path / "normalized" / "daily_bars"
        norm_dir.mkdir(parents=True)

        df = pd.DataFrame({
            "trade_date": [date(2024, 1, 2), date(2024, 1, 15), date(2024, 1, 31)],
            "close": [100.0, 101.0, 102.0],
            "available_at": [datetime(2024, 1, 2, 20, 0)] * 3,
        })
        df.to_parquet(norm_dir / "SH.510300.parquet")

        view = VintageView(data_dir=tmp_path)
        bars = view.get_bars(
            "SH.510300",
            as_of=datetime(2024, 2, 1, 18, 0),
            start=date(2024, 1, 10),
            end=date(2024, 1, 20),
        )
        assert len(bars) == 1
        assert bars["trade_date"].iloc[0] == date(2024, 1, 15)


class TestGateAEvidence:
    """Gate A evidence generation."""

    def test_generate_bitemporal_report(self, tmp_path):
        gate = GateAEvidence(artifacts_dir=tmp_path)
        path = gate.generate_bitemporal_report(
            symbol="SH.510300",
            as_of=datetime(2024, 6, 30, 18, 0),
            total_records=100,
            visible_records=95,
            rejected_future=0,
        )
        assert path.exists()
        import json
        with open(path) as f:
            data = json.load(f)
        assert data["results"]["consistency_passed"] is True

    def test_generate_snapshot_bundle_report(self, tmp_path):
        gate = GateAEvidence(artifacts_dir=tmp_path)
        path = gate.generate_snapshot_bundle_report(
            bundle_id="test_bundle",
            component_count=6,
            all_present=True,
            watermark=datetime(2024, 6, 30, 18, 0),
        )
        assert path.exists()

    def test_generate_pit_reconciliation_report(self, tmp_path):
        gate = GateAEvidence(artifacts_dir=tmp_path)
        path = gate.generate_pit_reconciliation_report(
            symbol="SH.510300",
            as_of=datetime(2024, 6, 30, 18, 0),
            as_known_then_rows=100,
            latest_restated_rows=100,
            diff_count=0,
        )
        assert path.exists()

    def test_generate_fullpass(self, tmp_path):
        gate = GateAEvidence(artifacts_dir=tmp_path)
        checks = {
            "bitemporal_consistency": True,
            "snapshot_bundle": True,
            "pit_total_return": True,
        }
        path = gate.generate_fullpass_checklist(checks)
        import json
        with open(path) as f:
            data = json.load(f)
        assert data["all_passed"] is True

    def test_fullpass_fails_on_any_failure(self, tmp_path):
        gate = GateAEvidence(artifacts_dir=tmp_path)
        checks = {
            "bitemporal_consistency": True,
            "snapshot_bundle": False,  # FAIL
            "pit_total_return": True,
        }
        path = gate.generate_fullpass_checklist(checks)
        import json
        with open(path) as f:
            data = json.load(f)
        assert data["all_passed"] is False
