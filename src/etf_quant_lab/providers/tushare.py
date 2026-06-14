"""Tushare data provider implementation.

Tushare Pro is the Tier 2 data source. Requires a registered token
(free registration at https://tushare.pro). 

Without a token, the provider gracefully degrades — health_check reports
unavailable, fetch operations raise clear errors.

Token is read from environment variable TUSHARE_TOKEN or ~/.tushare.token.
"""

from __future__ import annotations

import os
import time
from datetime import date
from pathlib import Path
from typing import Optional

import pandas as pd

from etf_quant_lab.providers.protocol import (
    MarketDataProvider,
    HealthStatus,
)


# Symbol mapping: our format → Tushare format
# SH.510300 → 510300.SH, SZ.159920 → 159920.SZ
def _to_tushare_symbol(symbol: str) -> str:
    """Convert our symbol format to Tushare's.

    SH.510300 → 510300.SH
    SZ.159920 → 159920.SZ
    """
    if symbol.startswith("SH."):
        return f"{symbol[3:]}.SH"
    elif symbol.startswith("SZ."):
        return f"{symbol[3:]}.SZ"
    return symbol


def _get_token() -> Optional[str]:
    """Get Tushare token from environment or config file."""
    token = os.environ.get("TUSHARE_TOKEN")
    if token:
        return token
    # Check ~/.tushare.token
    token_file = Path.home() / ".tushare.token"
    if token_file.exists():
        return token_file.read_text().strip()
    return None


class TushareProvider(MarketDataProvider):
    """Tushare Pro market data provider.

    Requires a Tushare Pro token (free registration).
    Without a token, gracefully reports unavailable.

    Symbol format: internally "SH.510300", converted to Tushare's "510300.SH".
    """

    def __init__(self) -> None:
        self._pro = None
        self._token = _get_token()
        self._available = self._token is not None

    @property
    def name(self) -> str:
        return "tushare"

    @property
    def is_available(self) -> bool:
        return self._available

    def _get_pro(self):
        """Lazy-init Tushare Pro API. Raises if no token."""
        if not self._token:
            raise RuntimeError(
                "Tushare token not configured. "
                "Register at https://tushare.pro, then set TUSHARE_TOKEN env var "
                "or create ~/.tushare.token"
            )
        if self._pro is None:
            import tushare as ts
            ts.set_token(self._token)
            self._pro = ts.pro_api()
        return self._pro

    # ---- health check ----

    def health_check(self) -> HealthStatus:
        if not self._available:
            return HealthStatus(
                ok=False,
                message="Tushare token not configured",
                provider=self.name,
            )
        try:
            pro = self._get_pro()
            t0 = time.monotonic()
            df = pro.trade_cal(exchange="SSE", start_date="20240101", end_date="20240105")
            latency_ms = (time.monotonic() - t0) * 1000
            if df is not None and len(df) > 0:
                return HealthStatus(
                    ok=True,
                    message=f"OK — {len(df)} calendar rows in {latency_ms:.0f}ms",
                    provider=self.name,
                    latency_ms=latency_ms,
                )
            return HealthStatus(
                ok=False,
                message="Tushare returned empty response",
                provider=self.name,
            )
        except Exception as e:
            return HealthStatus(
                ok=False,
                message=f"Tushare error: {e}",
                provider=self.name,
            )

    # ---- instrument list ----

    def fetch_instruments(self, as_of: Optional[date] = None) -> list[dict]:
        """Fetch ETF list from Tushare.

        Uses fund_basic() with market='E' (ETF only).
        """
        pro = self._get_pro()
        df = pro.fund_basic(market="E")

        if df is None or len(df) == 0:
            return []

        instruments: list[dict] = []
        for _, row in df.iterrows():
            ts_code = row.get("ts_code", "")
            name = row.get("name", "")

            # Convert Tushare code to our format
            if ts_code.endswith(".SH"):
                symbol = f"SH.{ts_code.replace('.SH', '')}"
            elif ts_code.endswith(".SZ"):
                symbol = f"SZ.{ts_code.replace('.SZ', '')}"
            else:
                continue

            instruments.append({
                "symbol": symbol,
                "name": name,
                "category": "EQUITY_ETF",
                "source": "tushare",
                "raw_code": ts_code,
            })

        return instruments

    # ---- daily bars ----

    def fetch_daily_bars(
        self, symbol: str, start: date, end: date
    ) -> pd.DataFrame:
        """Fetch daily OHLCV bars via Tushare fund_daily().

        Returns DataFrame with standardized columns:
          trade_date, open, high, low, close, volume, amount
        """
        pro = self._get_pro()
        ts_symbol = _to_tushare_symbol(symbol)

        start_str = start.strftime("%Y%m%d")
        end_str = end.strftime("%Y%m%d")

        raw = pro.fund_daily(ts_code=ts_symbol, start_date=start_str, end_date=end_str)

        if raw is None or len(raw) == 0:
            return pd.DataFrame(
                columns=["trade_date", "open", "high", "low", "close", "volume", "amount"]
            )

        # Map Tushare fields to canonical
        df = pd.DataFrame()
        df["trade_date"] = pd.to_datetime(raw["trade_date"]).dt.date
        df["open"] = pd.to_numeric(raw.get("open", 0), errors="coerce")
        df["high"] = pd.to_numeric(raw.get("high", 0), errors="coerce")
        df["low"] = pd.to_numeric(raw.get("low", 0), errors="coerce")
        df["close"] = pd.to_numeric(raw.get("close", 0), errors="coerce")
        df["volume"] = pd.to_numeric(raw.get("vol", 0), errors="coerce").fillna(0).astype(int)
        df["amount"] = pd.to_numeric(raw.get("amount", 0), errors="coerce")

        df = df.dropna(subset=["trade_date"])
        df = df.sort_values("trade_date").reset_index(drop=True)

        return df[["trade_date", "open", "high", "low", "close", "volume", "amount"]]
