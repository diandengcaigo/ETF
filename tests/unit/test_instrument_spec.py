"""Tests for InstrumentSpec domain model."""

import json
from datetime import date

import pytest
import yaml
from pathlib import Path

from etf_quant_lab.domain.models import (
    InstrumentSpec,
    Exchange,
    ETFCategory,
    SellAfterBuyRule,
    CreationRedemptionType,
    NAVPublicationLag,
)


class TestInstrumentSpec:
    """InstrumentSpec creation and validation."""

    def test_minimal_valid_spec(self):
        """A minimal valid InstrumentSpec should instantiate without error."""
        spec = InstrumentSpec(
            symbol="SH.510300",
            name="沪深300ETF",
            exchange=Exchange.SSE,
            category=ETFCategory.EQUITY_ETF,
            benchmark="CSI300",
            lot_size=100,
            active_from=date(2012, 5, 28),
        )
        assert spec.symbol == "SH.510300"
        assert spec.lot_size == 100
        assert spec.is_active is True
        assert spec.is_cross_border is False

    def test_full_spec_with_microstructure(self):
        """A full spec with all microstructure fields should work."""
        spec = InstrumentSpec(
            symbol="SH.510300",
            name="沪深300ETF",
            exchange=Exchange.SSE,
            category=ETFCategory.EQUITY_ETF,
            benchmark="CSI300",
            lot_size=100,
            active_from=date(2012, 5, 28),
            creation_unit_size=900000,
            creation_redemption_type=CreationRedemptionType.PHYSICAL,
            nav_deviation_threshold_bp=50,
            avg_daily_volume_shares=500_000_000,
            avg_daily_turnover_yuan=2_500_000_000,
            bid_ask_spread_bp=1.0,
            market_impact_estimate_bp=1.0,
            management_fee_pct=0.5,
            custodian_fee_pct=0.1,
            total_expense_ratio_pct=0.6,
        )
        assert spec.creation_unit_size == 900000
        assert spec.estimated_transaction_cost_bp == 1.5  # spread/2 + impact

    def test_cross_border_etf(self):
        """Cross-border ETF should have underlying_market set."""
        spec = InstrumentSpec(
            symbol="SH.513100",
            name="纳指ETF",
            exchange=Exchange.SSE,
            category=ETFCategory.CROSS_BORDER_ETF,
            benchmark="NASDAQ100",
            lot_size=100,
            active_from=date(2013, 5, 1),
            underlying_market="US",
            underlying_timezone="America/New_York",
            underlying_close_offset_hours=-12,
            fx_exposure="USD/CNY",
            premium_discount_structural=True,
            nav_deviation_threshold_bp=200,
            management_fee_pct=0.8,
            custodian_fee_pct=0.2,
            total_expense_ratio_pct=1.0,
        )
        assert spec.is_cross_border is True
        assert spec.underlying_market == "US"

    def test_delisted_etf(self):
        """Delisted ETF should have active_to set and is_active=False."""
        spec = InstrumentSpec(
            symbol="SH.999999",
            name="已退市ETF",
            exchange=Exchange.SSE,
            category=ETFCategory.EQUITY_ETF,
            benchmark="CSI300",
            lot_size=100,
            active_from=date(2010, 1, 1),
            active_to=date(2020, 12, 31),
        )
        assert spec.is_active is False


class TestInstrumentSpecValidation:
    """Validation rules."""

    def test_lot_size_zero_rejected(self):
        """lot_size <= 0 should be rejected."""
        with pytest.raises(ValueError):
            InstrumentSpec(
                symbol="SH.510300",
                name="沪深300ETF",
                exchange=Exchange.SSE,
                category=ETFCategory.EQUITY_ETF,
                benchmark="CSI300",
                lot_size=0,
                active_from=date(2012, 5, 28),
            )

    def test_lot_size_negative_rejected(self):
        with pytest.raises(ValueError):
            InstrumentSpec(
                symbol="SH.510300",
                name="沪深300ETF",
                exchange=Exchange.SSE,
                category=ETFCategory.EQUITY_ETF,
                benchmark="CSI300",
                lot_size=-100,
                active_from=date(2012, 5, 28),
            )

    def test_active_to_before_active_from_rejected(self):
        """active_to < active_from should be rejected."""
        with pytest.raises(ValueError):
            InstrumentSpec(
                symbol="SH.510300",
                name="沪深300ETF",
                exchange=Exchange.SSE,
                category=ETFCategory.EQUITY_ETF,
                benchmark="CSI300",
                lot_size=100,
                active_from=date(2020, 1, 1),
                active_to=date(2019, 12, 31),
            )

    def test_active_to_equals_active_from_allowed(self):
        """active_to == active_from is technically allowed (single-day listing)."""
        spec = InstrumentSpec(
            symbol="SH.999999",
            name="单日ETF",
            exchange=Exchange.SSE,
            category=ETFCategory.EQUITY_ETF,
            benchmark="CSI300",
            lot_size=100,
            active_from=date(2020, 1, 1),
            active_to=date(2020, 1, 1),
        )
        assert spec.active_from == spec.active_to

    def test_fee_consistency_rejected(self):
        """total_expense_ratio_pct < management_fee_pct + custodian_fee_pct should be rejected."""
        with pytest.raises(ValueError):
            InstrumentSpec(
                symbol="SH.510300",
                name="沪深300ETF",
                exchange=Exchange.SSE,
                category=ETFCategory.EQUITY_ETF,
                benchmark="CSI300",
                lot_size=100,
                active_from=date(2012, 5, 28),
                management_fee_pct=0.5,
                custodian_fee_pct=0.1,
                total_expense_ratio_pct=0.3,  # too low!
            )


class TestInstrumentSpecSerialization:
    """Serialization round-trip tests."""

    def test_json_roundtrip(self):
        """Serialize to JSON and back should produce equivalent spec."""
        spec = InstrumentSpec(
            symbol="SH.510300",
            name="沪深300ETF",
            exchange=Exchange.SSE,
            category=ETFCategory.EQUITY_ETF,
            benchmark="CSI300",
            lot_size=100,
            active_from=date(2012, 5, 28),
            creation_unit_size=900000,
        )
        json_str = spec.model_dump_json()
        restored = InstrumentSpec.model_validate_json(json_str)
        assert restored.symbol == spec.symbol
        assert restored.active_from == spec.active_from
        assert restored.creation_unit_size == spec.creation_unit_size

    def test_dict_roundtrip(self):
        """Serialize to dict and back should produce equivalent spec."""
        spec = InstrumentSpec(
            symbol="SH.510300",
            name="沪深300ETF",
            exchange=Exchange.SSE,
            category=ETFCategory.EQUITY_ETF,
            benchmark="CSI300",
            lot_size=100,
            active_from=date(2012, 5, 28),
        )
        d = spec.model_dump()
        restored = InstrumentSpec.model_validate(d)
        assert restored == spec


class TestInstrumentSpecFromYAML:
    """Load InstrumentSpec from YAML config files."""

    @pytest.fixture
    def config_dir(self):
        return Path(__file__).parent.parent.parent / "configs" / "instruments"

    def test_load_sh510300_from_yaml(self, config_dir):
        """Load SH.510300 from equity_etf_microstructure.yaml."""
        config_path = config_dir / "equity_etf_microstructure.yaml"
        with open(config_path) as f:
            data = yaml.safe_load(f)

        sh510300 = data["SH.510300"]
        spec = InstrumentSpec(
            symbol="SH.510300",
            name="沪深300ETF",
            exchange=Exchange.SSE,
            category=ETFCategory.EQUITY_ETF,
            benchmark="CSI300",
            lot_size=100,
            active_from=date(2012, 5, 28),
            **sh510300,
        )
        assert spec.symbol == "SH.510300"
        assert spec.creation_unit_size == 900000
        assert spec.management_fee_pct == 0.5
        assert spec.bid_ask_spread_bp == 1

    def test_load_sh510050_from_defaults(self, config_dir):
        """SH.510050 not in the config — should work with defaults only."""
        spec = InstrumentSpec(
            symbol="SH.510050",
            name="上证50ETF",
            exchange=Exchange.SSE,
            category=ETFCategory.EQUITY_ETF,
            benchmark="SSE50",
            lot_size=100,
            active_from=date(2004, 12, 30),
        )
        assert spec.symbol == "SH.510050"
        # Default microstructure values
        assert spec.creation_unit_size is None
        assert spec.management_fee_pct == 0.5

    def test_load_cross_border_from_yaml(self, config_dir):
        """Load SH.513100 (cross-border) from equity_etf_microstructure.yaml."""
        config_path = config_dir / "equity_etf_microstructure.yaml"
        with open(config_path) as f:
            data = yaml.safe_load(f)

        sh513100 = data["SH.513100"]
        spec = InstrumentSpec(
            symbol="SH.513100",
            name="纳指ETF",
            exchange=Exchange.SSE,
            category=ETFCategory.CROSS_BORDER_ETF,
            benchmark="NASDAQ100",
            lot_size=100,
            active_from=date(2013, 5, 1),
            **sh513100,
        )
        assert spec.is_cross_border is True
        assert spec.nav_deviation_threshold_bp == 200
        assert spec.fx_exposure == "USD/CNY"
        assert spec.premium_discount_structural is True
