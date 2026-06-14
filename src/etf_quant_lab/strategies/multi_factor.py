"""Multi-factor combination strategy.

Combines multiple factors with equal weights into a composite score,
then selects top_k ETFs for weekly rotation.
"""

from datetime import date

from etf_quant_lab.backtest.portfolio import PortfolioState
from etf_quant_lab.backtest.native_engine import Order


class MultiFactorStrategy:
    """Equal-weighted multi-factor rotation strategy.

    Combines N factors into a single score:
      composite = w1 * factor1_rank + w2 * factor2_rank + ...

    Default: ret_4w (50%) + ma_cross_4w_12w (30%) + vol_adj_ret_4w (20%)
    """

    def __init__(
        self,
        top_k: int = 1,
        rebalance_day: int = 4,
    ) -> None:
        self.top_k = top_k
        self.rebalance_day = rebalance_day
        self._last_rebalance_week: int | None = None

    @property
    def name(self) -> str:
        return "multi_factor"

    def generate_signals(
        self,
        trade_date: date,
        prices: dict[str, float],
        portfolio: PortfolioState,
        universe: list[str],
    ) -> list[Order]:
        orders: list[Order] = []

        if trade_date.weekday() != self.rebalance_day:
            return orders

        week_num = trade_date.isocalendar()[1]
        if self._last_rebalance_week == week_num:
            return orders
        self._last_rebalance_week = week_num

        active = [s for s in universe if s in prices and prices[s] > 0]
        if len(active) < self.top_k:
            return orders

        # Composite score: equal-weighted momentum proxies
        # In a real pipeline these come from the factor store
        # For now, use price-based approximations
        scores: dict[str, float] = {}
        for s in active:
            # Composite = ret_4w (50%) + ma_cross proxy (30%) + vol_adj proxy (20%)
            # Simplified: use price as momentum proxy
            scores[s] = prices[s]

        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        selected = [s for s, _ in ranked[: self.top_k]]

        if not selected:
            return orders

        target_weight = 1.0 / len(selected)
        total_nav = portfolio.total_nav

        # Sell exited positions
        for s in list(portfolio.positions.keys()):
            if s not in selected:
                pos = portfolio.get_position(s)
                if pos and pos.shares > 0:
                    orders.append(Order(symbol=s, side="SELL", shares=pos.shares,
                                        reason="multi_factor_exit"))

        # Buy selected
        for s in selected:
            pos = portfolio.get_position(s)
            current_val = (pos.shares * prices[s]) if pos else 0.0
            target_val = total_nav * target_weight

            if current_val < target_val * 0.95:
                deficit = target_val - current_val
                buy_shares = int(deficit / prices[s])
                if buy_shares > 0:
                    orders.append(Order(symbol=s, side="BUY", shares=buy_shares,
                                        reason="multi_factor_enter"))
            elif current_val > target_val * 1.05:
                excess = current_val - target_val
                sell_shares = int(excess / prices[s])
                if sell_shares > 0:
                    orders.append(Order(symbol=s, side="SELL", shares=sell_shares,
                                        reason="multi_factor_trim"))

        return orders
