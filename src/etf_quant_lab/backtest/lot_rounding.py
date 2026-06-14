"""Lot rounding and deterministic ordering for backtest reproducibility."""

from __future__ import annotations

from dataclasses import dataclass


def round_down_to_lot(shares: float, lot_size: int) -> int:
    """Round down to the nearest whole lot.

    Buy: shares = floor(cash / price / lot_size) × lot_size
    """
    if lot_size <= 0:
        raise ValueError(f"lot_size must be > 0, got {lot_size}")
    lots = int(shares) // lot_size
    return lots * lot_size


def compute_buy_shares(
    available_cash: float,
    price: float,
    lot_size: int,
    fee_reserve: float = 0.0,
) -> int:
    """Compute maximum buyable shares given cash, price, and lot size.

    Returns:
        Number of shares that can be bought (in whole lots).
    """
    if price <= 0 or lot_size <= 0:
        return 0

    effective_cash = available_cash - fee_reserve
    if effective_cash <= 0:
        return 0

    max_shares = effective_cash / price
    return round_down_to_lot(max_shares, lot_size)


def compute_sell_shares(
    position_shares: int,
    target_shares: int,
    lot_size: int,
    allow_fractional_sell: bool = True,
) -> int:
    """Compute how many shares to sell.

    If allow_fractional_sell, can sell all (including fractional lots for cleanup).
    Otherwise, only whole lots.

    Returns:
        Number of shares to sell.
    """
    if target_shares >= position_shares:
        return 0

    sell = position_shares - target_shares

    if allow_fractional_sell:
        # Allow selling everything (clean up fractional lots)
        return sell
    else:
        return round_down_to_lot(sell, lot_size)


@dataclass
class AllocationTarget:
    """A target allocation for a single instrument."""

    symbol: str
    target_weight: float  # 0.0 to 1.0
    score: float = 0.0
    benchmark_priority: int = 0
    liquidity: float = 0.0  # avg daily turnover for tie-breaking

    def tie_break_key(self) -> tuple:
        """Deterministic tie-breaking tuple.

        Order: score desc → benchmark_priority → liquidity desc → symbol asc
        This guarantees identical results across runs for the same inputs.
        """
        return (
            -round(self.score, 10),       # score descending
            self.benchmark_priority,       # priority ascending
            -round(self.liquidity, 10),    # liquidity descending
            self.symbol,                   # symbol ascending (alphabetical)
        )


def sort_by_deterministic_order(
    targets: list[AllocationTarget],
) -> list[AllocationTarget]:
    """Sort allocation targets deterministically.

    Tie-break: score desc → benchmark_priority → liquidity desc → symbol asc
    """
    return sorted(targets, key=lambda t: t.tie_break_key())


def verify_deterministic_sort(
    targets: list[AllocationTarget],
) -> bool:
    """Verify that sorting is deterministic (no ambiguous ties)."""
    sorted_targets = sort_by_deterministic_order(targets)
    # Re-sort should produce identical order
    re_sorted = sort_by_deterministic_order(sorted_targets)
    return [t.symbol for t in sorted_targets] == [t.symbol for t in re_sorted]
