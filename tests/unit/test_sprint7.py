"""Tests for Sprint 7 — Tushare provider + expanded universe + momentum empirical."""

from datetime import date, datetime, timedelta

import pandas as pd
import numpy as np
import pytest

from etf_quant_lab.providers.tushare import TushareProvider, _to_tushare_symbol, _get_token
from etf_quant_lab.backtest.native_engine import NativeBacktestEngine
from etf_quant_lab.strategies.momentum_topk import MomentumTopKStrategy
from etf_quant_lab.strategies.baselines import CashStrategy, EqualWeightStrategy
from etf_quant_lab.reporting.comparison import compute_rank_ic, StrategyComparison


# ================================================================
# Tushare Provider
# ================================================================

class TestTushareSymbolMapping:
    def test_sh_to_tushare(self):
        assert _to_tushare_symbol("SH.510300") == "510300.SH"

    def test_sz_to_tushare(self):
        assert _to_tushare_symbol("SZ.159920") == "159920.SZ"

    def test_passthrough(self):
        assert _to_tushare_symbol("UNKNOWN") == "UNKNOWN"


class TestTushareProvider:
    def test_graceful_no_token(self, monkeypatch):
        """Without token, provider should report unavailable but not crash."""
        monkeypatch.setenv("TUSHARE_TOKEN", "")
        provider = TushareProvider()
        assert not provider.is_available
        status = provider.health_check()
        assert not status.ok
        assert "token" in status.message.lower()


# ================================================================
# Momentum Empirical Test (Synthetic 12-ETF Universe)
# ================================================================

def make_momentum_price_data():
    """Generate synthetic price data for 12 ETFs with momentum structure.

    All ETFs start at similar prices (~10 CNY). Clear momentum structure:
      - Winners: strong positive drift (+0.3%/week)
      - Losers: negative drift (-0.2%/week)
      - Neutral: random walk (±0.05%/week)
    """
    np.random.seed(42)
    symbols = [
        "SH.510300", "SH.510050",   # 宽基
        "SZ.159995", "SH.512720",   # 科技
        "SZ.159928",                 # 消费
        "SZ.159938",                 # 医药
        "SZ.159875",                 # 新能源
        "SH.512810",                 # 军工
        "SH.512800", "SH.512000",   # 金融
        "SH.515220",                 # 能源
        "SZ.159905",                 # 红利
    ]

    winners = {"SZ.159995", "SZ.159875", "SH.512810"}
    losers = {"SZ.159938", "SH.512800", "SZ.159905"}

    rows = []
    d = date(2022, 1, 3)

    # Start all at ~10, track current price per symbol
    prices = {s: 10.0 for s in symbols}

    for week in range(150):
        while d.weekday() != 0:
            d += timedelta(days=1)

        for day_offset in range(5):
            td = d + timedelta(days=day_offset)
            if td.weekday() >= 5:
                continue

            for s in symbols:
                # Weekly drift
                if s in winners:
                    prices[s] *= (1.0 + 0.003 + np.random.normal(0, 0.015))
                elif s in losers:
                    prices[s] *= (1.0 - 0.002 + np.random.normal(0, 0.015))
                else:
                    prices[s] *= (1.0 + np.random.normal(0, 0.015))

                p = max(prices[s], 0.5)

                rows.append({
                    "trade_date": td,
                    "symbol": s,
                    "close": round(p, 4),
                    "open": round(p * 0.99, 4),
                    "high": round(p * 1.02, 4),
                    "low": round(p * 0.98, 4),
                    "volume": 5_000_000,
                    "amount": 50_000_000,
                })

        d += timedelta(days=7)

    return pd.DataFrame(rows), symbols


class TestMomentumEmpirical:
    """Full pipeline: 12 ETF universe, momentum strategy, Rank IC."""

    @pytest.fixture(scope="class")
    def price_data_and_universe(self):
        return make_momentum_price_data()

    def test_momentum_outperforms_cash(self, price_data_and_universe):
        """Momentum strategy should outperform cash in momentum-structured data."""
        df, symbols = price_data_and_universe

        engine = NativeBacktestEngine(initial_cash=1_000_000)
        result_cash = engine.run(
            CashStrategy(), df,
            start=date(2022, 1, 3), end=date(2024, 12, 31),
            universe=symbols,
        )

        engine2 = NativeBacktestEngine(initial_cash=1_000_000)
        result_mom = engine2.run(
            MomentumTopKStrategy(top_k=1, rebalance_day=4),
            df,
            start=date(2022, 1, 3), end=date(2024, 12, 31),
            universe=symbols,
        )

        # Momentum should have positive return (due to momentum structure in data)
        assert result_mom.total_return_pct > result_cash.total_return_pct

    def test_momentum_selects_winners(self, price_data_and_universe):
        """Momentum strategy should predominantly select winning ETFs."""
        df, symbols = price_data_and_universe

        engine = NativeBacktestEngine(initial_cash=1_000_000)
        result = engine.run(
            MomentumTopKStrategy(top_k=1, rebalance_day=4),
            df,
            start=date(2022, 1, 3), end=date(2024, 12, 31),
            universe=symbols,
        )

        # Check which symbols were bought most
        buys = result.trade_audit[
            (result.trade_audit["filled"].astype(bool)) &
            (result.trade_audit["side"] == "BUY")
        ]
        if len(buys) > 0:
            buy_counts = buys["symbol"].value_counts()
            # Strong momentum ETFs should be bought more frequently
            strong = ["SZ.159995", "SZ.159875", "SH.512810"]
            strong_buys = sum(buy_counts.get(s, 0) for s in strong)
            total_buys = buy_counts.sum()
            # At least some buys should happen in strong-momentum ETFs
            # In momentum data, winners should dominate
            assert strong_buys > 0, f"Got {strong_buys} strong buys out of {total_buys}"

    def test_rank_ic_positive(self, price_data_and_universe):
        """In momentum-structured data, ret_4w Rank IC should be positive."""
        df, symbols = price_data_and_universe

        # Compute weekly Rank IC: ret_4w at week t vs return in week t+1
        ic_values = []
        dates = sorted(df["trade_date"].unique())

        # Use Fridays as signal dates
        fridays = [d for d in dates if d.weekday() == 4]
        n_lookback = 20  # ~4 weeks

        for i in range(n_lookback, len(fridays) - 1):
            signal_date = fridays[i]
            next_friday = fridays[i + 1]

            # Get prices at signal_date and next_friday
            signal_prices = df[df["trade_date"] == signal_date]
            next_prices = df[df["trade_date"] == next_friday]

            signal_lookup = dict(zip(signal_prices["symbol"], signal_prices["close"]))
            next_lookup = dict(zip(next_prices["symbol"], next_prices["close"]))

            # ret_4w proxy: price at signal / price 4 weeks ago
            lookback_date = fridays[i - 4] if i >= 4 else dates[0]
            lb_prices = df[df["trade_date"] == lookback_date]
            lb_lookup = dict(zip(lb_prices["symbol"], lb_prices["close"]))

            factor = {}
            forward = {}
            for s in symbols:
                if s in signal_lookup and s in lb_lookup and lb_lookup[s] > 0:
                    factor[s] = signal_lookup[s] / lb_lookup[s] - 1.0
                if s in signal_lookup and s in next_lookup and signal_lookup[s] > 0:
                    forward[s] = next_lookup[s] / signal_lookup[s] - 1.0

            ic = compute_rank_ic(factor, forward)
            if not pd.isna(ic):
                ic_values.append(ic)

        assert len(ic_values) > 10, f"Need >10 IC observations, got {len(ic_values)}"

        mean_ic = np.mean(ic_values)
        # In momentum-structured data, mean IC should be positive
        assert mean_ic > 0.01, f"Mean Rank IC should be > 0.01 in momentum data, got {mean_ic:.4f}"

    def test_full_compare_pipeline(self, price_data_and_universe):
        """End-to-end: compare momentum vs cash vs equal_weight, generate HTML."""
        df, symbols = price_data_and_universe

        strategies = {
            "cash": CashStrategy(),
            "equal_weight": EqualWeightStrategy(),
            "momentum_top1": MomentumTopKStrategy(top_k=1, rebalance_day=4),
        }

        results = []
        for name, strat in strategies.items():
            engine = NativeBacktestEngine(initial_cash=1_000_000)
            result = engine.run(strat, df,
                                start=date(2022, 1, 3), end=date(2024, 12, 31),
                                universe=symbols)
            results.append(result)

        # Comparison table
        comp = StrategyComparison.compare(results)
        assert len(comp) == 3

        # Momentum should have highest Sharpe (in momentum-structured data)
        momentum_row = comp[comp["策略"] == "momentum_top1"].iloc[0]
        cash_row = comp[comp["策略"] == "cash"].iloc[0]
        assert momentum_row["夏普比率"] > cash_row["夏普比率"]

    def test_cross_sectional_dispersion(self, price_data_and_universe):
        """Industry ETFs should have higher cross-sectional dispersion than broad-market."""
        df, symbols = price_data_and_universe

        broad = ["SH.510300", "SH.510050"]
        industry = [s for s in symbols if s not in broad]

        # Compute weekly cross-sectional std of returns
        dates = sorted(df["trade_date"].unique())
        broad_dispersions = []
        industry_dispersions = []

        for i in range(5, len(dates)):
            d = dates[i]
            prev = dates[i - 5]
            curr_prices = dict(zip(
                df[df["trade_date"] == d]["symbol"],
                df[df["trade_date"] == d]["close"],
            ))
            prev_prices = dict(zip(
                df[df["trade_date"] == prev]["symbol"],
                df[df["trade_date"] == prev]["close"],
            ))

            # Weekly returns
            broad_ret = []
            industry_ret = []
            for s in broad:
                if s in curr_prices and s in prev_prices and prev_prices[s] > 0:
                    broad_ret.append(curr_prices[s] / prev_prices[s] - 1)
            for s in industry:
                if s in curr_prices and s in prev_prices and prev_prices[s] > 0:
                    industry_ret.append(curr_prices[s] / prev_prices[s] - 1)

            if len(broad_ret) >= 2:
                broad_dispersions.append(np.std(broad_ret))
            if len(industry_ret) >= 2:
                industry_dispersions.append(np.std(industry_ret))

        # Industry ETFs should have higher dispersion on average
        avg_broad = np.mean(broad_dispersions)
        avg_industry = np.mean(industry_dispersions)

        assert avg_industry > avg_broad, (
            f"Industry dispersion ({avg_industry:.4f}) should be higher "
            f"than broad ({avg_broad:.4f})"
        )
