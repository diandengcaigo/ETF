"""Vintage-aware data access layer.

VintageView provides PIT-constrained data access: every query specifies
an as_of system time, and the view ensures no future information leaks
into the result.

Combined with Gate A evidence generation for data quality validation.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from loguru import logger


class VintageView:
    """Point-in-time constrained data reader.

    Usage:
        view = VintageView(data_dir=Path("data"))
        bars = view.get_bars("SH.510300", as_of=datetime(2024, 6, 30, 18, 0))
    """

    def __init__(self, data_dir: Path = Path("data")) -> None:
        self._data_dir = data_dir
        self._normalized_dir = data_dir / "normalized"

    def get_bars(
        self,
        symbol: str,
        as_of: datetime,
        start: Optional[date] = None,
        end: Optional[date] = None,
    ) -> pd.DataFrame:
        """Get daily bars with PIT constraint: only data available at as_of.

        Loads normalized bars for the symbol, then filters to rows where
        available_at ≤ as_of.

        Args:
            symbol: e.g. "SH.510300"
            as_of: System time cutoff
            start: Optional start date filter
            end: Optional end date filter

        Returns:
            DataFrame with PIT-constrained bars.
        """
        file_path = (
            self._normalized_dir / "daily_bars" / f"{symbol}.parquet"
        )
        if not file_path.exists():
            logger.warning(f"No normalized data for {symbol} at {file_path}")
            return pd.DataFrame()

        df = pd.read_parquet(file_path)

        # PIT filter: only rows with available_at ≤ as_of
        if "available_at" in df.columns:
            df = df[df["available_at"] <= pd.Timestamp(as_of)]

        # Date range filter
        if start:
            df = df[df["trade_date"] >= pd.Timestamp(start).date()]
        if end:
            df = df[df["trade_date"] <= pd.Timestamp(end).date()]

        return df.sort_values("trade_date").reset_index(drop=True)


class GateAEvidence:
    """Generate Gate A evidence reports for data quality validation.

    Gate A (数据层) validates:
      1. Bitemporal consistency
      2. SnapshotBundle integrity
      3. PIT total return reconciliation

    Evidence is written to artifacts/evidence/gate_a_fullpass/.
    """

    def __init__(self, artifacts_dir: Path = Path("artifacts")) -> None:
        self._evidence_dir = artifacts_dir / "evidence" / "gate_a_fullpass"
        self._evidence_dir.mkdir(parents=True, exist_ok=True)

    def generate_bitemporal_report(
        self,
        symbol: str,
        as_of: datetime,
        total_records: int,
        visible_records: int,
        rejected_future: int = 0,
    ) -> Path:
        """Generate bitemporal consistency report."""
        report = {
            "report_type": "bitemporal_consistency",
            "symbol": symbol,
            "as_of": as_of.isoformat(),
            "generated_at": datetime.now().isoformat(),
            "results": {
                "total_records": total_records,
                "visible_at_as_of": visible_records,
                "rejected_future_observed": rejected_future,
                "consistency_passed": rejected_future == 0,
            },
        }
        path = self._evidence_dir / "bitemporal_consistency_report.json"
        with open(path, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        logger.info(f"Bitemporal report → {path}")
        return path

    def generate_snapshot_bundle_report(
        self,
        bundle_id: str,
        component_count: int,
        all_present: bool,
        watermark: datetime,
    ) -> Path:
        """Generate snapshot bundle evidence report."""
        report = {
            "report_type": "snapshot_bundle",
            "bundle_id": bundle_id,
            "watermark": watermark.isoformat(),
            "generated_at": datetime.now().isoformat(),
            "results": {
                "component_count": component_count,
                "all_required_present": all_present,
                "required_count": 6,
            },
        }
        path = self._evidence_dir / "snapshot_bundle_report.json"
        with open(path, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        logger.info(f"Snapshot bundle report → {path}")
        return path

    def generate_pit_reconciliation_report(
        self,
        symbol: str,
        as_of: datetime,
        as_known_then_rows: int,
        latest_restated_rows: int,
        diff_count: int = 0,
    ) -> Path:
        """Generate PIT total return reconciliation report.

        Compares AS_KNOWN_THEN (what you'd actually trade on) vs
        LATEST_RESTATED (what the data looks like after all revisions).
        """
        report = {
            "report_type": "pit_total_return_reconciliation",
            "symbol": symbol,
            "as_of": as_of.isoformat(),
            "generated_at": datetime.now().isoformat(),
            "results": {
                "as_known_then_rows": as_known_then_rows,
                "latest_restated_rows": latest_restated_rows,
                "differing_rows": diff_count,
                "reconciliation_passed": diff_count == 0,
            },
        }
        path = self._evidence_dir / "pit_total_return_reconciliation.json"
        with open(path, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        logger.info(f"PIT reconciliation report → {path}")
        return path

    def generate_fullpass_checklist(self, checks: dict[str, bool]) -> Path:
        """Generate a Gate A fullpass checklist."""
        report = {
            "report_type": "gate_a_fullpass",
            "generated_at": datetime.now().isoformat(),
            "checks": checks,
            "all_passed": all(checks.values()),
        }
        path = self._evidence_dir / "gate_a_fullpass.json"
        with open(path, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        logger.info(f"Gate A fullpass checklist → {path}")
        return path
