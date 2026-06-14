"""Data provider adapters."""

from etf_quant_lab.providers.protocol import MarketDataProvider, HealthStatus
from etf_quant_lab.providers.akshare import AkshareProvider
from etf_quant_lab.providers.tushare import TushareProvider

__all__ = ["MarketDataProvider", "HealthStatus", "AkshareProvider", "TushareProvider"]
