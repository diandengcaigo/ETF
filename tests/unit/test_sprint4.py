"""Tests for Sprint 4 — signal supersession, momentum strategy, comparison, reporting."""

from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from etf_quant_lab.strategies.signal_supersession import SignalContract, SignalValidator
from etf_quant_lab.strategies.momentum_topk import MomentumTopKStrategy
from etf_quant_lab.strategies.baselines import CashStrategy, BuyHoldStrategy
from etf_quant_lab.reporting.comparison import StrategyComparison, ComparisonRow, compute_rank_ic
from etf_quant_lab.backtest.native_engine import (
    NativeBacktestEngine, BacktestResult, Order,
)
from etf_quant_lab.backtest.portfolio import PortfolioState


# ================================================================
# Signal Supersession
# ================================================================

class TestSignalContract:
    def test_create(self):
        s = SignalContract(symbol="SH.510300", target_weight=0.5, reason="test")
        assert s.symbol == "SH.510300"
        assert s.sequence_no == 1
        assert len(s.contract_id) == 8

    def test_not_expired_no_valid_until(self):
        s = SignalContract(symbol="TEST")
        assert not s.is_expired()

    def test_expired(self):
        s = SignalContract(
            symbol="TEST",
            valid_until=datetime(2024, 1, 1),
        )
        assert s.is_expired(at=datetime(2024, 6, 1))

    def test_not_expired_future(self):
        future = datetime.now() + timedelta(days=30)
        s = SignalContract(symbol="TEST", valid_until=future)
        assert not s.is_expired()

    def test_supersedes_chain(self):
        s1 = SignalContract(symbol="X", sequence_no=1)
        s2 = SignalContract(
            symbol="X", sequence_no=2,
            supersedes_contract_id=s1.contract_id,
        )
        assert s2.supersedes_contract_id == s1.contract_id
        assert s2.sequence_no > s1.sequence_no

    def test_frozen(self):
        s = SignalContract(symbol="TEST")
        with pytest.raises(Exception):
            s.sequence_no = 99  # type: ignore


class TestSignalValidator:
    def test_accept_first_signal(self):
        v = SignalValidator()
        s = SignalContract(symbol="X", sequence_no=1)
        ok, msg = v.accept(s)
        assert ok is True
        assert v.get_last_sequence("X") == 1

    def test_reject_lower_sequence(self):
        v = SignalValidator()
        v.accept(SignalContract(symbol="X", sequence_no=5))
        ok, msg = v.accept(SignalContract(symbol="X", sequence_no=3))
        assert ok is False
        assert "sequence_no=3" in msg

    def test_reject_equal_sequence(self):
        v = SignalValidator()
        v.accept(SignalContract(symbol="X", sequence_no=5))
        ok, msg = v.accept(SignalContract(symbol="X", sequence_no=5))
        assert ok is False

    def test_reject_expired(self):
        v = SignalValidator()
        s = SignalContract(
            symbol="X", sequence_no=10,
            valid_until=datetime(2024, 1, 1),
        )
        ok, msg = v.accept(s, now=datetime(2024, 6, 1))
        assert ok is False
        assert "expired" in msg.lower()

    def test_reject_unverified_bundle(self):
        v = SignalValidator(verified_bundles={"bundle_ok"})
        s = SignalContract(
            symbol="X", sequence_no=1,
            bundle_id="unverified_bundle",
        )
        ok, msg = v.accept(s)
        assert ok is False
        assert "not verified" in msg.lower()

    def test_accept_verified_bundle(self):
        v = SignalValidator(verified_bundles={"bundle_abc"})
        s = SignalContract(
            symbol="X", sequence_no=1,
            bundle_id="bundle_abc",
        )
        ok, msg = v.accept(s)
        assert ok is True

    def test_verify_bundle(self):
        v = SignalValidator()
        v.verify_bundle("new_bundle")
        s = SignalContract(symbol="X", sequence_no=1, bundle_id="new_bundle")
        ok, _ = v.accept(s)
        assert ok is True

    def test_per_symbol_sequence(self):
        v = SignalValidator()
        v.accept(SignalContract(symbol="A", sequence_no=3))
        v.accept(SignalContract(symbol="B", sequence_no=1))
        assert v.get_last_sequence("A") == 3
        assert v.get_last_sequence("B") == 1


# ================================================================
# Momentum Top-K Strategy
# ================================================================

class TestMomentumStrategy:
    def test_name(self):
        s = MomentumTopKStrategy(top_k=1)
        assert s.name == "momentum_top1"

    def test_no_rebalance_on_non_friday(self):
        s = MomentumTopKStrategy(rebalance_day=4)
        portfolio = PortfolioState(cash=100000)
        orders = s.generate_signals(
            date(2024, 1, 2),  # Tuesday
            {"A": 10.0}, portfolio, ["A", "B"],
        )
        assert len(orders) == 0

    def test_rebalance_on_friday(self):
        s = MomentumTopKStrategy(top_k=1, rebalance_day=4)
        portfolio = PortfolioState(cash=100000)
        orders = s.generate_signals(
            date(2024, 1, 5),  # Friday
            {"SH.510300": 3.5, "SH.510050": 2.5},
            portfolio,
            ["SH.510300", "SH.510050"],
        )
        # Should generate buy orders for top_k
        assert len(orders) > 0

    def test_skip_same_week(self):
        """Should not rebalance twice in the same week."""
        s = MomentumTopKStrategy(top_k=1, rebalance_day=4)
        portfolio = PortfolioState(cash=100000)
        prices = {"SH.510300": 3.5, "SH.510050": 2.5}
        universe = ["SH.510300", "SH.510050"]

        orders1 = s.generate_signals(date(2024, 1, 5), prices, portfolio, universe)
        assert len(orders1) > 0

        # Second Friday call in same week should be no-op
        orders2 = s.generate_signals(date(2024, 1, 5), prices, portfolio, universe)
        assert len(orders2) == 0

    def test_sells_exited_positions(self):
        """Should sell positions that are no longer in top_k."""
        s = MomentumTopKStrategy(top_k=1, rebalance_day=4)
        portfolio = PortfolioState(cash=100000)
        portfolio.buy("SH.510050", 1000, price=2.5)  # Hold B

        orders = s.generate_signals(
            date(2024, 1, 5),  # Friday
            {"SH.510300": 3.5, "SH.510050": 2.5},
            portfolio,
            ["SH.510300", "SH.510050"],
        )
        # Should have a sell for SH.510050 (not top_k)
        sells = [o for o in orders if o.side == "SELL"]
        assert len(sells) > 0


# ================================================================
# Strategy Comparison
# ================================================================

class TestComparisonRow:
    def test_from_result(self):
        r = BacktestResult(
            run_id="test", strategy_name="test_strat",
            start_date=date(2024, 1, 1), end_date=date(2024, 6, 30),
            nav_history=[(date(2024, 1, 1), 100000), (date(2024, 6, 30), 105000)],
            trade_audit=pd.DataFrame(),
            final_nav=105000, total_return_pct=5.0,
            annualized_return_pct=10.0, annualized_volatility_pct=15.0,
            sharpe_ratio=0.67, max_drawdown_pct=-5.0,
        )
        row = ComparisonRow.from_result(r)
        assert row.strategy == "test_strat"
        assert row.total_return_pct == 5.0
        assert row.calmar_ratio == 2.0  # 10/5


class TestStrategyComparison:
    def test_compare_multiple(self):
        r1 = BacktestResult("id1", "cash", date(2024,1,1), date(2024,6,30),
                            [], pd.DataFrame(), 100000, 0, 0, 0, 0, 0)
        r2 = BacktestResult("id2", "buy_hold", date(2024,1,1), date(2024,6,30),
                            [], pd.DataFrame(), 105000, 5, 10, 15, 0.67, -5)
        df = StrategyComparison.compare([r1, r2])
        assert len(df) == 2
        assert "夏普比率" in df.columns

    def test_to_html(self, tmp_path):
        r = BacktestResult("id1", "cash", date(2024,1,1), date(2024,6,30),
                           [(date(2024,1,1), 100000)], pd.DataFrame(),
                           100000, 0, 0, 0, 0, 0)
        path = StrategyComparison.to_html([r], tmp_path / "report.html")
        assert path.exists()
        content = path.read_text()
        assert "ETF Quant Lab" in content
        assert "重要声明" in content


# ================================================================
# Rank IC
# ================================================================

class TestRankIC:
    def test_perfect_positive(self):
        factor = {"A": 1.0, "B": 2.0, "C": 3.0, "D": 4.0}
        forward = {"A": 0.01, "B": 0.02, "C": 0.03, "D": 0.04}
        ic = compute_rank_ic(factor, forward)
        assert ic == pytest.approx(1.0)

    def test_perfect_negative(self):
        factor = {"A": 1.0, "B": 2.0, "C": 3.0, "D": 4.0}
        forward = {"A": 0.04, "B": 0.03, "C": 0.02, "D": 0.01}
        ic = compute_rank_ic(factor, forward)
        assert ic == pytest.approx(-1.0)

    def test_insufficient_data(self):
        factor = {"A": 1.0, "B": 2.0}
        forward = {"A": 0.01, "B": 0.02}
        ic = compute_rank_ic(factor, forward)
        assert pd.isna(ic)  # Need at least 3

    def test_mismatched_symbols(self):
        factor = {"A": 1.0, "B": 2.0, "C": 3.0, "D": 4.0}
        forward = {"A": 0.01, "B": 0.02, "X": 0.03, "Y": 0.04}  # C, D missing
        ic = compute_rank_ic(factor, forward)
        # A, B, C, D ∩ A, B, X, Y = {A, B} — 2 symbols, < 3 threshold
        assert pd.isna(ic)


# ================================================================
# Integration: Full pipeline with momentum strategy
# ================================================================

def make_multi_symbol_data(symbols, start, days):
    """Generate multi-symbol price data."""
    rows = []
    d = start
    base_prices = {"SH.510300": 3.50, "SH.510050": 2.50, "SH.513100": 1.80}
    for i in range(days):
        if d.weekday() >= 5:
            d += timedelta(days=1)
            continue
        for sym in symbols:
            base = base_prices.get(sym, 10.0)
            rows.append({
                "trade_date": d,
                "symbol": sym,
                "close": base + i * 0.02,
                "open": base + i * 0.02,
                "high": base + i * 0.03,
                "low": base + i * 0.01,
                "volume": 1000000,
                "amount": 10000000,
            })
        d += timedelta(days=1)
    return pd.DataFrame(rows)


class TestMomentumBacktest:
    def test_momentum_vs_cash(self):
        """Momentum strategy should make trading decisions (not just hold cash)."""
        symbols = ["SH.510300", "SH.510050", "SH.513100"]
        df = make_multi_symbol_data(symbols, date(2024, 1, 2), days=60)

        engine = NativeBacktestEngine(initial_cash=1000000)
        result = engine.run(
            MomentumTopKStrategy(top_k=1, rebalance_day=4),
            df, start=date(2024, 1, 2), end=date(2024, 3, 29),
        )

        assert len(result.nav_history) > 0
        # Should have at least some trades
        filled = result.trade_audit[result.trade_audit["filled"] == True]
        assert len(filled) > 0

    def test_full_comparison_pipeline(self, tmp_path):
        """End-to-end: run 3 strategies, compare, generate HTML report."""
        symbols = ["SH.510300", "SH.510050"]
        df = make_multi_symbol_data(symbols, date(2024, 1, 2), days=60)

        engine = NativeBacktestEngine(initial_cash=1000000)
        r_cash = engine.run(CashStrategy(), df,
                            start=date(2024, 1, 2), end=date(2024, 3, 29))
        r_mom = engine.run(MomentumTopKStrategy(top_k=1, rebalance_day=4),
                           df, start=date(2024, 1, 2), end=date(2024, 3, 29))

        # Compare
        comp = StrategyComparison.compare([r_cash, r_mom])
        assert len(comp) == 2

        # Generate HTML
        path = StrategyComparison.to_html(
            [r_cash, r_mom],
            tmp_path / "report.html",
        )
        assert path.exists()
        content = path.read_text()
        assert "momentum_top1" in content
