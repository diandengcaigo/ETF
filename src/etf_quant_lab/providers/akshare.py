"""AKShare data provider implementation."""

from __future__ import annotations

import time
import re
from datetime import date
from functools import wraps
from typing import Optional, Callable

import pandas as pd
from loguru import logger

from etf_quant_lab.providers.protocol import (
    MarketDataProvider,
    HealthStatus,
)


# Mapping from AKShare raw field names → standardized field names
# Documented here for the field contract (Sprint 0.4 requirement)
_AKSHARE_DAILY_BAR_FIELD_MAP: dict[str, str] = {
    # AKShare fund_etf_hist_em returns columns that vary by version.
    # Common columns observed (akshare >= 1.12):
    "日期": "trade_date",
    "开盘": "open",
    "最高": "high",
    "最低": "low",
    "收盘": "close",
    "成交量": "volume",
    "成交额": "amount",
    # Also handle English column names (some akshare versions)
    "date": "trade_date",
    "open": "open",
    "high": "high",
    "low": "low",
    "close": "close",
    "volume": "volume",
    "amount": "amount",
}

# Known AKShare ETF symbol mapping: our symbol → AKShare symbol
# AKShare uses 6-digit codes without exchange prefix
_SYMBOL_TO_AKSHARE: dict[str, str] = {
    "SH.510300": "510300",
    "SH.510050": "510050",
    "SH.513100": "513100",
    "SZ.159920": "159920",
}


def retry_with_backoff(
    max_attempts: int = 3,
    base_delay: float = 2.0,
    backoff_factor: float = 2.0,
):
    """Decorator: retry a function with exponential backoff.

    Logs each attempt and tracks consecutive failures.
    """
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(self: "AkshareProvider", *args, **kwargs):
            last_exception = None
            for attempt in range(1, max_attempts + 1):
                try:
                    result = func(self, *args, **kwargs)
                    # Success — reset consecutive failures
                    if hasattr(self, "_consecutive_failures"):
                        if self._consecutive_failures > 0:
                            logger.info(
                                f"AKShare recovered after {self._consecutive_failures} failures"
                            )
                        self._consecutive_failures = 0
                    return result
                except Exception as e:
                    last_exception = e
                    if hasattr(self, "_consecutive_failures"):
                        self._consecutive_failures += 1
                    if attempt < max_attempts:
                        delay = base_delay * (backoff_factor ** (attempt - 1))
                        logger.warning(
                            f"AKShare attempt {attempt}/{max_attempts} failed: {e}. "
                            f"Retrying in {delay:.0f}s..."
                        )
                        time.sleep(delay)
                    else:
                        logger.error(
                            f"AKShare failed after {max_attempts} attempts: {e}"
                        )
            raise last_exception  # type: ignore
        return wrapper
    return decorator



class AkshareProvider(MarketDataProvider):
    """AKShare market data provider.

    AKShare is the Tier 1 data source for ETF historical data.
    It wraps free web APIs (东方财富, 新浪财经, etc.) and requires
    no API key. Network-dependent — may fail under rate limiting.

    Includes exponential backoff retry (max 3 attempts, 2s/4s/8s delays)
    and consecutive failure tracking for STOP conditions.

    Symbol format: internally "SH.510300", converted to AKShare's "510300".
    """

    def __init__(self) -> None:
        self._ak = None
        self._consecutive_failures: int = 0

    @property
    def consecutive_failures(self) -> int:
        """Number of consecutive failed API calls. Used by STOP conditions."""
        return self._consecutive_failures

    @property
    def name(self) -> str:
        return "akshare"

    def _get_ak(self):
        """Lazy-load akshare to allow import-time availability checks."""
        if self._ak is None:
            import akshare as ak
            self._ak = ak
        return self._ak

    # ---- symbol conversion ----

    @staticmethod
    def to_akshare_symbol(symbol: str) -> str:
        """Convert our symbol format to AKShare's.

        SH.510300 → 510300
        SZ.159920 → 159920
        """
        # Use known mapping first, then fall back to regex
        if symbol in _SYMBOL_TO_AKSHARE:
            return _SYMBOL_TO_AKSHARE[symbol]
        m = re.match(r"^(?:SH|SZ)\.(\d{6})$", symbol)
        if m:
            return m.group(1)
        return symbol  # pass through if unrecognized

    # ---- health check ----

    @retry_with_backoff(max_attempts=3, base_delay=2.0)
    def health_check(self) -> HealthStatus:
        t0 = time.monotonic()
        try:
            ak = self._get_ak()
            # Quick connectivity test: fetch 1 day of data
            df = ak.fund_etf_hist_em(
                symbol="510300",
                period="daily",
                start_date="20240101",
                end_date="20240110",
            )
            latency_ms = (time.monotonic() - t0) * 1000
            if df is not None and len(df) > 0:
                return HealthStatus(
                    ok=True,
                    message=f"OK — {len(df)} rows fetched in {latency_ms:.0f}ms",
                    provider=self.name,
                    latency_ms=latency_ms,
                )
            return HealthStatus(
                ok=False,
                message="AKShare returned empty DataFrame",
                provider=self.name,
                latency_ms=latency_ms,
            )
        except Exception as e:
            latency_ms = (time.monotonic() - t0) * 1000
            return HealthStatus(
                ok=False,
                message=f"AKShare error: {e}",
                provider=self.name,
                latency_ms=latency_ms,
            )

    # ---- instrument list ----

    def fetch_instruments(self, as_of: Optional[date] = None) -> list[dict]:
        """Fetch ETF instrument list from AKShare (新浪财经).

        Returns a list of dicts with keys: symbol, name, category, source.
        """
        ak = self._get_ak()
        df = ak.fund_etf_category_sina(symbol="ETF基金")

        if df is None or len(df) == 0:
            return []

        instruments: list[dict] = []
        for _, row in df.iterrows():
            code = str(row.get("symbol", row.get("代码", "")))
            name = str(row.get("name", row.get("名称", "")))
            if not code or not name:
                continue

            # Determine exchange from code prefix
            if code.startswith("51") or code.startswith("58"):
                symbol = f"SH.{code}"
            elif code.startswith("15") or code.startswith("16"):
                symbol = f"SZ.{code}"
            else:
                symbol = f"SH.{code}"  # default to SSE

            instruments.append({
                "symbol": symbol,
                "name": name,
                "category": self._classify_etf(name),
                "source": "akshare",
                "raw_code": code,
            })

        return instruments

    @staticmethod
    def _classify_etf(name: str) -> str:
        """Heuristic ETF classification from name."""
        if any(k in name for k in ["债", "国债", "公司债", "城投债", "转债"]):
            return "BOND_ETF"
        if any(k in name for k in ["黄金", "黄金"]):
            return "GOLD_ETF"
        if any(k in name for k in ["纳指", "标普", "恒生", "德国", "日经", "中概"]):
            return "CROSS_BORDER_ETF"
        if any(k in name for k in ["货币", "保证金", "理财"]):
            return "MONEY_MARKET_ETF"
        return "EQUITY_ETF"

    # ---- daily bars ----

    @retry_with_backoff(max_attempts=3, base_delay=2.0)
    def fetch_daily_bars(
        self, symbol: str, start: date, end: date
    ) -> pd.DataFrame:
        """Fetch daily OHLCV bars and normalize to standard schema.

        Returns DataFrame with columns:
          trade_date, open, high, low, close, volume, amount

        All prices in CNY, volume in shares, amount in CNY.
        """
        ak = self._get_ak()
        akshare_symbol = self.to_akshare_symbol(symbol)

        start_str = start.strftime("%Y%m%d")
        end_str = end.strftime("%Y%m%d")

        raw = ak.fund_etf_hist_em(
            symbol=akshare_symbol,
            period="daily",
            start_date=start_str,
            end_date=end_str,
        )

        if raw is None or len(raw) == 0:
            return pd.DataFrame(
                columns=["trade_date", "open", "high", "low", "close", "volume", "amount"]
            )

        # Normalize columns
        df = self._normalize_columns(raw)

        # Ensure standard columns exist, fill missing with NaN
        for col in ["trade_date", "open", "high", "low", "close", "volume", "amount"]:
            if col not in df.columns:
                df[col] = float("nan")

        # Sort by date, drop rows without trade_date
        df = df.dropna(subset=["trade_date"])
        df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
        df = df.sort_values("trade_date").reset_index(drop=True)

        return df[["trade_date", "open", "high", "low", "close", "volume", "amount"]]

    def _normalize_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Rename AKShare columns to standard names using the field map."""
        renamed = {}
        for col in df.columns:
            if col in _AKSHARE_DAILY_BAR_FIELD_MAP:
                renamed[col] = _AKSHARE_DAILY_BAR_FIELD_MAP[col]
        if renamed:
            df = df.rename(columns=renamed)
        return df
