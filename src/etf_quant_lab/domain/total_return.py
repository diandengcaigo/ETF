"""Point-in-Time Total Return builder.

Computes close_total_return_pit — forward-only dividend-adjusted prices.
Unlike conventional total return (which back-adjusts using ALL known dividends),
PIT total return only uses dividends that were KNOWN (observed) as of the
query's as_of system time. This prevents look-ahead bias:

  - A dividend paid on June 15 and announced June 10:
    - as_of=June 9:  NOT factored in (not yet announced)
    - as_of=June 11: factored in from June 15 forward
    - as_of=June 16: factored in from June 15 forward

Each adjustment records its action_vintage_id (snapshot that provided the data)
and a rebuild rule version. The final dataset carries a verification hash.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

from loguru import logger


@dataclass
class DistributionEvent:
    """A single corporate action (dividend, split, etc.).

    All fields are as-observed — they reflect what was known at observed_at.
    """

    symbol: str
    ex_date: date        # Ex-dividend date
    pay_date: date        # Payment date
    amount_per_share: float  # Dividend per share (CNY)
    event_type: str = "DIVIDEND"
    observed_at: datetime = field(default_factory=datetime.now)
    source_snapshot_id: str = ""


@dataclass
class PITTotalReturnResult:
    """Result of PIT total return computation."""

    df: pd.DataFrame  # With close_total_return_pit column
    as_of: datetime
    symbol: str
    action_vintage_ids: list[str] = field(default_factory=list)
    rebuild_rule_version: str = "v1.0"
    verification_hash: str = ""


class PITTotalReturnBuilder:
    """Build point-in-time total return prices.

    Usage:
        builder = PITTotalReturnBuilder()
        result = builder.build(
            prices=some_df,
            dividends=[div1, div2],
            as_of=datetime(2024, 6, 30, 18, 0),
        )
    """

    REBUILD_RULE_VERSION = "v1.0"

    def build(
        self,
        prices: pd.DataFrame,
        dividends: list[DistributionEvent],
        as_of: datetime,
        symbol: str = "",
    ) -> PITTotalReturnResult:
        """Compute PIT total return close prices.

        Args:
            prices: DataFrame with columns [trade_date, close, ...].
            dividends: List of DistributionEvents that were KNOWN at as_of.
            as_of: System time cutoff — only dividends with observed_at ≤ as_of
                   are used.
            symbol: Instrument symbol for logging.

        Returns:
            PITTotalReturnResult with the adjusted DataFrame.
        """
        if prices.empty:
            return PITTotalReturnResult(
                df=prices.copy(),
                as_of=as_of,
                symbol=symbol,
            )

        df = prices.copy()
        df = df.sort_values("trade_date").reset_index(drop=True)

        if "close" not in df.columns:
            logger.warning(f"No 'close' column in prices for {symbol}")
            return PITTotalReturnResult(df=df, as_of=as_of, symbol=symbol)

        # Filter dividends: only those observed at or before as_of
        valid_divs = [d for d in dividends if d.observed_at <= as_of]
        if not valid_divs:
            df["close_total_return_pit"] = df["close"]
            return PITTotalReturnResult(
                df=df,
                as_of=as_of,
                symbol=symbol,
                action_vintage_ids=[d.source_snapshot_id for d in valid_divs],
            )

        # Sort dividends by ex_date
        valid_divs.sort(key=lambda d: d.ex_date)

        # Build cumulative adjustment factor
        # Starting from 1.0, multiply by (1 + div/price_on_ex_date) at each ex-date
        # This is forward-only: dividends are applied FROM their ex_date ONWARD
        cum_factor = 1.0
        factors: dict[date, float] = {}  # ex_date → factor to apply from that date

        for d in valid_divs:
            # Find close price on ex_date to compute yield
            ex_row = df[df["trade_date"] == d.ex_date]
            if ex_row.empty:
                continue
            close_on_ex = ex_row["close"].iloc[0]
            if close_on_ex <= 0:
                continue

            # Dividend yield on ex-date
            div_yield = d.amount_per_share / close_on_ex
            cum_factor *= (1.0 + div_yield)
            factors[d.ex_date] = cum_factor

        # Apply factors forward
        if not factors:
            df["close_total_return_pit"] = df["close"]
        else:
            sorted_ex_dates = sorted(factors.keys())
            # For each row, find the last ex_date ≤ trade_date and apply that factor
            df["close_total_return_pit"] = df.apply(
                lambda row: self._apply_factor(row, sorted_ex_dates, factors),
                axis=1,
            )

        # Compute verification hash
        verification_hash = self._compute_hash(df, as_of)

        return PITTotalReturnResult(
            df=df,
            as_of=as_of,
            symbol=symbol,
            action_vintage_ids=list({d.source_snapshot_id for d in valid_divs}),
            rebuild_rule_version=self.REBUILD_RULE_VERSION,
            verification_hash=verification_hash,
        )

    @staticmethod
    def _apply_factor(
        row: pd.Series,
        sorted_ex_dates: list[date],
        factors: dict[date, float],
    ) -> float:
        """Apply the cumulative adjustment factor for a single row."""
        trade_date = row["trade_date"]
        close = row["close"]

        # Find the last ex_date ≤ trade_date
        factor = 1.0
        for ex_date in sorted_ex_dates:
            if ex_date <= trade_date:
                factor = factors[ex_date]
            else:
                break

        return round(close * factor, 6)

    @staticmethod
    def _compute_hash(df: pd.DataFrame, as_of: datetime) -> str:
        """Compute deterministic hash of the adjusted data."""
        csv_str = df[["trade_date", "close", "close_total_return_pit"]].to_csv(index=False)
        raw = f"{csv_str}|as_of={as_of.isoformat()}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]
