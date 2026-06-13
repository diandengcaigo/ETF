"""Core domain models — InstrumentSpec and related types."""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class Exchange(str, Enum):
    """Trading exchange."""
    SSE = "SSE"    # 上海证券交易所
    SZSE = "SZSE"  # 深圳证券交易所


class ETFCategory(str, Enum):
    """ETF instrument category."""
    EQUITY_ETF = "EQUITY_ETF"
    BOND_ETF = "BOND_ETF"
    GOLD_ETF = "GOLD_ETF"
    CROSS_BORDER_ETF = "CROSS_BORDER_ETF"
    MONEY_MARKET_ETF = "MONEY_MARKET_ETF"


class SellAfterBuyRule(str, Enum):
    """Settlement rule for selling after buying."""
    T_PLUS_0 = "T_PLUS_0"
    T_PLUS_1 = "T_PLUS_1"


class CreationRedemptionType(str, Enum):
    """Creation/redemption mechanism for ETFs."""
    CASH = "CASH"
    PHYSICAL = "PHYSICAL"
    CASH_OR_PHYSICAL = "CASH_OR_PHYSICAL"


class NAVPublicationLag(str, Enum):
    """When NAV is published relative to trade date."""
    SAME_DAY_AFTER_CLOSE = "SAME_DAY_AFTER_CLOSE"
    T_PLUS_1_OR_LATER = "T_PLUS_1_OR_LATER"


class InstrumentSpec(BaseModel):
    """ETF instrument specification with microstructure fields.

    Combines core trading attributes with ETF-specific microstructure
    fields (creation/redemption, NAV, liquidity, cross-border, fees)
    as defined in the v6.3.4 supplement.

    Validation rules:
      - lot_size must be > 0
      - active_to >= active_from when both are set
      - total_expense_ratio_pct >= management_fee_pct + custodian_fee_pct
    """

    model_config = {"extra": "forbid", "validate_assignment": True}

    # === Core Identity ===
    symbol: str = Field(..., description="Instrument symbol, e.g. SH.510300")
    name: str = Field(..., description="Instrument display name, e.g. 沪深300ETF")
    exchange: Exchange = Field(..., description="Listing exchange")
    category: ETFCategory = Field(..., description="ETF category")
    benchmark: str = Field(..., description="Benchmark index, e.g. CSI300")
    currency: str = Field(default="CNY", description="Trading currency")

    # === Trading Mechanics ===
    lot_size: int = Field(..., gt=0, description="Secondary market lot size (shares)")
    price_tick: float = Field(default=0.001, gt=0, description="Minimum price increment")
    sell_after_buy_rule: SellAfterBuyRule = Field(
        default=SellAfterBuyRule.T_PLUS_1, description="T+N sell-after-buy rule"
    )

    # === Lifecycle ===
    active_from: date = Field(..., description="First trading date")
    active_to: Optional[date] = Field(default=None, description="Delisting date (null if active)")

    # === ETF Microstructure: Creation/Redemption ===
    creation_unit_size: Optional[int] = Field(
        default=None, gt=0, description="Creation/redemption unit size (shares), distinct from lot_size"
    )
    creation_redemption_type: CreationRedemptionType = Field(
        default=CreationRedemptionType.CASH_OR_PHYSICAL,
        description="Cash/physical creation-redemption mechanism",
    )
    ap_spread_estimate_bp: Optional[float] = Field(
        default=None, description="AP mechanism implied spread estimate (bp)"
    )

    # === ETF Microstructure: NAV ===
    nav_ticker: Optional[str] = Field(default=None, description="NAV ticker symbol")
    nav_publication_lag: NAVPublicationLag = Field(
        default=NAVPublicationLag.SAME_DAY_AFTER_CLOSE,
        description="NAV publication timing",
    )
    nav_deviation_threshold_bp: float = Field(
        default=50, gt=0, description="Premium/discount alert threshold (bp)"
    )
    avg_premium_discount_bp: Optional[float] = Field(
        default=None, description="Historical average premium/discount (bp)"
    )

    # === ETF Microstructure: Liquidity ===
    avg_daily_volume_shares: Optional[int] = Field(
        default=None, gt=0, description="20-day average daily volume (shares)"
    )
    avg_daily_turnover_yuan: Optional[int] = Field(
        default=None, gt=0, description="20-day average daily turnover (CNY)"
    )
    bid_ask_spread_bp: Optional[float] = Field(
        default=None, gt=0, description="Historical average bid-ask spread (bp)"
    )
    market_impact_estimate_bp: Optional[float] = Field(
        default=None, description="Estimated market impact per ¥1M (bp)"
    )

    # === ETF Microstructure: Cross-Border ===
    underlying_market: Optional[str] = Field(
        default=None, description="Underlying asset market (US, HK, DE, JP, COMMODITY, etc.)"
    )
    underlying_timezone: Optional[str] = Field(
        default=None, description="Underlying market timezone"
    )
    underlying_close_offset_hours: Optional[float] = Field(
        default=None, description="Hours offset of underlying close vs A-share close"
    )
    fx_exposure: Optional[str] = Field(default=None, description="FX exposure, e.g. USD/CNY")
    premium_discount_structural: bool = Field(
        default=False, description="Has structural premium/discount (e.g. QDII quota limits)"
    )

    # === ETF Microstructure: Fees (annualized %) ===
    management_fee_pct: float = Field(default=0.5, ge=0, description="Annual management fee (%)")
    custodian_fee_pct: float = Field(default=0.1, ge=0, description="Annual custodian fee (%)")
    total_expense_ratio_pct: float = Field(default=0.6, ge=0, description="Total expense ratio (%)")

    # === Validators ===

    @field_validator("lot_size")
    @classmethod
    def lot_size_must_be_positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError(f"lot_size must be > 0, got {v}")
        return v

    @model_validator(mode="after")
    def validate_active_dates(self) -> "InstrumentSpec":
        if self.active_to is not None and self.active_to < self.active_from:
            raise ValueError(
                f"active_to ({self.active_to}) must be >= active_from ({self.active_from})"
            )
        return self

    @model_validator(mode="after")
    def validate_fee_consistency(self) -> "InstrumentSpec":
        """Total expense ratio should be at least management + custodian fees."""
        min_ter = self.management_fee_pct + self.custodian_fee_pct
        if self.total_expense_ratio_pct < min_ter:
            raise ValueError(
                f"total_expense_ratio_pct ({self.total_expense_ratio_pct}) "
                f"must be >= management_fee_pct + custodian_fee_pct ({min_ter})"
            )
        return self

    @property
    def is_active(self) -> bool:
        """Whether this instrument is currently active (not delisted)."""
        return self.active_to is None

    @property
    def is_cross_border(self) -> bool:
        """Whether this is a cross-border ETF."""
        return self.underlying_market is not None

    @property
    def estimated_transaction_cost_bp(self) -> float:
        """Estimated one-way transaction cost in bp."""
        spread = self.bid_ask_spread_bp or 2.0
        impact = self.market_impact_estimate_bp or 1.0
        return spread / 2 + impact
