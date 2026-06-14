"""Feature computation engine — PIT-constrained factor calculation.

All factor computations are stateless and PIT-aware:
  - They only use data available at the signal_as_of date
  - They operate on a single symbol's time series or a cross-section at a point in time
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

import numpy as np
import pandas as pd



# === Factor result ===

@dataclass
class FactorResult:
    """Result of a single factor computation for a specific date and symbol."""

    feature_name: str
    symbol: str
    as_of: date
    value: float
    computed_at: datetime = field(default_factory=datetime.now)
    is_valid: bool = True
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "feature_name": self.feature_name,
            "symbol": self.symbol,
            "as_of": self.as_of.isoformat(),
            "value": self.value,
            "is_valid": self.is_valid,
        }


# === Factor computation functions ===

def compute_ret_n(
    symbol: str,
    prices: pd.DataFrame,
    as_of: date,
    lookback: int,
    feature_name: str,
) -> FactorResult:
    """Compute N-period total return: (close_t / close_{t-N}) - 1.

    Uses PIT-adjusted close (close_total_return_pit) if available,
    falls back to raw close.
    """
    col = "close_total_return_pit" if "close_total_return_pit" in prices.columns else "close"

    # Get data up to as_of
    df = prices.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df[df["trade_date"] <= pd.Timestamp(as_of)]
    if len(df) < lookback + 1:
        return FactorResult(
            feature_name=feature_name, symbol=symbol, as_of=as_of,
            value=float("nan"), is_valid=False,
            error=f"Need {lookback + 1} days, have {len(df)}",
        )

    df = df.sort_values("trade_date").tail(lookback + 1)
    start_price = df[col].iloc[0]
    end_price = df[col].iloc[-1]

    if start_price <= 0:
        return FactorResult(
            feature_name=feature_name, symbol=symbol, as_of=as_of,
            value=float("nan"), is_valid=False, error="Zero start price",
        )

    ret = (end_price / start_price) - 1.0
    return FactorResult(
        feature_name=feature_name, symbol=symbol, as_of=as_of,
        value=float(ret), is_valid=True,
    )


def compute_vol_n(
    symbol: str,
    prices: pd.DataFrame,
    as_of: date,
    lookback: int,
    feature_name: str,
    annualize: bool = True,
) -> FactorResult:
    """Compute N-period annualized volatility.

    Uses daily log returns, then annualizes by sqrt(252).
    """
    col = "close_total_return_pit" if "close_total_return_pit" in prices.columns else "close"

    df = prices.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df[df["trade_date"] <= pd.Timestamp(as_of)]
    if len(df) < lookback + 1:
        return FactorResult(
            feature_name=feature_name, symbol=symbol, as_of=as_of,
            value=float("nan"), is_valid=False,
            error=f"Need {lookback + 1} days, have {len(df)}",
        )

    df = df.sort_values("trade_date").tail(lookback + 1)
    prices_series = df[col].values

    # Compute daily log returns
    log_returns = np.diff(np.log(prices_series))
    if len(log_returns) < 2:
        return FactorResult(
            feature_name=feature_name, symbol=symbol, as_of=as_of,
            value=float("nan"), is_valid=False, error="Too few returns",
        )

    daily_vol = float(np.std(log_returns, ddof=1))
    annual_vol = daily_vol * np.sqrt(252) if annualize else daily_vol

    return FactorResult(
        feature_name=feature_name, symbol=symbol, as_of=as_of,
        value=annual_vol, is_valid=True,
    )


def compute_cross_sectional_rank(
    factor_values: dict[str, float],
    feature_name: str,
    as_of: date,
) -> dict[str, FactorResult]:
    """Compute cross-sectional percentile rank for a factor.

    Maps raw factor values to [0, 1] ranks across all symbols at a point in time.
    Higher factor value → higher rank.
    """
    results: dict[str, FactorResult] = {}

    valid = {s: v for s, v in factor_values.items() if not np.isnan(v)}
    if len(valid) < 2:
        for s in factor_values:
            results[s] = FactorResult(
                feature_name=feature_name, symbol=s, as_of=as_of,
                value=float("nan"), is_valid=False,
                error=f"Need >= 2 valid values, have {len(valid)}",
            )
        return results

    symbols = list(valid.keys())
    values = np.array([valid[s] for s in symbols])
    ranks = (np.argsort(np.argsort(values)) + 1) / len(values)  # [0, 1]

    for s, r in zip(symbols, ranks):
        results[s] = FactorResult(
            feature_name=feature_name, symbol=s, as_of=as_of,
            value=float(r), is_valid=True,
        )

    # NaN values
    for s in factor_values:
        if s not in results:
            results[s] = FactorResult(
                feature_name=feature_name, symbol=s, as_of=as_of,
                value=float("nan"), is_valid=False, error="No valid value",
            )

    return results


# === Factory for standard factors ===

_FACTOR_REGISTRY: dict[str, dict] = {
    "ret_1w": {"fn": compute_ret_n, "kwargs": {"lookback": 5}},
    "ret_4w": {"fn": compute_ret_n, "kwargs": {"lookback": 20}},
    "vol_4w": {"fn": compute_vol_n, "kwargs": {"lookback": 20, "annualize": True}},
}


def compute_factor(
    name: str,
    symbol: str,
    prices: pd.DataFrame,
    as_of: date,
) -> FactorResult:
    """Compute a single factor for a single symbol at a point in time."""
    if name not in _FACTOR_REGISTRY:
        return FactorResult(
            feature_name=name, symbol=symbol, as_of=as_of,
            value=float("nan"), is_valid=False,
            error=f"Unknown factor: {name}",
        )

    entry = _FACTOR_REGISTRY[name]
    fn = entry["fn"]
    kwargs = entry.get("kwargs", {})
    return fn(symbol=symbol, prices=prices, as_of=as_of, feature_name=name, **kwargs)
