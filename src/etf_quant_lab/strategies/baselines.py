"""Baseline strategies for backtesting.

- EqualWeight: weekly rebalance, 1/N allocation across universe
- BuyHold: buy first ETF at start, hold to end
- Cash: hold cash only (zero-return baseline)
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from etf_quant_lab.backtest.portfolio import PortfolioState
from etf_quant_lab.backtest.native_engine import Order


class EqualWeightStrategy:
    """Equal-weight strategy: weekly rebalance to 1/N weights.

    Each week, rebalance all positions to equal weight across the universe.
    Sells overweight positions first, then buys underweight positions.
    """

    def __init__(self, rebalance_day: int = 4) -> None:  # 4 = Friday
        self.rebalance_day = rebalance_day
        self._last_rebalance_week: Optional[int] = None

    @property
    def name(self) -> str:
        return "equal_weight"

    def generate_signals(
        self,
        trade_date: date,
        prices: dict[str, float],
        portfolio: PortfolioState,
        universe: list[str],
    ) -> list[Order]:
        """Generate rebalance orders if it's rebalance day."""
        orders: list[Order] = []

        # Only rebalance on the specified weekday
        if trade_date.weekday() != self.rebalance_day:
            return orders

        # Avoid rebalancing twice in the same week
        week_num = trade_date.isocalendar()[1]
        if self._last_rebalance_week == week_num:
            return orders
        self._last_rebalance_week = week_num

        # Filter to symbols with prices
        active_universe = [s for s in universe if s in prices and prices[s] > 0]
        if not active_universe:
            return orders

        n = len(active_universe)
        target_weight = 1.0 / n
        total_nav = portfolio.total_nav

        # Compute current and target values
        current_values: dict[str, float] = {}
        for s in active_universe:
            pos = portfolio.get_position(s)
            current_values[s] = (pos.shares * prices[s]) if pos else 0.0

        target_value = total_nav * target_weight

        # First: sell overweight positions
        for s in active_universe:
            current_val = current_values.get(s, 0.0)
            if current_val > target_value * 1.01:  # 1% tolerance to avoid micro-trades
                pos = portfolio.get_position(s)
                if pos and pos.shares > 0:
                    excess_value = current_val - target_value
                    sell_shares = int(excess_value / prices[s])
                    if sell_shares > 0:
                        orders.append(Order(
                            symbol=s, side="SELL", shares=sell_shares,
                            reason="rebalance_overweight",
                        ))

        # Then: buy underweight positions
        for _, s in enumerate(active_universe):
            current_val = current_values.get(s, 0.0)
            if current_val < target_value * 0.99:  # 1% tolerance
                deficit = target_value - current_val
                buy_shares = int(deficit / prices[s])
                if buy_shares > 0:
                    orders.append(Order(
                        symbol=s, side="BUY", shares=buy_shares,
                        reason="rebalance_underweight",
                    ))

        return orders


class BuyHoldStrategy:
    """Buy-and-hold: buy the first ETF in the universe at start, hold to end.

    Deterministic: always picks the first symbol alphabetically.
    """

    def __init__(self) -> None:
        self._initial_buy_done = False

    @property
    def name(self) -> str:
        return "buy_hold"

    def generate_signals(
        self,
        trade_date: date,
        prices: dict[str, float],
        portfolio: PortfolioState,
        universe: list[str],
    ) -> list[Order]:
        """Buy the first ETF on day 1, then hold."""
        if self._initial_buy_done:
            return []

        sorted_universe = sorted(u for u in universe if u in prices and prices[u] > 0)
        if not sorted_universe:
            return []

        symbol = sorted_universe[0]
        price = prices[symbol]

        # Buy as much as possible with available cash
        max_shares = int(portfolio.available_cash / price)
        if max_shares <= 0:
            return []

        self._initial_buy_done = True

        return [Order(
            symbol=symbol, side="BUY", shares=max_shares,
            reason="initial_buy_hold",
        )]


class CashStrategy:
    """Cash baseline: never buy anything, just hold cash.

    This is the zero-return benchmark for comparing strategy performance.
    """

    @property
    def name(self) -> str:
        return "cash"

    def generate_signals(
        self,
        trade_date: date,
        prices: dict[str, float],
        portfolio: PortfolioState,
        universe: list[str],
    ) -> list[Order]:
        """Never generate any orders."""
        return []
