"""Integration tests for backtest engine, strategies, and accounting."""

from datetime import date, timedelta

import pandas as pd
import pytest

from etf_quant_lab.backtest.portfolio import PortfolioState, Position
from etf_quant_lab.backtest.settlement import (
    SettlementPolicy, TradeFee, NegativeCashPolicy, FeeReserveMode
)
from etf_quant_lab.backtest.lot_rounding import (
    compute_buy_shares, compute_sell_shares, round_down_to_lot,
    AllocationTarget, sort_by_deterministic_order,
)
from etf_quant_lab.backtest.native_engine import (
    NativeBacktestEngine, Order, verify_accounting_identity,
)
from etf_quant_lab.strategies.baselines import (
    EqualWeightStrategy, BuyHoldStrategy, CashStrategy,
)


# ================================================================
# PortfolioState
# ================================================================

class TestPortfolioState:
    def test_initial_state(self):
        p = PortfolioState(cash=100000, initial_cash=100000)
        assert p.cash == 100000
        assert p.available_cash == 100000
        assert p.total_nav == 100000
        assert len(p.positions) == 0

    def test_buy_success(self):
        p = PortfolioState(cash=10000)
        ok = p.buy("SH.510300", 1000, price=3.50, fee=5.0)
        assert ok is True
        assert p.get_position("SH.510300").shares == 1000
        assert p.cash == 10000 - 3500 - 5  # 6495

    def test_buy_insufficient_cash(self):
        p = PortfolioState(cash=100)
        ok = p.buy("SH.510300", 1000, price=10.0)
        assert ok is False
        assert "SH.510300" not in p.positions

    def test_sell_success(self):
        p = PortfolioState(cash=10000)
        p.buy("SH.510300", 1000, price=3.50, fee=5.0)
        ok = p.sell("SH.510300", 500, price=4.00, fee=5.0)
        assert ok is True
        assert p.get_position("SH.510300").shares == 500

    def test_sell_all_clears_position(self):
        p = PortfolioState(cash=10000)
        p.buy("SH.510300", 100, price=10.0)
        p.sell("SH.510300", 100, price=12.0)
        assert p.get_position("SH.510300") is None

    def test_sell_more_than_owned(self):
        p = PortfolioState(cash=10000)
        p.buy("SH.510300", 100, price=10.0)
        ok = p.sell("SH.510300", 200, price=12.0)
        assert ok is False
        assert p.get_position("SH.510300").shares == 100

    def test_avg_cost_on_multiple_buys(self):
        p = PortfolioState(cash=100000)
        p.buy("SH.510300", 1000, price=3.00)  # 3000
        p.buy("SH.510300", 1000, price=4.00)  # 4000
        pos = p.get_position("SH.510300")
        assert pos.shares == 2000
        assert pos.avg_cost == pytest.approx(3.50)

    def test_record_nav(self):
        p = PortfolioState(cash=10000, initial_cash=10000)
        p.record_nav(date(2024, 1, 2))
        assert len(p.nav_history) == 1
        assert p.nav_history[0][1] == 10000


# ================================================================
# SettlementPolicy
# ================================================================

class TestSettlementPolicy:
    def test_default_conservative(self):
        sp = SettlementPolicy()
        assert sp.sell_proceeds_available_same_day is False
        assert sp.negative_cash_policy == NegativeCashPolicy.FAIL_CLOSED

    def test_can_trade_sufficient(self):
        sp = SettlementPolicy()
        ok, reason = sp.can_trade(10000, 5000)
        assert ok is True
        assert reason == ""

    def test_can_trade_insufficient_fail_closed(self):
        sp = SettlementPolicy()
        ok, reason = sp.can_trade(100, 5000)
        assert ok is False
        assert "FAIL_CLOSED" in reason

    def test_fee_reserve(self):
        sp = SettlementPolicy(fee_reserve_enabled=True, fee_reserve_pct=0.001)
        reserve = sp.compute_fee_reserve(10000)
        assert reserve == 10.0  # 0.1% of 10000

    def test_no_fee_reserve_when_disabled(self):
        sp = SettlementPolicy(fee_reserve_enabled=False)
        assert sp.compute_fee_reserve(10000) == 0.0


class TestTradeFee:
    def test_estimate_etf_buy(self):
        fee = TradeFee.estimate(10000, is_sell=False)
        assert fee.stamp_tax == 0  # ETFs exempt
        assert fee.commission == 1.0  # 0.01%

    def test_estimate_etf_sell(self):
        fee = TradeFee.estimate(10000, is_sell=True)
        assert fee.stamp_tax == 0


# ================================================================
# Lot Rounding
# ================================================================

class TestLotRounding:
    def test_round_down_to_lot(self):
        assert round_down_to_lot(1234, 100) == 1200
        assert round_down_to_lot(99, 100) == 0
        assert round_down_to_lot(100, 100) == 100

    def test_compute_buy_shares(self):
        shares = compute_buy_shares(10000, price=3.50, lot_size=100)
        # 10000 / 3.50 = 2857.14 → 2800 (28 lots)
        assert shares == 2800

    def test_compute_buy_shares_with_fee_reserve(self):
        shares = compute_buy_shares(10000, price=3.50, lot_size=100, fee_reserve=10)
        # (10000 - 10) / 3.50 = 2854.28 → 2800
        assert shares == 2800

    def test_compute_buy_shares_zero_price(self):
        assert compute_buy_shares(10000, price=0, lot_size=100) == 0

    def test_compute_sell_allow_fractional(self):
        # Position 250 shares, target 0 → sell all 250
        sell = compute_sell_shares(250, 0, lot_size=100, allow_fractional_sell=True)
        assert sell == 250

    def test_compute_sell_whole_lots_only(self):
        sell = compute_sell_shares(250, 0, lot_size=100, allow_fractional_sell=False)
        assert sell == 200


# ================================================================
# Deterministic Ordering
# ================================================================

class TestDeterministicOrdering:
    def test_sort_by_score(self):
        targets = [
            AllocationTarget("A", 0.3, score=0.5),
            AllocationTarget("B", 0.3, score=0.9),
            AllocationTarget("C", 0.3, score=0.1),
        ]
        sorted_t = sort_by_deterministic_order(targets)
        assert [t.symbol for t in sorted_t] == ["B", "A", "C"]

    def test_tie_break_by_symbol(self):
        """Same score, same priority, same liquidity → alphabetical symbol."""
        targets = [
            AllocationTarget("SH.510300", 0.3, score=0.5),
            AllocationTarget("SH.510050", 0.3, score=0.5),
        ]
        sorted_t = sort_by_deterministic_order(targets)
        assert sorted_t[0].symbol == "SH.510050"
        assert sorted_t[1].symbol == "SH.510300"

    def test_deterministic_reproducibility(self):
        """Sorting the same list twice should produce identical results."""
        targets = [
            AllocationTarget("C", 0.3, score=0.5, liquidity=1000),
            AllocationTarget("A", 0.3, score=0.5, liquidity=2000),
            AllocationTarget("B", 0.3, score=0.8, liquidity=500),
        ]
        r1 = [t.symbol for t in sort_by_deterministic_order(targets)]
        r2 = [t.symbol for t in sort_by_deterministic_order(targets)]
        assert r1 == r2


# ================================================================
# Native Backtest Engine
# ================================================================

def make_price_data(symbols, start, days, base_price=10.0):
    """Generate synthetic price data for testing."""
    rows = []
    d = start
    for i in range(days):
        if d.weekday() >= 5:  # Skip weekends
            d += timedelta(days=1)
            continue
        for sym in symbols:
            rows.append({
                "trade_date": d,
                "symbol": sym,
                "close": base_price + i * 0.1,
                "open": base_price + i * 0.1,
                "high": base_price + i * 0.15,
                "low": base_price + i * 0.05,
                "volume": 1000000,
                "amount": 10000000,
            })
        d += timedelta(days=1)
    return pd.DataFrame(rows)


class TestBacktestEngine:
    def test_cash_strategy_no_trades(self):
        """Cash strategy should produce zero trades, constant NAV."""
        df = make_price_data(["SH.510300"], date(2024, 1, 2), days=20)
        engine = NativeBacktestEngine(initial_cash=100000)
        result = engine.run(
            CashStrategy(), df,
            start=date(2024, 1, 2), end=date(2024, 1, 31),
        )
        assert result.final_nav == pytest.approx(100000)
        assert result.total_return_pct == 0.0
        assert len(result.trade_audit) == 0

    def test_buy_hold_buys_first_etf(self):
        """Buy-hold should buy the first ETF on day 1 and hold."""
        symbols = ["SH.510050", "SH.510300"]
        df = make_price_data(symbols, date(2024, 1, 2), days=20, base_price=3.5)

        engine = NativeBacktestEngine(initial_cash=100000)
        result = engine.run(
            BuyHoldStrategy(), df,
            start=date(2024, 1, 2), end=date(2024, 1, 31),
        )

        # Should have at least one buy trade
        buys = result.trade_audit[result.trade_audit["side"] == "BUY"]
        assert len(buys) >= 1
        # Should buy SH.510050 (alphabetically first)
        assert buys.iloc[0]["symbol"] == "SH.510050"
        # NAV should have changed (market exposure)
        assert result.final_nav != 100000

    def test_equal_weight_weekly_rebalance(self):
        """Equal-weight should rebalance weekly on Fridays."""
        symbols = ["SH.510300", "SH.510050"]
        df = make_price_data(symbols, date(2024, 1, 2), days=30, base_price=3.5)

        engine = NativeBacktestEngine(initial_cash=1000000)
        result = engine.run(
            EqualWeightStrategy(rebalance_day=4),  # Friday
            df,
            start=date(2024, 1, 2), end=date(2024, 1, 31),
        )

        # Should have some trades
        assert len(result.trade_audit) > 0
        assert len(result.nav_history) > 0
        # Final NAV should be reasonable
        assert result.final_nav > 0

    def test_empty_date_range(self):
        df = make_price_data(["SH.510300"], date(2024, 1, 2), days=5)
        engine = NativeBacktestEngine()
        result = engine.run(
            CashStrategy(), df,
            start=date(2025, 1, 1), end=date(2025, 1, 31),  # No data here
        )
        assert len(result.nav_history) == 0

    def test_lot_rounding_prevents_fractional_buys(self):
        """Buy orders should be rounded to whole lots."""
        symbols = ["SH.510300"]
        # Price such that max shares isn't a round lot
        df = make_price_data(symbols, date(2024, 1, 2), days=5, base_price=3.33)
        engine = NativeBacktestEngine(initial_cash=10000, lot_size=100)
        result = engine.run(
            BuyHoldStrategy(), df,
            start=date(2024, 1, 2), end=date(2024, 1, 10),
        )
        buys = result.trade_audit[result.trade_audit["filled"] == True]
        if len(buys) > 0:
            shares = buys.iloc[0]["filled_shares"]
            assert shares % 100 == 0, f"Shares {shares} not a round lot"

    def test_accounting_identity_cash(self):
        """Accounting identity must hold for cash strategy."""
        df = make_price_data(["SH.510300"], date(2024, 1, 2), days=20)
        engine = NativeBacktestEngine(initial_cash=100000)
        result = engine.run(CashStrategy(), df,
                            start=date(2024, 1, 2), end=date(2024, 1, 31))
        ok, msg = verify_accounting_identity(result, 100000)
        assert ok, msg

    def test_accounting_identity_buy_hold(self):
        """Accounting identity must hold for buy-hold strategy."""
        df = make_price_data(["SH.510300"], date(2024, 1, 2), days=20,
                             base_price=3.50)
        engine = NativeBacktestEngine(initial_cash=100000)
        result = engine.run(BuyHoldStrategy(), df,
                            start=date(2024, 1, 2), end=date(2024, 1, 31))
        ok, msg = verify_accounting_identity(result, 100000)
        assert ok, msg

    def test_deterministic_reproducibility(self):
        """Two runs with same seed should produce identical audit trails."""
        df = make_price_data(
            ["SH.510300", "SH.510050"], date(2024, 1, 2), days=30, base_price=3.5
        )

        engine1 = NativeBacktestEngine(seed=42)
        r1 = engine1.run(EqualWeightStrategy(), df,
                         start=date(2024, 1, 2), end=date(2024, 1, 31))

        engine2 = NativeBacktestEngine(seed=42)
        r2 = engine2.run(EqualWeightStrategy(), df,
                         start=date(2024, 1, 2), end=date(2024, 1, 31))

        # NAV history should be identical
        assert len(r1.nav_history) == len(r2.nav_history)
        for (d1, v1), (d2, v2) in zip(r1.nav_history, r2.nav_history):
            assert d1 == d2
            assert v1 == pytest.approx(v2)

    def test_no_negative_cash(self):
        """FAIL_CLOSED should prevent any trade that would cause negative cash."""
        df = make_price_data(["SH.510300"], date(2024, 1, 2), days=20,
                             base_price=3.50)
        engine = NativeBacktestEngine(
            initial_cash=10000,
            settlement_policy=SettlementPolicy(
                negative_cash_policy=NegativeCashPolicy.FAIL_CLOSED,
            ),
        )
        result = engine.run(BuyHoldStrategy(), df,
                            start=date(2024, 1, 2), end=date(2024, 1, 31))

        # No trade should have exceeded cash
        filled_buys = result.trade_audit[
            (result.trade_audit["filled"] == True) &
            (result.trade_audit["side"] == "BUY")
        ]
        total_spent = sum(
            r["filled_shares"] * r["price"] + r["fee"]
            for _, r in filled_buys.iterrows()
        )
        assert total_spent <= 10000

    def test_no_sell_without_position(self):
        """Should not be able to sell a position that doesn't exist."""
        symbols = ["SH.510300", "SH.510050"]
        df = make_price_data(symbols, date(2024, 1, 2), days=20, base_price=3.50)
        engine = NativeBacktestEngine(initial_cash=100000)
        result = engine.run(
            EqualWeightStrategy(), df,
            start=date(2024, 1, 2), end=date(2024, 1, 31),
        )
        # All sells should be filled (we own the position)
        sells = result.trade_audit[result.trade_audit["side"] == "SELL"]
        unfilled_sells = sells[sells["filled"] == False]
        # Unfilled sells should have a reason (e.g., no_position)
        for _, s in unfilled_sells.iterrows():
            assert s["reason"] != ""


@pytest.mark.network
class TestBacktestWithAKShare:
    """Live backtest with real AKShare data (requires network)."""

    def test_real_data_backtest(self):
        """Run a simple backtest with real ETF data from AKShare."""
        from etf_quant_lab.providers.akshare import AkshareProvider

        provider = AkshareProvider()
        df = provider.fetch_daily_bars(
            "SH.510300", date(2024, 1, 1), date(2024, 6, 30)
        )
        if len(df) == 0:
            pytest.skip("No data from AKShare")

        # Add symbol column
        df["symbol"] = "SH.510300"

        engine = NativeBacktestEngine(initial_cash=100000)
        result = engine.run(
            BuyHoldStrategy(), df,
            start=date(2024, 1, 2), end=date(2024, 6, 28),
        )

        assert len(result.nav_history) > 0
        assert result.final_nav > 0
        print(f"\n  Buy-hold SH.510300: NAV={result.final_nav:.0f}, "
              f"return={result.total_return_pct:.1f}%")
