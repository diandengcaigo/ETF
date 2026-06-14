"""Walk-forward (rolling window) backtest framework.

Splits historical data into sequential train/test windows:
  Train: N years → Test: M years → slide forward by step

Each window produces a set of strategy results, enabling out-of-sample
performance assessment and overfitting detection.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from etf_quant_lab.backtest.native_engine import (
    NativeBacktestEngine, Strategy,
)
from loguru import logger


@dataclass
class WindowResult:
    """Results for a single train/test window."""

    window_id: int
    train_start: date
    train_end: date
    test_start: date
    test_end: date
    strategy_name: str
    total_return_pct: float = 0.0
    annualized_return_pct: float = 0.0
    annualized_volatility_pct: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown_pct: float = 0.0
    trade_count: int = 0

    def to_dict(self) -> dict:
        return {
            "window_id": self.window_id,
            "train_start": self.train_start.isoformat(),
            "train_end": self.train_end.isoformat(),
            "test_start": self.test_start.isoformat(),
            "test_end": self.test_end.isoformat(),
            "strategy": self.strategy_name,
            "total_return_pct": round(self.total_return_pct, 2),
            "annualized_return_pct": round(self.annualized_return_pct, 2),
            "annualized_volatility_pct": round(self.annualized_volatility_pct, 2),
            "sharpe_ratio": round(self.sharpe_ratio, 2),
            "max_drawdown_pct": round(self.max_drawdown_pct, 2),
            "trade_count": self.trade_count,
        }


class WalkForwardBacktest:
    """Rolling window walk-forward backtest.

    Usage:
        wf = WalkForwardBacktest(
            train_years=2, test_years=1, step_years=1,
        )
        results = wf.run(strategy, price_data, universe, start, end)
    """

    def __init__(
        self,
        train_years: int = 2,
        test_years: int = 1,
        step_years: int = 1,
        initial_cash: float = 1_000_000,
    ) -> None:
        self.train_years = train_years
        self.test_years = test_years
        self.step_years = step_years
        self.initial_cash = initial_cash

    def generate_windows(
        self, start: date, end: date
    ) -> list[tuple[date, date, date, date]]:
        """Generate (train_start, train_end, test_start, test_end) windows."""
        windows = []
        train_start = start

        while True:
            train_end = self._add_years(train_start, self.train_years)
            test_start = train_end + timedelta(days=1)
            test_end = self._add_years(test_start, self.test_years)

            if test_end > end:
                break

            windows.append((train_start, train_end, test_start, test_end))
            train_start = self._add_years(train_start, self.step_years)

        return windows

    def run(
        self,
        strategy: Strategy,
        price_data: pd.DataFrame,
        universe: list[str],
        start: date,
        end: date,
    ) -> list[WindowResult]:
        """Run walk-forward backtest across all windows."""
        windows = self.generate_windows(start, end)
        results: list[WindowResult] = []

        for i, (train_s, train_e, test_s, test_e) in enumerate(windows):
            logger.info(
                f"Window {i+1}/{len(windows)}: "
                f"train={train_s}→{train_e}, test={test_s}→{test_e}"
            )

            # Run on test window
            engine = NativeBacktestEngine(initial_cash=self.initial_cash, seed=42)
            result = engine.run(
                strategy, price_data,
                start=test_s, end=test_e, universe=universe,
            )

            wr = WindowResult(
                window_id=i + 1,
                train_start=train_s,
                train_end=train_e,
                test_start=test_s,
                test_end=test_e,
                strategy_name=strategy.name,
                total_return_pct=result.total_return_pct,
                annualized_return_pct=result.annualized_return_pct,
                annualized_volatility_pct=result.annualized_volatility_pct,
                sharpe_ratio=result.sharpe_ratio,
                max_drawdown_pct=result.max_drawdown_pct,
                trade_count=len(result.trade_audit),
            )
            results.append(wr)

        return results

    def compare(
        self,
        strategies: dict[str, Strategy],
        price_data: pd.DataFrame,
        universe: list[str],
        start: date,
        end: date,
    ) -> pd.DataFrame:
        """Run walk-forward for multiple strategies and return comparison.

        Returns DataFrame with columns:
          window, strategy, return, sharpe, max_dd, trades
        """
        all_rows = []
        for name, strat in strategies.items():
            wrs = self.run(strat, price_data, universe, start, end)
            for wr in wrs:
                all_rows.append(wr.to_dict())

        return pd.DataFrame(all_rows)

    @staticmethod
    def compute_oos_stability(results: list[WindowResult]) -> dict:
        """Compute out-of-sample stability metrics.

        Returns:
            dict with mean/median/std/min/max of key metrics across windows.
        """
        if not results:
            return {}

        returns = [r.annualized_return_pct for r in results]
        sharpes = [r.sharpe_ratio for r in results]

        return {
            "n_windows": len(results),
            "return_mean": round(float(np.mean(returns)), 2),
            "return_std": round(float(np.std(returns)), 2),
            "return_min": round(float(np.min(returns)), 2),
            "return_max": round(float(np.max(returns)), 2),
            "sharpe_mean": round(float(np.mean(sharpes)), 2),
            "sharpe_std": round(float(np.std(sharpes)), 2),
            "positive_windows": sum(1 for r in returns if r > 0),
            "negative_windows": sum(1 for r in returns if r <= 0),
        }

    @staticmethod
    def _add_years(d: date, years: int) -> date:
        """Add N years to a date, handling leap years."""
        try:
            return d.replace(year=d.year + years)
        except ValueError:
            # Feb 29 → Feb 28
            return d.replace(year=d.year + years, day=28)
