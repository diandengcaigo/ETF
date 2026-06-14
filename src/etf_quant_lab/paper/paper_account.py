"""Paper trading account — simulated execution with risk controls.

Independent from the backtest engine. Paper Account tracks a simulated
portfolio with:
  - Signal approval state machine (PENDING → APPROVED → EXECUTED)
  - Kill Switch: NAV drawdown > 15% → halt all signals
  - Shadow Mode: 4 consecutive weeks underperforming cash → no live signals
  - Reconciliation: Paper NAV vs Backtest NAV comparison
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional

from loguru import logger


# ---- State Machine ----

class SignalState(str, Enum):
    PENDING = "PENDING"       # Awaiting approval
    APPROVED = "APPROVED"     # Approved, awaiting execution
    EXECUTED = "EXECUTED"     # Executed
    REJECTED = "REJECTED"     # Rejected (Kill Switch / Shadow)
    FAILED = "FAILED"         # Execution failed


@dataclass
class PaperSignal:
    """A signal going through the paper approval pipeline."""

    signal_id: str
    symbol: str
    side: str  # BUY / SELL
    shares: int
    target_price: float = 0.0
    state: SignalState = SignalState.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    approved_at: Optional[datetime] = None
    executed_at: Optional[datetime] = None
    executed_price: float = 0.0
    executed_shares: int = 0
    rejection_reason: str = ""

    def approve(self) -> None:
        self.state = SignalState.APPROVED
        self.approved_at = datetime.now()

    def execute(self, price: float, shares: int) -> None:
        self.state = SignalState.EXECUTED
        self.executed_at = datetime.now()
        self.executed_price = price
        self.executed_shares = shares

    def reject(self, reason: str) -> None:
        self.state = SignalState.REJECTED
        self.rejection_reason = reason

    def fail(self, reason: str) -> None:
        self.state = SignalState.FAILED
        self.rejection_reason = reason


# ---- Kill Switch & Shadow Mode ----

class PaperMode(str, Enum):
    LIVE = "LIVE"       # Normal operation
    SHADOW = "SHADOW"   # Track but don't execute
    HALTED = "HALTED"   # Kill switch triggered


@dataclass
class RiskState:
    """Tracks risk conditions for Kill Switch and Shadow Mode."""

    peak_nav: float = 0.0
    current_nav: float = 0.0
    consecutive_underperform_weeks: int = 0
    mode: PaperMode = PaperMode.LIVE

    @property
    def drawdown_pct(self) -> float:
        if self.peak_nav <= 0:
            return 0.0
        return (self.current_nav - self.peak_nav) / self.peak_nav * 100

    def update(self, nav: float, cash_return: float, strategy_return: float) -> None:
        """Update risk state after each period."""
        self.current_nav = nav
        if nav > self.peak_nav:
            self.peak_nav = nav

        # Kill Switch: drawdown > 15%
        if self.drawdown_pct < -15.0:
            self.mode = PaperMode.HALTED
            logger.error(f"KILL SWITCH: drawdown {self.drawdown_pct:.1f}% < -15%")

        # Shadow Mode: 4 consecutive weeks underperforming cash
        if strategy_return <= cash_return:
            self.consecutive_underperform_weeks += 1
            if self.consecutive_underperform_weeks >= 4:
                self.mode = PaperMode.SHADOW
                logger.warning(
                    f"SHADOW MODE: {self.consecutive_underperform_weeks} weeks "
                    f"underperforming cash"
                )
        else:
            self.consecutive_underperform_weeks = 0
            if self.mode == PaperMode.SHADOW:
                self.mode = PaperMode.LIVE
                logger.info("Exiting shadow mode — strategy outperforming cash again")

    def should_approve(self) -> bool:
        """Check if signals should be approved in current mode."""
        return self.mode == PaperMode.LIVE

    def should_execute(self) -> bool:
        """Check if signals should be executed in current mode."""
        return self.mode in (PaperMode.LIVE,)


# ---- Paper Account ----

@dataclass
class PaperPosition:
    symbol: str
    shares: int = 0
    avg_cost: float = 0.0


@dataclass
class PaperAccount:
    """Simulated trading account with risk controls.

    Usage:
        account = PaperAccount(initial_cash=1_000_000)
        signal = PaperSignal("sig_1", "SH.510300", "BUY", 1000)
        account.approve(signal)   # PENDING → APPROVED (or REJECTED)
        account.execute(signal, price=3.50)  # APPROVED → EXECUTED
    """

    initial_cash: float = 1_000_000
    cash: float = 1_000_000
    positions: dict[str, PaperPosition] = field(default_factory=dict)
    risk: RiskState = field(default_factory=lambda: RiskState(peak_nav=1_000_000))
    signals: list[PaperSignal] = field(default_factory=list)
    nav_history: list[tuple[date, float]] = field(default_factory=list)

    @property
    def total_nav(self) -> float:
        pos_value = sum(
            p.shares * p.avg_cost for p in self.positions.values()
        )
        return self.cash + pos_value

    def approve(self, signal: PaperSignal) -> None:
        """Run signal through approval pipeline."""
        self.signals.append(signal)

        # Kill Switch check
        if self.risk.mode == PaperMode.HALTED:
            signal.reject("KILL SWITCH active")
            return

        # Shadow Mode check
        if self.risk.mode == PaperMode.SHADOW:
            signal.reject("SHADOW MODE — tracking only")
            return

        signal.approve()

    def execute(self, signal: PaperSignal, price: float) -> bool:
        """Execute an approved signal."""
        if signal.state != SignalState.APPROVED:
            return False

        if self.risk.mode == PaperMode.HALTED:
            signal.fail("KILL SWITCH triggered during execution")
            return False

        if signal.side == "BUY":
            cost = signal.shares * price
            if self.cash < cost:
                signal.fail("Insufficient cash")
                return False
            self.cash -= cost
            if signal.symbol not in self.positions:
                self.positions[signal.symbol] = PaperPosition(symbol=signal.symbol)
            pos = self.positions[signal.symbol]
            pos.shares += signal.shares
            pos.avg_cost = price
        elif signal.side == "SELL":
            if signal.symbol not in self.positions:
                signal.fail("No position to sell")
                return False
            pos = self.positions[signal.symbol]
            if pos.shares < signal.shares:
                signal.fail("Insufficient shares")
                return False
            pos.shares -= signal.shares
            self.cash += signal.shares * price
            if pos.shares == 0:
                del self.positions[signal.symbol]

        signal.execute(price, signal.shares)
        return True

    def update_risk(
        self, d: date, prices: dict[str, float], cash_return: float = 0.0
    ) -> None:
        """Update NAV and risk state for a new period."""
        # Mark to market
        for sym, pos in self.positions.items():
            if sym in prices:
                pass  # avg_cost used as NAV proxy

        nav = self.total_nav
        self.nav_history.append((d, nav))
        strategy_return = (nav / self.initial_cash - 1) * 100 if d != self.nav_history[0][0] else 0
        self.risk.update(nav, cash_return, strategy_return)

    def reconcile_with_backtest(self, backtest_nav: float) -> dict:
        """Compare Paper NAV with Backtest NAV. Returns reconciliation report."""
        diff = self.total_nav - backtest_nav
        diff_pct = (diff / backtest_nav * 100) if backtest_nav > 0 else 0

        return {
            "paper_nav": self.total_nav,
            "backtest_nav": backtest_nav,
            "difference": diff,
            "difference_pct": round(diff_pct, 4),
            "within_tolerance": abs(diff_pct) < 1.0,
            "mode": self.risk.mode.value,
            "drawdown_pct": round(self.risk.drawdown_pct, 2),
        }

    def get_signal_summary(self) -> dict:
        """Get summary statistics for all signals."""
        states = {}
        for s in self.signals:
            states[s.state.value] = states.get(s.state.value, 0) + 1
        return {
            "total": len(self.signals),
            **states,
            "approval_rate": states.get("EXECUTED", 0) / max(len(self.signals), 1) * 100,
        }
