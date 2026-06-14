"""Tests for feature engineering — contracts, factors, cross-section, Gate B."""

import math
from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from etf_quant_lab.features.availability import (
    FeatureAvailabilityContract,
    AsofJoinRule,
    FitScope,
    FEATURE_CONTRACTS_V1,
)
from etf_quant_lab.features.factors import (
    FactorResult,
    compute_ret_n,
    compute_vol_n,
    compute_cross_sectional_rank,
    compute_factor,
)
from etf_quant_lab.features.cross_section import (
    PITCrossSection,
    CrossSectionResult,
    GateBEvidence,
)


# ================================================================
# FeatureAvailabilityContract
# ================================================================

class TestFeatureAvailabilityContract:
    def test_create_contract(self):
        c = FeatureAvailabilityContract(
            name="ret_4w",
            source_entity="DAILY_BARS",
            source_field="close_total_return_pit",
            max_lookback=20,
        )
        assert c.name == "ret_4w"
        assert c.max_lookback == 20
        assert c.fit_scope == FitScope.STATELESS

    def test_validate_ok(self):
        c = FeatureAvailabilityContract(name="test", source_entity="X", source_field="f")
        ok, msg = c.validate_availability(
            data_available_until=datetime(2024, 6, 1, 8, 0),
            signal_as_of=datetime(2024, 6, 1, 9, 0),
        )
        assert ok is True

    def test_validate_future_leak(self):
        """Data available AFTER signal_as_of should be rejected."""
        c = FeatureAvailabilityContract(name="test", source_entity="X", source_field="f")
        ok, msg = c.validate_availability(
            data_available_until=datetime(2024, 6, 2, 8, 0),  # Future!
            signal_as_of=datetime(2024, 6, 1, 9, 0),
        )
        assert ok is False
        assert "future leak" in msg.lower()

    def test_to_dict(self):
        c = FeatureAvailabilityContract(
            name="ret_1w", source_entity="DAILY_BARS",
            source_field="close_total_return_pit", max_lookback=5,
        )
        d = c.to_dict()
        assert d["name"] == "ret_1w"
        assert d["max_lookback"] == 5

    def test_v1_contracts_count(self):
        """Should have exactly 4 contracts in v1."""
        assert len(FEATURE_CONTRACTS_V1) == 11
        names = {c.name for c in FEATURE_CONTRACTS_V1}
        assert "ret_1w" in names
        assert "ret_4w" in names
        assert "vol_4w" in names
        assert "vol_adj_ret_4w" in names
        assert "turnover_4w" in names
        assert "ma_cross_4w_12w" in names


# ================================================================
# Factor Computation
# ================================================================

def make_price_series(prices: list[float], start_date=date(2024, 1, 2)):
    """Make a simple price DataFrame for testing."""
    rows = []
    d = start_date
    for p in prices:
        while d.weekday() >= 5:
            d = date.fromordinal(d.toordinal() + 1)
        rows.append({"trade_date": d, "close": p})
        d = date.fromordinal(d.toordinal() + 1)
    return pd.DataFrame(rows)


class TestReturnFactors:
    def test_ret_1w_up(self):
        """5 days, price goes from 100 → 105 = 5% return."""
        df = make_price_series([100, 101, 102, 103, 104, 105])
        as_of = df["trade_date"].iloc[-1]
        result = compute_ret_n("TEST", df, as_of, 5, "ret_1w")
        assert result.is_valid
        assert result.value == pytest.approx(0.05)  # 105/100 - 1

    def test_ret_4w_down(self):
        """20 days, price drops 10%."""
        prices = [100 - i * 0.5 for i in range(21)]  # 100 → 90
        df = make_price_series(prices)
        as_of = df["trade_date"].iloc[-1]
        result = compute_ret_n("TEST", df, as_of, 20, "ret_4w")
        assert result.is_valid
        assert result.value == pytest.approx(-0.10)

    def test_ret_insufficient_data(self):
        """Not enough history should return invalid."""
        df = make_price_series([100, 101, 102])
        as_of = df["trade_date"].iloc[-1]
        result = compute_ret_n("TEST", df, as_of, 20, "ret_4w")
        assert not result.is_valid

    def test_ret_zero_price(self):
        """Zero price should produce invalid result."""
        df = make_price_series([0, 0, 0, 0, 0, 0])
        as_of = df["trade_date"].iloc[-1]
        result = compute_ret_n("TEST", df, as_of, 5, "ret_1w")
        assert not result.is_valid


class TestVolatilityFactor:
    def test_vol_zero(self):
        """Flat prices → zero volatility."""
        df = make_price_series([100] * 21)
        as_of = df["trade_date"].iloc[-1]
        result = compute_vol_n("TEST", df, as_of, 20, "vol_4w")
        assert result.is_valid
        assert result.value == pytest.approx(0.0, abs=1e-6)

    def test_vol_positive(self):
        """Volatile prices → positive volatility."""
        prices = [100 + np.sin(i) * 5 for i in range(21)]
        df = make_price_series(prices)
        as_of = df["trade_date"].iloc[-1]
        result = compute_vol_n("TEST", df, as_of, 20, "vol_4w")
        assert result.is_valid
        assert result.value > 0

    def test_vol_insufficient_data(self):
        df = make_price_series([100, 101])
        as_of = df["trade_date"].iloc[-1]
        result = compute_vol_n("TEST", df, as_of, 20, "vol_4w")
        assert not result.is_valid


class TestCrossSectionalRank:
    def test_basic_rank(self):
        """3 symbols with different values → ranks."""
        factor_values = {"A": 0.10, "B": 0.05, "C": -0.02}
        results = compute_cross_sectional_rank(factor_values, "rank_ret", date(2024, 1, 5))
        assert results["C"].value == pytest.approx(1 / 3)  # Lowest
        assert results["B"].value == pytest.approx(2 / 3)
        assert results["A"].value == pytest.approx(3 / 3)  # Highest

    def test_with_nan(self):
        """NaN values should get NaN rank."""
        factor_values = {"A": 0.10, "B": float("nan"), "C": -0.02}
        results = compute_cross_sectional_rank(factor_values, "rank_ret", date(2024, 1, 5))
        assert math.isnan(results["B"].value)
        assert not results["B"].is_valid

    def test_single_valid(self):
        """Only 1 valid value → all NaN."""
        factor_values = {"A": 0.10}
        results = compute_cross_sectional_rank(factor_values, "rank_ret", date(2024, 1, 5))
        assert not results["A"].is_valid

    def test_all_nan(self):
        factor_values = {"A": float("nan"), "B": float("nan")}
        results = compute_cross_sectional_rank(factor_values, "rank_ret", date(2024, 1, 5))
        for r in results.values():
            assert not r.is_valid


class TestFactorRegistry:
    def test_compute_ret_1w(self):
        df = make_price_series([100 + i for i in range(6)])  # 100→105
        as_of = df["trade_date"].iloc[-1]
        result = compute_factor("ret_1w", "TEST", df, as_of)
        assert result.is_valid
        assert result.value == pytest.approx(0.05)

    def test_compute_ret_4w(self):
        prices = [100 + i * 0.5 for i in range(21)]  # 100→110
        df = make_price_series(prices)
        as_of = df["trade_date"].iloc[-1]
        result = compute_factor("ret_4w", "TEST", df, as_of)
        assert result.is_valid
        assert result.value == pytest.approx(0.10)

    def test_compute_vol_4w(self):
        df = make_price_series([100] * 21)
        as_of = df["trade_date"].iloc[-1]
        result = compute_factor("vol_4w", "TEST", df, as_of)
        assert result.is_valid
        assert result.value == pytest.approx(0.0, abs=1e-6)

    def test_unknown_factor(self):
        df = make_price_series([100] * 6)
        as_of = df["trade_date"].iloc[-1]
        result = compute_factor("unknown_factor", "TEST", df, as_of)
        assert not result.is_valid


# ================================================================
# PIT Cross-Section
# ================================================================

class TestPITCrossSection:
    @pytest.fixture
    def price_data(self):
        rows = []
        for sym in ["A", "B", "C", "D"]:
            rows.append({
                "trade_date": date(2024, 1, 5),
                "symbol": sym,
                "close": 10.0 + ord(sym) % 5,
            })
        return pd.DataFrame(rows)

    def test_basic_transform(self, price_data):
        cs = PITCrossSection()
        result = cs.transform(
            as_of=date(2024, 1, 5),
            prices=price_data,
            universe_override=["A", "B", "C"],
        )
        assert len(result.active_symbols) == 3
        assert result.factor_results["A"] == pytest.approx(10.0 + ord("A") % 5)

    def test_excludes_not_in_universe(self, price_data):
        """Symbol D not in universe override → excluded."""
        cs = PITCrossSection()
        result = cs.transform(
            as_of=date(2024, 1, 5),
            prices=price_data,
            universe_override=["A", "B"],  # C and D excluded
        )
        assert "C" not in result.active_symbols
        assert "D" not in result.active_symbols

    def test_excludes_no_price(self, price_data):
        """Symbol in universe but no price data → excluded."""
        cs = PITCrossSection()
        result = cs.transform(
            as_of=date(2024, 1, 5),
            prices=price_data,
            universe_override=["A", "Z"],  # Z has no price
        )
        assert "Z" in result.excluded_no_data

    def test_universe_snapshot(self):
        """Use stored universe snapshots."""
        cs = PITCrossSection(universe_snapshot={
            date(2024, 1, 1): ["X", "Y"],
            date(2024, 1, 10): ["X", "Y", "Z"],
        })
        # as_of Jan 5: should use Jan 1 snapshot (closest ≤ as_of)
        prices = pd.DataFrame([
            {"trade_date": date(2024, 1, 5), "symbol": s, "close": 10.0}
            for s in ["X", "Y", "Z"]
        ])
        result = cs.transform(as_of=date(2024, 1, 5), prices=prices)
        assert len(result.universe_symbols) == 2  # X, Y only


# ================================================================
# Gate B Evidence
# ================================================================

class TestGateBEvidence:
    def test_feature_availability_report(self, tmp_path):
        gate = GateBEvidence(artifacts_dir=tmp_path)
        validations = [
            {"feature": "ret_1w", "passed": True, "message": ""},
            {"feature": "ret_4w", "passed": True, "message": ""},
        ]
        path = gate.generate_feature_availability_report(
            FEATURE_CONTRACTS_V1, validations
        )
        assert path.exists()
        import json
        with open(path) as f:
            data = json.load(f)
        assert data["all_passed"] is True

    def test_cross_section_report(self, tmp_path):
        gate = GateBEvidence(artifacts_dir=tmp_path)
        results = [
            CrossSectionResult(
                as_of=date(2024, 1, 5),
                universe_symbols=["A", "B", "C"],
                active_symbols=["A", "B", "C"],
                factor_results={"A": 10.0, "B": 11.0, "C": 12.0},
            ),
            CrossSectionResult(
                as_of=date(2024, 1, 12),
                universe_symbols=["A", "B", "C"],
                active_symbols=["A", "B"],
                factor_results={"A": 11.0, "B": 10.0},
                excluded_no_data=["C"],
            ),
        ]
        path = gate.generate_cross_section_report(results)
        assert path.exists()
        import json
        with open(path) as f:
            data = json.load(f)
        assert data["avg_coverage_pct"] == pytest.approx((3 + 2) / (3 + 3) * 100)

    def test_coverage_report(self, tmp_path):
        gate = GateBEvidence(artifacts_dir=tmp_path)
        path = gate.generate_coverage_report("ret_4w", 1000, 950, 5.0)
        assert path.exists()
        import json
        with open(path) as f:
            data = json.load(f)
        assert data["coverage_acceptable"] is True

    def test_coverage_unacceptable(self, tmp_path):
        gate = GateBEvidence(artifacts_dir=tmp_path)
        path = gate.generate_coverage_report("ret_4w", 1000, 850, 15.0)
        import json
        with open(path) as f:
            data = json.load(f)
        assert data["coverage_acceptable"] is False
