"""Tests for Sprint 9 — walk-forward backtest + empirical report."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from etf_quant_lab.backtest.walk_forward import (
    WalkForwardBacktest, WindowResult,
)
from etf_quant_lab.backtest.native_engine import NativeBacktestEngine
from etf_quant_lab.strategies.momentum_topk import MomentumTopKStrategy
from etf_quant_lab.strategies.baselines import CashStrategy, EqualWeightStrategy
from etf_quant_lab.reporting.comparison import compute_rank_ic


# Reuse the synthetic data generator from Sprint 7
def make_momentum_price_data():
    np.random.seed(42)
    symbols = [
        "SH.510300", "SH.510050",
        "SZ.159995", "SH.512720",
        "SZ.159928", "SZ.159938",
        "SZ.159875", "SH.512810",
        "SH.512800", "SH.512000",
        "SH.515220", "SZ.159905",
    ]
    winners = {"SZ.159995", "SZ.159875", "SH.512810"}
    losers = {"SZ.159938", "SH.512800", "SZ.159905"}
    rows = []
    d = date(2020, 1, 6)  # Start 2020 for 5 years of data
    prices = {s: 10.0 for s in symbols}
    for week in range(260):  # 5 years
        while d.weekday() != 0:
            d += timedelta(days=1)
        for day_offset in range(5):
            td = d + timedelta(days=day_offset)
            if td.weekday() >= 5:
                continue
            for s in symbols:
                if s in winners:
                    prices[s] *= (1.0 + 0.003 + np.random.normal(0, 0.015))
                elif s in losers:
                    prices[s] *= (1.0 - 0.002 + np.random.normal(0, 0.015))
                else:
                    prices[s] *= (1.0 + np.random.normal(0, 0.015))
                p = max(prices[s], 0.5)
                rows.append({
                    "trade_date": td, "symbol": s,
                    "close": round(p, 4),
                    "open": round(p * 0.99, 4),
                    "high": round(p * 1.02, 4),
                    "low": round(p * 0.98, 4),
                    "volume": 5_000_000, "amount": 50_000_000,
                })
        d += timedelta(days=7)
    return pd.DataFrame(rows), symbols


class TestWalkForwardBacktest:
    @pytest.fixture(scope="class")
    def data(self):
        return make_momentum_price_data()

    def test_generate_windows(self):
        wf = WalkForwardBacktest(train_years=2, test_years=1, step_years=1)
        windows = wf.generate_windows(date(2020, 1, 1), date(2025, 12, 31))
        assert len(windows) >= 3  # 2020-2025 with 2+1 year windows

    def test_run_single_strategy(self, data):
        df, symbols = data
        wf = WalkForwardBacktest(train_years=2, test_years=1, step_years=1)
        results = wf.run(
            CashStrategy(), df, symbols,
            start=date(2020, 1, 6), end=date(2024, 12, 31),
        )
        assert len(results) >= 2
        for r in results:
            assert r.strategy_name == "cash"
            assert r.total_return_pct == 0.0  # Cash never changes

    def test_compare_multiple_strategies(self, data):
        df, symbols = data
        wf = WalkForwardBacktest(train_years=2, test_years=1, step_years=1)
        strategies = {
            "cash": CashStrategy(),
            "momentum_top1": MomentumTopKStrategy(top_k=1, rebalance_day=4),
            "equal_weight": EqualWeightStrategy(),
        }
        comp = wf.compare(strategies, df, symbols,
                          start=date(2020, 1, 6), end=date(2024, 12, 31))
        assert len(comp) > 0
        assert "strategy" in comp.columns
        assert "sharpe_ratio" in comp.columns

    def test_oos_stability(self, data):
        df, symbols = data
        wf = WalkForwardBacktest(train_years=2, test_years=1, step_years=1)
        results = wf.run(
            MomentumTopKStrategy(top_k=1, rebalance_day=4),
            df, symbols,
            start=date(2020, 1, 6), end=date(2024, 12, 31),
        )
        stability = WalkForwardBacktest.compute_oos_stability(results)
        assert stability["n_windows"] >= 2
        assert stability["positive_windows"] > 0  # Momentum should win most windows
        assert "return_mean" in stability

    def test_window_result_to_dict(self):
        wr = WindowResult(
            window_id=1,
            train_start=date(2020, 1, 1), train_end=date(2021, 12, 31),
            test_start=date(2022, 1, 1), test_end=date(2022, 12, 31),
            strategy_name="test",
            total_return_pct=10.5, sharpe_ratio=0.85, max_drawdown_pct=-8.2,
        )
        d = wr.to_dict()
        assert d["window_id"] == 1
        assert d["total_return_pct"] == 10.5


class TestEmpiricalReport:
    """Full empirical report pipeline: Rank IC, dispersion, stability."""

    @pytest.fixture(scope="class")
    def data(self):
        return make_momentum_price_data()

    def test_rank_ic_rolling(self, data):
        """Compute rolling 12-week Rank IC for ret_4w."""
        df, symbols = data
        ic_series = []
        dates = sorted(df["trade_date"].unique())
        fridays = [d for d in dates if d.weekday() == 4]

        for i in range(20, len(fridays) - 1):
            signal_date = fridays[i]
            next_friday = fridays[i + 1]
            lookback = fridays[i - 4] if i >= 4 else dates[0]

            sp = dict(zip(df[df["trade_date"] == signal_date]["symbol"],
                         df[df["trade_date"] == signal_date]["close"]))
            np_ = dict(zip(df[df["trade_date"] == next_friday]["symbol"],
                          df[df["trade_date"] == next_friday]["close"]))
            lb = dict(zip(df[df["trade_date"] == lookback]["symbol"],
                         df[df["trade_date"] == lookback]["close"]))

            factor = {}
            forward = {}
            for s in symbols:
                if s in sp and s in lb and lb[s] > 0:
                    factor[s] = sp[s] / lb[s] - 1.0
                if s in sp and s in np_ and sp[s] > 0:
                    forward[s] = np_[s] / sp[s] - 1.0

            ic = compute_rank_ic(factor, forward)
            if not pd.isna(ic):
                ic_series.append({"date": signal_date, "rank_ic": ic})

        assert len(ic_series) > 20
        ic_values = [x["rank_ic"] for x in ic_series]
        mean_ic = np.mean(ic_values)
        assert mean_ic > 0.005, f"Mean Rank IC too low: {mean_ic:.4f}"

    def test_cross_sectional_dispersion(self, data):
        """Industry ETFs should have higher dispersion than broad-market."""
        df, symbols = data
        broad = ["SH.510300", "SH.510050"]
        industry = [s for s in symbols if s not in broad]

        dates = sorted(df["trade_date"].unique())
        broad_disp = []
        industry_disp = []

        for i in range(5, len(dates)):
            d = dates[i]
            prev = dates[i - 5]
            cp = dict(zip(df[df["trade_date"] == d]["symbol"],
                         df[df["trade_date"] == d]["close"]))
            pp = dict(zip(df[df["trade_date"] == prev]["symbol"],
                         df[df["trade_date"] == prev]["close"]))

            br = [cp[s] / pp[s] - 1 for s in broad if s in cp and s in pp and pp[s] > 0]
            ir = [cp[s] / pp[s] - 1 for s in industry if s in cp and s in pp and pp[s] > 0]

            if len(br) >= 2:
                broad_disp.append(np.std(br))
            if len(ir) >= 2:
                industry_disp.append(np.std(ir))

        assert np.mean(industry_disp) > np.mean(broad_disp), (
            f"Industry {np.mean(industry_disp):.4f} vs Broad {np.mean(broad_disp):.4f}"
        )

    def test_full_empirical_summary(self, data):
        """Produce a complete empirical summary table."""
        df, symbols = data
        wf = WalkForwardBacktest(train_years=2, test_years=1, step_years=1)

        strategies = {
            "cash": CashStrategy(),
            "equal_weight": EqualWeightStrategy(),
            "momentum_top1": MomentumTopKStrategy(top_k=1, rebalance_day=4),
        }

        summary_rows = []
        for name, strat in strategies.items():
            results = wf.run(strat, df, symbols,
                             start=date(2020, 1, 6), end=date(2024, 12, 31))
            stability = WalkForwardBacktest.compute_oos_stability(results)
            summary_rows.append({
                "strategy": name,
                **stability,
            })

        # Verify momentum has positive mean return
        mom = [r for r in summary_rows if r["strategy"] == "momentum_top1"][0]
        assert mom["return_mean"] > 0, f"Momentum mean return: {mom['return_mean']}"
        assert mom["positive_windows"] > mom["negative_windows"], (
            f"Positive windows: {mom['positive_windows']}, "
            f"negative: {mom['negative_windows']}"
        )
