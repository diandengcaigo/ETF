"""Vintage disclosure — dual-view research reporting.

AS_KNOWN_THEN: What the strategy would have actually traded on
  (only data available at the time of signal generation).

LATEST_RESTATED: What the data looks like after all revisions
  (full hindsight, for comparison/audit).

Differences between the two views indicate data revisions and
help assess the impact of using restated data in backtesting.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from loguru import logger


@dataclass
class VintageDisclosure:
    """Dual-view comparison for a single date or period."""

    symbol: str
    as_of: datetime
    as_known_then_value: float = 0.0
    latest_restated_value: float = 0.0
    difference_pct: float = 0.0
    exceeds_threshold: bool = False
    threshold_pct: float = 1.0  # Warn if difference > 1%

    def __post_init__(self):
        if self.latest_restated_value != 0:
            self.difference_pct = abs(
                (self.as_known_then_value - self.latest_restated_value)
                / self.latest_restated_value
            ) * 100
        self.exceeds_threshold = self.difference_pct > self.threshold_pct


class DualViewReporter:
    """Generate AS_KNOWN_THEN vs LATEST_RESTATED comparison reports.

    Usage:
        reporter = DualViewReporter(artifacts_dir=Path("artifacts"))
        reporter.compare(
            symbol="SH.510300",
            as_of=datetime(2024, 6, 30, 18, 0),
            as_known_then=DataFrame(...),
            latest_restated=DataFrame(...),
        )
    """

    def __init__(self, artifacts_dir: Path = Path("artifacts")) -> None:
        self._report_dir = artifacts_dir / "reports" / "vintage_disclosure"
        self._report_dir.mkdir(parents=True, exist_ok=True)

    def compare(
        self,
        symbol: str,
        as_of: datetime,
        as_known_then: pd.DataFrame,
        latest_restated: pd.DataFrame,
        threshold_pct: float = 1.0,
    ) -> Path:
        """Generate a dual-view comparison report.

        Args:
            symbol: Instrument symbol
            as_of: System time of the signal
            as_known_then: DataFrame as it was at signal time
            latest_restated: DataFrame with all revisions applied
            threshold_pct: Warn if any difference exceeds this %

        Returns:
            Path to the generated report.
        """
        disclosures: list[VintageDisclosure] = []

        if "close" in as_known_then.columns and "close" in latest_restated.columns:
            akt_dates = set(pd.to_datetime(as_known_then["trade_date"]).dt.date)
            lrt_dates = set(pd.to_datetime(latest_restated["trade_date"]).dt.date)
            common_dates = sorted(akt_dates & lrt_dates)
            for d in common_dates:
                akt_val = float(
                    as_known_then[pd.to_datetime(as_known_then["trade_date"]).dt.date == d]["close"].iloc[0]
                )
                lrt_val = float(
                    latest_restated[pd.to_datetime(latest_restated["trade_date"]).dt.date == d]["close"].iloc[0]
                )
                disclosures.append(
                    VintageDisclosure(
                        symbol=symbol,
                        as_of=as_of,
                        as_known_then_value=akt_val,
                        latest_restated_value=lrt_val,
                        threshold_pct=threshold_pct,
                    )
                )

        # Flag any exceeding threshold
        warnings = [d for d in disclosures if d.exceeds_threshold]
        if warnings:
            logger.warning(
                f"Vintage disclosure: {len(warnings)} of {len(disclosures)} "
                f"dates exceed {threshold_pct}% threshold for {symbol}"
            )

        # Generate report
        report = {
            "report_type": "vintage_disclosure",
            "symbol": symbol,
            "as_of": as_of.isoformat(),
            "generated_at": datetime.now().isoformat(),
            "dates_compared": len(disclosures),
            "threshold_pct": threshold_pct,
            "exceeded_count": len(warnings),
            "max_difference_pct": max(
                (d.difference_pct for d in disclosures), default=0.0
            ),
            "disclosures": [
                {
                    "date": d.as_of.isoformat() if isinstance(d.as_of, datetime) else str(d.as_of),
                    "as_known_then": d.as_known_then_value,
                    "latest_restated": d.latest_restated_value,
                    "difference_pct": round(d.difference_pct, 4),
                }
                for d in disclosures
            ],
        }

        path = self._report_dir / f"vintage_{symbol}_{as_of.strftime('%Y%m%d')}.json"
        with open(path, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        logger.info(f"Dual-view report → {path}")
        return path
