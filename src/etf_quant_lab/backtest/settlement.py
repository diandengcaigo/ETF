"""Settlement policy and cash availability rules."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class NegativeCashPolicy(str, Enum):
    """What happens when a trade would cause negative cash."""
    FAIL_CLOSED = "FAIL_CLOSED"  # Reject the order
    WARN_ONLY = "WARN_ONLY"      # Allow with warning (test only)


class FeeReserveMode(str, Enum):
    """How to reserve for fees."""
    ESTIMATED_MAX_FEE = "ESTIMATED_MAX_FEE"  # Reserve a percentage estimate
    EXACT = "EXACT"                           # Use exact fee when known


@dataclass
class SettlementPolicy:
    """Rules governing cash settlement and availability.

    Conservative defaults for trustworthy backtesting:
      - sell_proceeds_available_same_day: False
        (T+1 settlement: can't use sell proceeds for same-day buy)
      - dividend_credit_on: "pay_date"
      - fee_reserve_enabled: True
      - negative_cash_policy: FAIL_CLOSED
    """

    sell_proceeds_available_same_day: bool = False
    dividend_credit_on: str = "pay_date"
    fee_reserve_enabled: bool = True
    fee_reserve_mode: FeeReserveMode = FeeReserveMode.ESTIMATED_MAX_FEE
    fee_reserve_pct: float = 0.001  # 0.1% estimated max fee
    negative_cash_policy: NegativeCashPolicy = NegativeCashPolicy.FAIL_CLOSED

    def compute_fee_reserve(self, trade_amount: float) -> float:
        """Estimate fee reserve for a trade."""
        if not self.fee_reserve_enabled:
            return 0.0
        if self.fee_reserve_mode == FeeReserveMode.ESTIMATED_MAX_FEE:
            return trade_amount * self.fee_reserve_pct
        return 0.0  # EXACT requires external fee calculation

    def can_trade(self, available_cash: float, trade_amount: float) -> tuple[bool, str]:
        """Check if a trade can proceed given available cash.

        Returns (allowed, reason).
        """
        fee_reserve = self.compute_fee_reserve(trade_amount)
        total_needed = trade_amount + fee_reserve

        if available_cash >= total_needed:
            return True, ""

        if self.negative_cash_policy == NegativeCashPolicy.FAIL_CLOSED:
            return False, (
                f"Insufficient cash: need {total_needed:.2f}, "
                f"have {available_cash:.2f} (FAIL_CLOSED)"
            )
        return True, f"WARNING: negative cash ({available_cash - total_needed:.2f})"


@dataclass
class TradeFee:
    """Fee breakdown for a single trade."""
    commission: float = 0.0      # Broker commission
    stamp_tax: float = 0.0       # Stamp tax (sell only, 0.05% for A-shares)
    transfer_fee: float = 0.0    # Transfer fee
    total: float = 0.0

    @classmethod
    def estimate(cls, trade_amount: float, is_sell: bool = False) -> "TradeFee":
        """Estimate fees for an A-share ETF trade.

        ETF fees are typically lower than stock fees:
          - Commission: ~0.01% (万分之一), min 5 CNY
          - No stamp tax for ETFs (unlike stocks)
          - Transfer fee: negligible
        """
        commission = max(trade_amount * 0.0001, 0.0)
        stamp_tax = 0.0  # ETFs are exempt from stamp tax
        total = commission + stamp_tax
        return cls(commission=commission, stamp_tax=stamp_tax, total=total)
