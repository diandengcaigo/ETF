"""Portfolio state — cash, positions, NAV tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional


@dataclass
class Position:
    """A single position in the portfolio."""

    symbol: str
    shares: int = 0
    avg_cost: float = 0.0  # Average cost per share
    market_value: float = 0.0  # Current market value (set externally)


@dataclass
class PortfolioState:
    """Portfolio state at a point in time.

    Tracks:
      - cash: Available cash (CNY)
      - positions: dict of symbol → Position
      - nav_history: list of (date, nav) snapshots
      - initial_cash: Starting cash for return calculation
    """

    cash: float = 0.0
    initial_cash: float = 0.0
    positions: dict[str, Position] = field(default_factory=dict)
    nav_history: list[tuple[date, float]] = field(default_factory=list)
    date: Optional[date] = None
    unsettled_cash: float = 0.0  # Cash from sells not yet available

    @property
    def total_nav(self) -> float:
        """Total NAV = cash + unsettled + market value of positions."""
        positions_value = sum(p.market_value for p in self.positions.values())
        return self.cash + self.unsettled_cash + positions_value

    @property
    def total_positions_value(self) -> float:
        """Total market value of all positions."""
        return sum(p.market_value for p in self.positions.values())

    @property
    def available_cash(self) -> float:
        """Cash available for new purchases."""
        return self.cash

    def record_nav(self, d: date) -> None:
        """Record NAV snapshot for this date."""
        self.date = d
        self.nav_history.append((d, self.total_nav))

    def update_prices(self, prices: dict[str, float]) -> None:
        """Mark positions to market with current prices."""
        for symbol, price in prices.items():
            if symbol in self.positions:
                self.positions[symbol].market_value = (
                    self.positions[symbol].shares * price
                )

    def can_afford(self, amount: float, fee_reserve: float = 0.0) -> bool:
        """Check if portfolio can afford a purchase (including fee reserve)."""
        return self.available_cash >= amount + fee_reserve

    def buy(self, symbol: str, shares: int, price: float, fee: float = 0.0) -> bool:
        """Execute a buy order. Returns True on success."""
        cost = shares * price + fee
        if not self.can_afford(cost):
            return False

        self.cash -= cost

        if symbol not in self.positions:
            self.positions[symbol] = Position(symbol=symbol)

        pos = self.positions[symbol]
        if pos.shares == 0:
            pos.avg_cost = price
        else:
            total_cost = pos.shares * pos.avg_cost + shares * price
            pos.avg_cost = total_cost / (pos.shares + shares)
        pos.shares += shares

        return True

    def sell(self, symbol: str, shares: int, price: float, fee: float = 0.0) -> bool:
        """Execute a sell order. Returns True on success."""
        if symbol not in self.positions:
            return False
        pos = self.positions[symbol]
        if pos.shares < shares:
            return False

        proceeds = shares * price - fee
        pos.shares -= shares
        self.cash += proceeds

        if pos.shares == 0:
            del self.positions[symbol]

        return True

    def get_position(self, symbol: str) -> Optional[Position]:
        """Get position for a symbol, or None."""
        return self.positions.get(symbol)
