"""Backtest engine and components."""

from etf_quant_lab.backtest.native_engine import (
    NativeBacktestEngine,
    BacktestResult,
    Order,
    verify_accounting_identity,
)
from etf_quant_lab.backtest.portfolio import PortfolioState, Position
from etf_quant_lab.backtest.settlement import SettlementPolicy, TradeFee
from etf_quant_lab.backtest.lot_rounding import (
    compute_buy_shares,
    compute_sell_shares,
    AllocationTarget,
    sort_by_deterministic_order,
)

__all__ = [
    "NativeBacktestEngine",
    "BacktestResult",
    "Order",
    "verify_accounting_identity",
    "PortfolioState",
    "Position",
    "SettlementPolicy",
    "TradeFee",
    "compute_buy_shares",
    "compute_sell_shares",
    "AllocationTarget",
    "sort_by_deterministic_order",
]
