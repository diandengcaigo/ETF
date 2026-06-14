"""PIT Cross-sectional Transform + Gate B evidence generation.

The cross-sectional transform ensures:
  1. Only symbols active in the Universe at as_of are included
  2. Delisted/unlisted ETFs are excluded
  3. Uses the SnapshotBundle's Universe snapshot for composition
  4. Records available symbol count for each date

Gate B evidence:
  - feature_availability_report.json
  - pit_cross_section_report.json
  - Missing bias analysis (basic coverage stats)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from etf_quant_lab.features.availability import FeatureAvailabilityContract
from loguru import logger


@dataclass
class CrossSectionResult:
    """Result of a cross-sectional transform at a single date."""

    as_of: date
    universe_symbols: list[str]  # Symbols in universe at as_of
    active_symbols: list[str]     # Symbols with valid price data
    factor_results: dict[str, float]  # symbol → factor value
    excluded_delisted: list[str] = field(default_factory=list)
    excluded_no_data: list[str] = field(default_factory=list)


class PITCrossSection:
    """PIT-constrained cross-sectional transform.

    Ensures no look-ahead bias when computing cross-sectional features:
      - Only includes symbols active in the universe snapshot at as_of
      - Excludes delisted (active_to < as_of) and unlisted (active_from > as_of)
      - Uses available prices at the signal date
    """

    def __init__(
        self,
        universe_snapshot: Optional[dict[date, list[str]]] = None,
    ) -> None:
        """Initialize with a universe snapshot dict: date → [symbols]."""
        self._universe = universe_snapshot or {}

    def transform(
        self,
        as_of: date,
        prices: pd.DataFrame,
        universe_override: Optional[list[str]] = None,
    ) -> CrossSectionResult:
        """Perform PIT cross-sectional transform at a single date.

        Args:
            as_of: The signal calculation date
            prices: DataFrame with [trade_date, symbol, close, ...]
            universe_override: Override universe for this date (e.g., from SnapshotBundle)

        Returns:
            CrossSectionResult with active symbols and their close prices.
        """
        # Determine universe
        if universe_override:
            universe_symbols = universe_override
        else:
            # Find closest universe snapshot ≤ as_of
            universe_symbols = self._get_universe_at(as_of)

        # Get prices for as_of date
        day_data = prices.copy()
        day_data["trade_date"] = pd.to_datetime(day_data["trade_date"])
        day_prices = day_data[day_data["trade_date"] == pd.Timestamp(as_of)]
        day_prices_lookup = dict(zip(day_prices["symbol"], day_prices["close"]))

        excluded_no_data = []
        factor_results = {}
        active_symbols = []

        for symbol in sorted(universe_symbols):
            if symbol in day_prices_lookup and day_prices_lookup[symbol] > 0:
                active_symbols.append(symbol)
                factor_results[symbol] = float(day_prices_lookup[symbol])
            else:
                excluded_no_data.append(symbol)

        return CrossSectionResult(
            as_of=as_of,
            universe_symbols=universe_symbols,
            active_symbols=active_symbols,
            factor_results=factor_results,
            excluded_no_data=excluded_no_data,
        )

    def _get_universe_at(self, as_of: date) -> list[str]:
        """Get universe at or before as_of."""
        dates = sorted(d for d in self._universe if d <= as_of)
        if not dates:
            return []
        return self._universe[dates[-1]]


class GateBEvidence:
    """Generate Gate B evidence reports for feature pipeline validation.

    Evidence includes:
      1. Feature availability report (per-contract validation)
      2. PIT cross-section report (symbol counts, exclusions)
      3. Coverage statistics (missing data bias)
    """

    def __init__(self, artifacts_dir: Path = Path("artifacts")) -> None:
        self._evidence_dir = artifacts_dir / "evidence" / "gate_b"
        self._evidence_dir.mkdir(parents=True, exist_ok=True)

    def generate_feature_availability_report(
        self,
        contracts: list[FeatureAvailabilityContract],
        validation_results: list[dict],
    ) -> Path:
        """Generate feature availability contract validation report."""
        report = {
            "report_type": "feature_availability",
            "generated_at": datetime.now().isoformat(),
            "contracts": [c.to_dict() for c in contracts],
            "validations": validation_results,
            "all_passed": all(v.get("passed", False) for v in validation_results),
        }
        path = self._evidence_dir / "feature_availability_report.json"
        with open(path, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        logger.info(f"Feature availability report → {path}")
        return path

    def generate_cross_section_report(
        self,
        cross_section_results: list[CrossSectionResult],
    ) -> Path:
        """Generate PIT cross-section validation report."""
        dates = []
        universe_counts = []
        active_counts = []
        excluded_counts = []

        for r in cross_section_results:
            dates.append(r.as_of.isoformat())
            universe_counts.append(len(r.universe_symbols))
            active_counts.append(len(r.active_symbols))
            excluded_counts.append(len(r.excluded_no_data))

        report = {
            "report_type": "pit_cross_section",
            "generated_at": datetime.now().isoformat(),
            "dates": dates,
            "universe_symbol_count": universe_counts,
            "active_symbol_count": active_counts,
            "excluded_count": excluded_counts,
            "avg_coverage_pct": (
                sum(active_counts) / sum(universe_counts) * 100
                if sum(universe_counts) > 0 else 0
            ),
        }
        path = self._evidence_dir / "pit_cross_section_report.json"
        with open(path, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        logger.info(f"Cross-section report → {path}")
        return path

    def generate_coverage_report(
        self,
        feature_name: str,
        total_observations: int,
        valid_observations: int,
        missing_pct: float,
    ) -> Path:
        """Generate feature coverage statistics report."""
        report = {
            "report_type": "coverage",
            "feature_name": feature_name,
            "generated_at": datetime.now().isoformat(),
            "total_observations": total_observations,
            "valid_observations": valid_observations,
            "missing_pct": missing_pct,
            "coverage_acceptable": missing_pct < 10.0,
        }
        path = self._evidence_dir / f"coverage_{feature_name}.json"
        with open(path, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        return path
