"""Feature Availability Contract.

Every feature must declare its data lineage and PIT constraints.
The contract ensures that no future information leaks into signal generation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class AsofJoinRule(str, Enum):
    """How to join source data with the signal date."""
    EXACT = "EXACT"                          # source.trade_date == signal_as_of
    LAST_AVAILABLE = "LAST_AVAILABLE"        # Most recent source.trade_date ≤ signal_as_of
    LOOKBACK_WINDOW = "LOOKBACK_WINDOW"      # source.trade_date in [as_of - lookback, as_of]
    CROSS_SECTIONAL = "CROSS_SECTIONAL"      # Needs across-symbol data at as_of


class FitScope(str, Enum):
    """When feature computation requires fitting, what data can be used."""
    ROLLING_EXPANDING = "ROLLING_EXPANDING"  # All data up to as_of
    FIXED_WINDOW = "FIXED_WINDOW"           # Last N periods
    STATELESS = "STATELESS"                  # No fitting needed


@dataclass(frozen=True)
class FeatureAvailabilityContract:
    """PIT constraint contract for a single feature.

    Defines what data a feature needs and when that data must be available.
    The backtest engine enforces these constraints before computing features.

    Example:
        FeatureAvailabilityContract(
            name="ret_4w",
            source_entity="DAILY_BARS",
            source_field="close_total_return_pit",
            max_lookback=20,
            publication_lag=0,
            asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
            fit_scope=FitScope.STATELESS,
        )
    """

    name: str
    source_entity: str  # Which data entity (e.g. "DAILY_BARS")
    source_field: str    # Which field (e.g. "close_total_return_pit")
    max_lookback: int = 0  # Max trading days of history needed
    publication_lag: int = 0  # Days after trade_date before data is available
    asof_join_rule: AsofJoinRule = AsofJoinRule.LAST_AVAILABLE
    fit_scope: FitScope = FitScope.STATELESS
    requires_cross_section: bool = False
    description: str = ""

    def validate_availability(
        self,
        data_available_until: datetime,
        signal_as_of: datetime,
    ) -> tuple[bool, str]:
        """Check if this feature's data is available at signal_as_of.

        Returns (ok, message).
        """
        # The source data must have been available (observed + published)
        # before we can use it for signal computation.
        if data_available_until > signal_as_of:
            return False, (
                f"{self.name}: data available at {data_available_until.isoformat()}, "
                f"but signal computed at {signal_as_of.isoformat()} (future leak)"
            )
        return True, ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "source_entity": self.source_entity,
            "source_field": self.source_field,
            "max_lookback": self.max_lookback,
            "publication_lag": self.publication_lag,
            "asof_join_rule": self.asof_join_rule.value,
            "fit_scope": self.fit_scope.value,
            "requires_cross_section": self.requires_cross_section,
            "description": self.description,
        }


# === First batch of feature contracts (Sprint 3) ===

FEATURE_CONTRACTS_V1: list[FeatureAvailabilityContract] = [
    FeatureAvailabilityContract(
        name="ret_1w",
        source_entity="DAILY_BARS",
        source_field="close_total_return_pit",
        max_lookback=5,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
        fit_scope=FitScope.STATELESS,
        description="1-week (5 trading day) total return from PIT-adjusted close",
    ),
    FeatureAvailabilityContract(
        name="ret_4w",
        source_entity="DAILY_BARS",
        source_field="close_total_return_pit",
        max_lookback=20,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
        fit_scope=FitScope.STATELESS,
        description="4-week (20 trading day) total return from PIT-adjusted close",
    ),
    FeatureAvailabilityContract(
        name="vol_4w",
        source_entity="DAILY_BARS",
        source_field="close_total_return_pit",
        max_lookback=20,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
        fit_scope=FitScope.STATELESS,
        description="4-week annualized volatility of daily returns",
    ),
    FeatureAvailabilityContract(
        name="cross_section_rank_ret4w",
        source_entity="FEATURES",
        source_field="ret_4w",
        max_lookback=1,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.CROSS_SECTIONAL,
        fit_scope=FitScope.STATELESS,
        requires_cross_section=True,
        description="Cross-sectional percentile rank of ret_4w",
    ),
    FeatureAvailabilityContract(
        name="vol_adj_ret_4w",
        source_entity="FEATURES",
        source_field="ret_4w / vol_4w",
        max_lookback=20,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
        fit_scope=FitScope.STATELESS,
        description="Volatility-adjusted 4-week return (Sharpe-like momentum)",
    ),
    FeatureAvailabilityContract(
        name="turnover_4w",
        source_entity="DAILY_BARS",
        source_field="amount",
        max_lookback=20,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
        fit_scope=FitScope.STATELESS,
        description="Average daily turnover over 4 weeks (liquidity proxy)",
    ),
    FeatureAvailabilityContract(
        name="ma_cross_4w_12w",
        source_entity="DAILY_BARS",
        source_field="close_total_return_pit",
        max_lookback=60,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
        fit_scope=FitScope.STATELESS,
        description="4-week vs 12-week moving average crossover signal",
    ),
    FeatureAvailabilityContract(
        name="momentum_12w",
        source_entity="DAILY_BARS",
        source_field="close_total_return_pit",
        max_lookback=60,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
        fit_scope=FitScope.STATELESS,
        description="12-week (60 trading day) momentum return",
    ),
    FeatureAvailabilityContract(
        name="rsi_14",
        source_entity="DAILY_BARS",
        source_field="close_total_return_pit",
        max_lookback=15,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
        fit_scope=FitScope.STATELESS,
        description="14-day Relative Strength Index",
    ),
    FeatureAvailabilityContract(
        name="bb_position",
        source_entity="DAILY_BARS",
        source_field="close_total_return_pit",
        max_lookback=20,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
        fit_scope=FitScope.STATELESS,
        description="Bollinger Band position (0=lower, 1=upper)",
    ),
    FeatureAvailabilityContract(
        name="volatility_regime",
        source_entity="DAILY_BARS",
        source_field="close_total_return_pit",
        max_lookback=60,
        publication_lag=0,
        asof_join_rule=AsofJoinRule.LOOKBACK_WINDOW,
        fit_scope=FitScope.STATELESS,
        description="Volatility regime: short_vol / long_vol",
    ),
]
