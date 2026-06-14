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

def compute_vol_adj_ret(
    symbol: str,
    prices: pd.DataFrame,
    as_of: date,
    lookback: int = 20,
    feature_name: str = "vol_adj_ret",
) -> FactorResult:
    """Volatility-adjusted return: ret_N / vol_N.

    Higher values = better risk-adjusted momentum.
    """
    col = "close_total_return_pit" if "close_total_return_pit" in prices.columns else "close"
    df = prices.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df[df["trade_date"] <= pd.Timestamp(as_of)]

    if len(df) < lookback + 1:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=float("nan"), is_valid=False, error="Insufficient data")

    df = df.sort_values("trade_date").tail(lookback + 1)
    prices_arr = df[col].values

    ret = (prices_arr[-1] / prices_arr[0]) - 1.0
    log_returns = np.diff(np.log(prices_arr))
    daily_vol = float(np.std(log_returns, ddof=1))

    if daily_vol < 1e-10:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=float(ret), is_valid=True)

    vol_adj = ret / (daily_vol * np.sqrt(252))
    return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                        value=float(vol_adj), is_valid=True)


def compute_turnover(
    symbol: str,
    prices: pd.DataFrame,
    as_of: date,
    lookback: int = 20,
    feature_name: str = "turnover",
) -> FactorResult:
    """Average daily turnover (volume × close) over lookback period — liquidity proxy."""
    df = prices.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df[df["trade_date"] <= pd.Timestamp(as_of)]

    if len(df) < lookback:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=float("nan"), is_valid=False, error="Insufficient data")

    recent = df.sort_values("trade_date").tail(lookback)
    if "amount" in recent.columns:
        avg_turnover = float(recent["amount"].mean())
    elif "volume" in recent.columns and "close" in recent.columns:
        avg_turnover = float((recent["volume"] * recent["close"]).mean())
    else:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=float("nan"), is_valid=False, error="Missing volume/amount")

    return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                        value=avg_turnover, is_valid=True)


def compute_ma_cross(
    symbol: str,
    prices: pd.DataFrame,
    as_of: date,
    short_window: int = 20,
    long_window: int = 60,
    feature_name: str = "ma_cross",
) -> FactorResult:
    """Moving average crossover signal: short_MA / long_MA - 1.

    Values > 0 = short-term trend above long-term (bullish).
    Values < 0 = short-term below long-term (bearish).
    """
    col = "close_total_return_pit" if "close_total_return_pit" in prices.columns else "close"
    df = prices.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df[df["trade_date"] <= pd.Timestamp(as_of)]

    if len(df) < long_window:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=float("nan"), is_valid=False, error="Insufficient data")

    df = df.sort_values("trade_date").tail(long_window)
    short_ma = float(df[col].tail(short_window).mean())
    long_ma = float(df[col].mean())

    if long_ma <= 0:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=float("nan"), is_valid=False, error="Zero long MA")

    cross = (short_ma / long_ma) - 1.0
    return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                        value=float(cross), is_valid=True)


def compute_momentum_n(
    symbol: str,
    prices: pd.DataFrame,
    as_of: date,
    lookback: int = 60,
    feature_name: str = "momentum_12w",
) -> FactorResult:
    """N-period momentum: (close_t - close_{t-N}) / close_{t-N}.

    Longer-horizon momentum (12 weeks = 60 trading days).
    """
    return compute_ret_n(symbol, prices, as_of, lookback, feature_name)


def compute_rsi(
    symbol: str,
    prices: pd.DataFrame,
    as_of: date,
    period: int = 14,
    feature_name: str = "rsi_14",
) -> FactorResult:
    """Relative Strength Index (RSI) — 14-day.

    RSI = 100 - 100/(1 + avg_gain/avg_loss)
    Values > 70 = overbought, < 30 = oversold.
    """
    col = "close_total_return_pit" if "close_total_return_pit" in prices.columns else "close"
    df = prices.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df[df["trade_date"] <= pd.Timestamp(as_of)]

    if len(df) < period + 1:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=float("nan"), is_valid=False, error="Insufficient data")

    df = df.sort_values("trade_date").tail(period + 1)
    changes = df[col].diff().dropna()

    gains = changes.clip(lower=0)
    losses = (-changes).clip(lower=0)

    avg_gain = float(gains.mean())
    avg_loss = float(losses.mean())

    if avg_loss < 1e-10:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=100.0, is_valid=True)

    rs = avg_gain / avg_loss
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                        value=rsi, is_valid=True)


def compute_bb_position(
    symbol: str,
    prices: pd.DataFrame,
    as_of: date,
    period: int = 20,
    num_std: float = 2.0,
    feature_name: str = "bb_position",
) -> FactorResult:
    """Bollinger Band position: (close - lower) / (upper - lower).

    Values: 0 = at lower band, 0.5 = middle, 1.0 = at upper band.
    """
    col = "close_total_return_pit" if "close_total_return_pit" in prices.columns else "close"
    df = prices.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df[df["trade_date"] <= pd.Timestamp(as_of)]

    if len(df) < period:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=float("nan"), is_valid=False, error="Insufficient data")

    recent = df.sort_values("trade_date").tail(period)
    ma = float(recent[col].mean())
    std = float(recent[col].std())

    if std < 1e-10:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=0.5, is_valid=True)

    current = float(recent[col].iloc[-1])
    upper = ma + num_std * std
    lower = ma - num_std * std

    if upper <= lower:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=0.5, is_valid=True)

    position = (current - lower) / (upper - lower)
    return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                        value=float(np.clip(position, 0.0, 1.0)), is_valid=True)


def compute_volatility_regime(
    symbol: str,
    prices: pd.DataFrame,
    as_of: date,
    short_period: int = 20,
    long_period: int = 60,
    feature_name: str = "volatility_regime",
) -> FactorResult:
    """Volatility regime indicator: short_vol / long_vol.

    Values > 1 = high volatility regime, < 1 = low volatility regime.
    """
    col = "close_total_return_pit" if "close_total_return_pit" in prices.columns else "close"
    df = prices.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df[df["trade_date"] <= pd.Timestamp(as_of)]

    if len(df) < long_period + 1:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=float("nan"), is_valid=False, error="Insufficient data")

    df = df.sort_values("trade_date")
    short_data = df.tail(short_period + 1)
    long_data = df.tail(long_period + 1)

    short_returns = np.diff(np.log(short_data[col].values))
    long_returns = np.diff(np.log(long_data[col].values))

    short_vol = float(np.std(short_returns, ddof=1))
    long_vol = float(np.std(long_returns, ddof=1))

    if long_vol < 1e-10:
        return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                            value=1.0, is_valid=True)

    regime = short_vol / long_vol
    return FactorResult(feature_name=feature_name, symbol=symbol, as_of=as_of,
                        value=float(regime), is_valid=True)


# === Factor Registry ===

_FACTOR_REGISTRY: dict[str, dict] = {
    "ret_1w": {"fn": compute_ret_n, "kwargs": {"lookback": 5}},
    "ret_4w": {"fn": compute_ret_n, "kwargs": {"lookback": 20}},
    "vol_4w": {"fn": compute_vol_n, "kwargs": {"lookback": 20, "annualize": True}},
    "vol_adj_ret_4w": {"fn": compute_vol_adj_ret, "kwargs": {"lookback": 20}},
    "turnover_4w": {"fn": compute_turnover, "kwargs": {"lookback": 20}},
    "ma_cross_4w_12w": {"fn": compute_ma_cross, "kwargs": {"short_window": 20, "long_window": 60}},
    "momentum_12w": {"fn": compute_momentum_n, "kwargs": {"lookback": 60}},
    "rsi_14": {"fn": compute_rsi, "kwargs": {"period": 14}},
    "bb_position": {"fn": compute_bb_position, "kwargs": {"period": 20}},
    "volatility_regime": {"fn": compute_volatility_regime, "kwargs": {"short_period": 20, "long_period": 60}},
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
