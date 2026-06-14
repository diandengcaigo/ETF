"""Supplemental tests for Sprint 5 — bitemporal boundaries, suspensions, dividends."""

from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from etf_quant_lab.storage.lineage_dag import LineageDAG, LineageEdge
from etf_quant_lab.risk.stop_conditions import STOPEngine, STOPCondition, STOPAction, STOPLayer
from etf_quant_lab.reporting.vintage_disclosure import DualViewReporter, VintageDisclosure
from etf_quant_lab.domain.bitemporal import BitemporalRecord, BitemporalQuery


# ================================================================
# Lineage DAG
# ================================================================

class TestLineageDAG:
    def test_record_and_retrieve(self, tmp_path):
        dag = LineageDAG(data_dir=tmp_path)
        dag.record("snap_abc", "normalized_SH.510300", "normalized_bars")
        parent = dag.get_lineage("normalized_SH.510300")
        assert parent == "snap_abc"

    def test_mark_dirty_warns(self, tmp_path):
        dag = LineageDAG(data_dir=tmp_path)
        dag.record("snap_old", "report_v1", "report")
        affected = dag.mark_dirty("snap_old")
        assert "report_v1" in affected

    def test_check_downstream(self, tmp_path):
        dag = LineageDAG(data_dir=tmp_path)
        dag.record("snap_a", "normalized_a", "normalized_bars")
        dag.record("snap_a", "feature_a", "feature")
        affected = dag.check_downstream("snap_a")
        assert len(affected) == 2

    def test_report(self, tmp_path):
        dag = LineageDAG(data_dir=tmp_path)
        dag.record("s1", "artifact1", "test")
        report = dag.to_report()
        assert report["total_edges"] == 1

    def test_persistence(self, tmp_path):
        dag1 = LineageDAG(data_dir=tmp_path)
        dag1.record("s1", "a1", "test")
        dag2 = LineageDAG(data_dir=tmp_path)  # Reload
        assert dag2.get_lineage("a1") == "s1"


# ================================================================
# STOP Conditions
# ================================================================

class TestSTOPCondition:
    def test_trigger(self):
        c = STOPCondition(
            id="D-HALT-01", name="Test", layer=STOPLayer.DATA,
            action=STOPAction.BLOCK_SIGNALS, threshold=3,
        )
        assert not c.check(2)   # Below threshold
        assert c.check(3)       # At threshold → triggered
        assert c.triggered is True

    def test_auto_resolve(self):
        c = STOPCondition(
            id="TEST", name="Auto", layer=STOPLayer.DATA,
            action=STOPAction.WARN, threshold=5, auto_resolve=True,
        )
        c.check(6)  # Trigger
        assert c.triggered
        c.check(2)  # Below threshold → auto-resolve
        assert not c.triggered

    def test_no_auto_resolve(self):
        c = STOPCondition(
            id="TEST", name="NoAuto", layer=STOPLayer.DATA,
            action=STOPAction.HARD_BLOCK, threshold=5, auto_resolve=False,
        )
        c.check(6)
        c.check(2)
        assert c.triggered  # Still triggered


class TestSTOPEngine:
    def test_load_configs(self):
        engine = STOPEngine()
        from pathlib import Path
        config_dir = Path(__file__).parent.parent.parent / "configs" / "stop_conditions"
        if config_dir.exists():
            engine.load_configs(config_dir)

    def test_register_and_check(self):
        engine = STOPEngine()
        engine.register(STOPCondition(
            id="D-HALT-01", name="Test", layer=STOPLayer.DATA,
            action=STOPAction.BLOCK_SIGNALS, threshold=3,
        ))
        assert engine.check("D-HALT-01", 1) is False
        assert engine.check("D-HALT-01", 5) is True
        assert engine.any_block_signals() is True

    def test_hard_block_detection(self):
        engine = STOPEngine()
        engine.register(STOPCondition(
            id="E-HALT-02", name="Negative Cash", layer=STOPLayer.EXECUTION,
            action=STOPAction.HARD_BLOCK, threshold=0,
        ))
        engine.check("E-HALT-02", 1)
        assert engine.any_hard_block() is True

    def test_unknown_condition(self):
        engine = STOPEngine()
        assert engine.check("NONEXISTENT", 1) is False

    def test_status_report(self):
        engine = STOPEngine()
        engine.register(STOPCondition("D-01", "Test", STOPLayer.DATA, STOPAction.WARN, threshold=5))
        report = engine.get_status_report()
        assert report["total_conditions"] == 1


# ================================================================
# Vintage Disclosure
# ================================================================

class TestVintageDisclosure:
    def test_no_difference(self):
        d = VintageDisclosure(
            symbol="TEST", as_of=datetime.now(),
            as_known_then_value=100.0, latest_restated_value=100.0,
        )
        assert d.difference_pct == 0.0
        assert not d.exceeds_threshold

    def test_above_threshold(self):
        d = VintageDisclosure(
            symbol="TEST", as_of=datetime.now(),
            as_known_then_value=102.0, latest_restated_value=100.0,
            threshold_pct=1.0,
        )
        assert d.difference_pct == 2.0
        assert d.exceeds_threshold

    def test_below_threshold(self):
        d = VintageDisclosure(
            symbol="TEST", as_of=datetime.now(),
            as_known_then_value=100.5, latest_restated_value=100.0,
            threshold_pct=1.0,
        )
        assert d.difference_pct == 0.5
        assert not d.exceeds_threshold


class TestDualViewReporter:
    def test_generate_report(self, tmp_path):
        reporter = DualViewReporter(artifacts_dir=tmp_path)
        akt = pd.DataFrame({
            "trade_date": [date(2024, 1, 2), date(2024, 1, 3)],
            "close": [100.0, 101.0],
        })
        lrt = pd.DataFrame({
            "trade_date": [date(2024, 1, 2), date(2024, 1, 3)],
            "close": [100.0, 105.0],  # Jan 3 revised up 5% → clearly exceeds 1%
        })
        path = reporter.compare(
            "SH.510300", datetime(2024, 6, 30, 18, 0), akt, lrt,
        )
        assert path.exists()
        import json
        with open(path) as f:
            data = json.load(f)
        assert data["exceeded_count"] >= 1  # Jan 3 diff > 1%


# ================================================================
# Bitemporal Boundary Tests (补充测试)
# ================================================================

class TestBitemporalBoundaries:
    """Cross-year and cross-month bitemporal edge cases."""

    def test_cross_year(self):
        """Record valid until year-end, query in new year."""
        r = BitemporalRecord.create(
            valid_from=date(2024, 1, 1),
            valid_to=date(2025, 1, 1),
            payload={"benchmark": "CSI300"},
            observed_at=datetime(2024, 1, 1, 8, 0),
        )
        # Dec 31 2024: still valid
        assert r.is_visible_at(date(2024, 12, 31))
        # Jan 1 2025: exclusive end, not valid
        assert not r.is_visible_at(date(2025, 1, 1))

    def test_cross_month(self):
        """Record valid Jan 1-31, query Feb 1."""
        r = BitemporalRecord.create(
            valid_from=date(2024, 1, 1),
            valid_to=date(2024, 2, 1),
            payload={"symbol": "TEST"},
            observed_at=datetime(2024, 1, 1, 8, 0),
        )
        assert r.is_visible_at(date(2024, 1, 31))
        assert not r.is_visible_at(date(2024, 2, 1))

    def test_same_day_boundary(self):
        """valid_from == valid_to should reject (must be strictly >)."""
        with pytest.raises(ValueError):
            BitemporalRecord(
                valid_from=date(2024, 6, 1),
                valid_to=date(2024, 6, 1),
                observed_at=datetime(2024, 6, 1, 8, 0),
                payload={},
            )

    def test_open_ended_across_years(self):
        """Open-ended record should be visible across multiple years."""
        r = BitemporalRecord.create(
            valid_from=date(2020, 1, 1),
            payload={"symbol": "SH.510300"},
            observed_at=datetime(2020, 1, 1, 8, 0),
        )
        assert r.is_visible_at(date(2021, 6, 15))
        assert r.is_visible_at(date(2025, 12, 31))


class TestSuspensionDayHandling:
    """Suspension (停牌) day edge cases."""

    def test_suspended_no_price(self):
        """If a symbol has no price data (suspended), backtest should skip it.

        This is verified in test_backtest.py — cash strategy with no trades works.
        Here we verify that the PIT query rejects a suspended symbol correctly.
        """
        records = [
            BitemporalRecord.create(
                valid_from=date(2024, 1, 1),
                valid_to=date(2024, 3, 1),  # Suspended after Feb
                payload={"symbol": "SH.510300", "status": "ACTIVE"},
                observed_at=datetime(2024, 1, 1, 8, 0),
            ),
        ]
        query = BitemporalQuery(
            business_time=date(2024, 3, 15),  # After suspension
            as_of=datetime(2024, 3, 15, 18, 0),
        )
        result = query.execute(records)
        assert result is None  # Suspended → no active record


class TestDividendExDate:
    """Dividend ex-date edge cases."""

    def test_dividend_on_ex_date(self):
        """Dividend should be factored in starting from ex_date (inclusive)."""
        from etf_quant_lab.domain.total_return import (
            PITTotalReturnBuilder, DistributionEvent,
        )

        prices = pd.DataFrame({
            "trade_date": [date(2024, 6, 10), date(2024, 6, 11), date(2024, 6, 12)],
            "close": [100.0, 101.0, 99.0],  # Ex-date drop
        })
        div = DistributionEvent(
            symbol="TEST",
            ex_date=date(2024, 6, 12),
            pay_date=date(2024, 6, 20),
            amount_per_share=2.0,  # ~2% dividend
            observed_at=datetime(2024, 6, 10, 8, 0),
        )
        builder = PITTotalReturnBuilder()
        result = builder.build(
            prices, [div], as_of=datetime(2024, 6, 30, 18, 0), symbol="TEST",
        )

        # June 10: before ex-date, no adjustment
        row10 = result.df[result.df["trade_date"] == date(2024, 6, 10)]
        assert row10["close_total_return_pit"].iloc[0] == 100.0

        # June 12: on ex-date, adjusted
        row12 = result.df[result.df["trade_date"] == date(2024, 6, 12)]
        expected = 99.0 * (1.0 + 2.0 / 99.0)  # 101.0
        assert row12["close_total_return_pit"].iloc[0] == pytest.approx(101.0)

    def test_observed_after_ex_date(self):
        """Dividend observed after ex_date should NOT be factored for earlier as_of."""
        from etf_quant_lab.domain.total_return import (
            PITTotalReturnBuilder, DistributionEvent,
        )
        prices = pd.DataFrame({
            "trade_date": [date(2024, 6, 10), date(2024, 6, 11), date(2024, 6, 12)],
            "close": [100.0, 101.0, 99.0],
        })
        div = DistributionEvent(
            symbol="TEST",
            ex_date=date(2024, 6, 12),
            pay_date=date(2024, 6, 20),
            amount_per_share=2.0,
            observed_at=datetime(2024, 6, 15, 8, 0),  # Observed AFTER ex_date
        )
        builder = PITTotalReturnBuilder()
        # as_of June 11: dividend not yet observed
        result = builder.build(
            prices, [div], as_of=datetime(2024, 6, 11, 18, 0), symbol="TEST",
        )
        # All values should be unadjusted
        for _, row in result.df.iterrows():
            assert row["close_total_return_pit"] == row["close"]
