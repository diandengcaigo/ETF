"""Tests for Sprint 14 — Paper Account, Kill Switch, Shadow Mode."""

import pytest
from datetime import date, datetime

from etf_quant_lab.paper.paper_account import (
    PaperAccount, PaperSignal, PaperMode, RiskState, SignalState,
)


class TestPaperSignal:
    def test_lifecycle(self):
        s = PaperSignal("s1", "SH.510300", "BUY", 1000)
        assert s.state == SignalState.PENDING
        s.approve()
        assert s.state == SignalState.APPROVED
        s.execute(3.50, 1000)
        assert s.state == SignalState.EXECUTED
        assert s.executed_price == 3.50

    def test_reject(self):
        s = PaperSignal("s1", "TEST", "BUY", 100)
        s.reject("test rejection")
        assert s.state == SignalState.REJECTED
        assert s.rejection_reason == "test rejection"


class TestRiskState:
    def test_normal_mode(self):
        rs = RiskState(peak_nav=1000000, current_nav=1000000)
        assert rs.mode == PaperMode.LIVE
        assert rs.drawdown_pct == 0

    def test_kill_switch(self):
        rs = RiskState(peak_nav=1000000, current_nav=1000000)
        rs.update(840000, 0, -0.01)  # -16% drawdown
        assert rs.mode == PaperMode.HALTED

    def test_shadow_mode(self):
        rs = RiskState(peak_nav=1000000, current_nav=1000000)
        for _ in range(4):
            rs.update(1000000, 0.01, 0.0)  # Strategy ≤ cash for 4 weeks
        assert rs.mode == PaperMode.SHADOW

    def test_exit_shadow_mode(self):
        rs = RiskState(peak_nav=1000000, current_nav=1000000)
        for _ in range(4):
            rs.update(1000000, 0.01, 0.0)
        assert rs.mode == PaperMode.SHADOW
        rs.update(1000000, 0.01, 0.02)  # Strategy > cash
        assert rs.mode == PaperMode.LIVE

    def test_drawdown_near_threshold(self):
        rs = RiskState(peak_nav=1000000, current_nav=1000000)
        rs.update(851000, 0, 0)  # -14.9%
        assert rs.mode == PaperMode.LIVE  # Not yet triggered


class TestPaperAccount:
    @pytest.fixture
    def account(self):
        return PaperAccount(initial_cash=1_000_000)

    def test_approve_and_execute_buy(self, account):
        s = PaperSignal("s1", "SH.510300", "BUY", 1000)
        account.approve(s)
        assert s.state == SignalState.APPROVED

        ok = account.execute(s, price=3.50)
        assert ok is True
        assert s.state == SignalState.EXECUTED
        assert account.cash < 1_000_000

    def test_reject_during_kill_switch(self, account):
        account.risk.mode = PaperMode.HALTED
        s = PaperSignal("s1", "TEST", "BUY", 100)
        account.approve(s)
        assert s.state == SignalState.REJECTED

    def test_reject_during_shadow(self, account):
        account.risk.mode = PaperMode.SHADOW
        s = PaperSignal("s1", "TEST", "BUY", 100)
        account.approve(s)
        assert s.state == SignalState.REJECTED

    def test_insufficient_cash(self, account):
        s = PaperSignal("s1", "SH.510300", "BUY", 1_000_000)
        account.approve(s)
        ok = account.execute(s, price=100.0)  # 100M > 1M
        assert ok is False
        assert s.state == SignalState.FAILED

    def test_sell_without_position(self, account):
        s = PaperSignal("s1", "UNKNOWN", "SELL", 100)
        account.approve(s)
        ok = account.execute(s, price=10.0)
        assert ok is False
        assert s.state == SignalState.FAILED

    def test_full_buy_sell_cycle(self, account):
        # Buy
        s1 = PaperSignal("s1", "SH.510300", "BUY", 1000)
        account.approve(s1)
        account.execute(s1, 3.50)
        assert account.positions["SH.510300"].shares == 1000

        # Sell
        s2 = PaperSignal("s2", "SH.510300", "SELL", 500)
        account.approve(s2)
        account.execute(s2, 4.00)
        assert account.positions["SH.510300"].shares == 500

    def test_reconcile_with_backtest(self, account):
        s = PaperSignal("s1", "SH.510300", "BUY", 1000)
        account.approve(s)
        account.execute(s, 3.50)
        report = account.reconcile_with_backtest(1_000_000)
        assert report["within_tolerance"] is True

    def test_signal_summary(self, account):
        for i in range(5):
            s = PaperSignal(f"s{i}", "TEST", "BUY", 100)
            account.approve(s)
        summary = account.get_signal_summary()
        assert summary["total"] == 5

    def test_update_risk(self, account):
        account.update_risk(date(2024, 1, 5), {"SH.510300": 3.50})
        assert len(account.nav_history) == 1

    def test_execute_unapproved_rejected(self, account):
        s = PaperSignal("s1", "TEST", "BUY", 100)
        # Don't approve
        ok = account.execute(s, 10.0)
        assert ok is False
