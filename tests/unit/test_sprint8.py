"""Tests for Sprint 8 — Trusted Clock, Strategy Configs, Release."""

import time
from datetime import datetime, timedelta

import pytest
import yaml
from pathlib import Path

from etf_quant_lab.strategies.trusted_clock import TrustedClock, ClockReading


class TestTrustedClock:
    def test_first_reading_trusted(self):
        clock = TrustedClock()
        reading = clock.now()
        assert reading.is_trusted is True
        assert reading.source == "system"
        assert reading.drift_seconds == pytest.approx(0.0)

    def test_subsequent_readings_monotonic(self):
        clock = TrustedClock()
        r1 = clock.now()
        time.sleep(0.1)
        r2 = clock.now()
        # Monotonic should increase
        assert r2.monotonic_seconds > r1.monotonic_seconds
        # Timestamps should be close (within drift tolerance)
        wall_diff = (r2.timestamp - r1.timestamp).total_seconds()
        assert 0.05 < wall_diff < 1.0

    def test_no_drift_under_normal_conditions(self):
        clock = TrustedClock(max_drift=0.5)
        clock.now()
        time.sleep(0.2)
        reading = clock.now()
        # Under normal conditions, drift should be small
        assert reading.drift_seconds < 0.5

    def test_to_dict(self):
        clock = TrustedClock()
        reading = clock.now()
        d = reading.to_dict()
        assert "timestamp" in d
        assert "is_trusted" in d
        assert d["is_trusted"] is True

    def test_max_drift_property(self):
        clock = TrustedClock(max_drift=3.0)
        assert clock.max_drift == 3.0


class TestStrategyConfigs:
    @pytest.fixture
    def config_dir(self):
        return Path(__file__).parent.parent.parent / "configs" / "strategies"

    def test_momentum_config_exists(self, config_dir):
        path = config_dir / "momentum_top1_v1.yaml"
        assert path.exists()
        with open(path) as f:
            data = yaml.safe_load(f)
        assert data["strategy"]["name"] == "momentum_top1"
        assert data["parameters"]["top_k"] == 1
        assert data["parameters"]["rebalance_day"] == 4

    def test_equal_weight_config_exists(self, config_dir):
        path = config_dir / "equal_weight_v1.yaml"
        assert path.exists()
        with open(path) as f:
            data = yaml.safe_load(f)
        assert data["strategy"]["name"] == "equal_weight"

    def test_load_both_configs(self, config_dir):
        """Both configs should be valid YAML with consistent structure."""
        for name in ["momentum_top1_v1.yaml", "equal_weight_v1.yaml"]:
            path = config_dir / name
            assert path.exists(), f"Missing {name}"
            with open(path) as f:
                data = yaml.safe_load(f)
            assert "strategy" in data
            assert "parameters" in data
            assert "universe" in data


class TestReleaseReadiness:
    """Final release readiness checks."""

    def test_version_consistency(self):
        """pyproject.toml and __init__.py versions should match."""
        import tomllib
        from etf_quant_lab import __version__

        pyproject = Path(__file__).parent.parent.parent / "pyproject.toml"
        with open(pyproject, "rb") as f:
            data = tomllib.load(f)

        project_version = data["project"]["version"]
        assert __version__ == project_version, (
            f"Version mismatch: __init__={__version__}, pyproject={project_version}"
        )

    def test_entry_point_registered(self):
        """etf-lab should be in pyproject.toml scripts."""
        import tomllib
        pyproject = Path(__file__).parent.parent.parent / "pyproject.toml"
        with open(pyproject, "rb") as f:
            data = tomllib.load(f)
        scripts = data.get("project", {}).get("scripts", {})
        assert "etf-lab" in scripts

    def test_docs_exist(self):
        """Key documentation files should exist."""
        root = Path(__file__).parent.parent.parent
        required_docs = [
            "README.md",
            "docs/Sprint执行计划_v1.0.md",
            "docs/Sprint执行计划_v0.2.0.md",
            "docs/RELEASE_NOTES_v0.1.0.md",
            "docs/hypothesis_check_v0.1.md",
            "docs/dividend_evaluation.md",
            "docs/v6.3.4_补充建议_基于PM审阅.md",
        ]
        for doc in required_docs:
            path = root / doc
            assert path.exists(), f"Missing doc: {doc}"

    def test_modules_exist(self):
        """All key modules should be importable."""
        modules = [
            "etf_quant_lab.domain.models",
            "etf_quant_lab.domain.bitemporal",
            "etf_quant_lab.domain.calendar",
            "etf_quant_lab.domain.total_return",
            "etf_quant_lab.providers.akshare",
            "etf_quant_lab.providers.tushare",
            "etf_quant_lab.storage.raw_store",
            "etf_quant_lab.storage.normalizer",
            "etf_quant_lab.storage.snapshot_bundle",
            "etf_quant_lab.storage.vintage_view",
            "etf_quant_lab.storage.lineage_dag",
            "etf_quant_lab.backtest.native_engine",
            "etf_quant_lab.backtest.settlement",
            "etf_quant_lab.backtest.lot_rounding",
            "etf_quant_lab.backtest.portfolio",
            "etf_quant_lab.features.availability",
            "etf_quant_lab.features.factors",
            "etf_quant_lab.features.cross_section",
            "etf_quant_lab.strategies.baselines",
            "etf_quant_lab.strategies.momentum_topk",
            "etf_quant_lab.strategies.signal_supersession",
            "etf_quant_lab.strategies.trusted_clock",
            "etf_quant_lab.reporting.comparison",
            "etf_quant_lab.reporting.vintage_disclosure",
            "etf_quant_lab.risk.stop_conditions",
            "etf_quant_lab.cli",
        ]
        for mod in modules:
            try:
                __import__(mod)
            except ImportError as e:
                pytest.fail(f"Failed to import {mod}: {e}")
