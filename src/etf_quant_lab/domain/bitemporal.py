"""Bitemporal data contract.

Bitemporal records track two time dimensions:
  1. Business time (valid_from / valid_to): when the fact is true in the real world
  2. System time (observed_at): when our system learned about the fact

This prevents look-ahead bias: a query at as_of=2024-06-02 must NOT see changes
that happened in the real world on 2024-06-01 but were only observed on 2024-06-03.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional


@dataclass(frozen=True)
class BitemporalRecord:
    """A record with both business-time and system-time validity.

    Fields:
        valid_from:      Start of business-time validity (inclusive).
        valid_to:        End of business-time validity (exclusive). None = still valid.
        observed_at:     When this fact was first observed by our system (system time).
        ingested_at:     When this record was written to storage.
        published_at:    When this record became available for queries.
        source_snapshot_id: ID of the raw snapshot this record was derived from.
        record_hash:     SHA-256 hash of the record payload (for integrity).
        payload:         The actual data (dict).
    """

    valid_from: date
    valid_to: Optional[date]  # None = open-ended (still valid)
    observed_at: datetime
    ingested_at: datetime = field(default_factory=datetime.now)
    published_at: Optional[datetime] = None
    source_snapshot_id: str = ""
    record_hash: str = ""
    payload: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError(
                f"valid_to ({self.valid_to}) must be > valid_from ({self.valid_from})"
            )

    def is_visible_at(
        self,
        business_time: date,
        as_of_system_time: Optional[datetime] = None,
    ) -> bool:
        """Check if this record is visible for a given point-in-time query.

        A record is visible when:
          1. valid_from ≤ business_time < valid_to (business-time included)
          2. observed_at ≤ as_of_system_time (system knew about it by query time)

        If as_of_system_time is None, only business-time filtering is applied
        (i.e., show everything we know NOW, regardless of when we learned it).
        """
        # Business-time check
        if business_time < self.valid_from:
            return False
        if self.valid_to is not None and business_time >= self.valid_to:
            return False

        # System-time check (if requested)
        if as_of_system_time is not None:
            if self.observed_at > as_of_system_time:
                return False

        return True

    @staticmethod
    def compute_hash(payload: dict) -> str:
        """Compute SHA-256 hash of a payload dict (sorted keys for determinism)."""
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode()).hexdigest()

    @classmethod
    def create(
        cls,
        valid_from: date,
        payload: dict,
        *,
        valid_to: Optional[date] = None,
        observed_at: Optional[datetime] = None,
        source_snapshot_id: str = "",
    ) -> "BitemporalRecord":
        """Factory that auto-computes record_hash and sets defaults."""
        return cls(
            valid_from=valid_from,
            valid_to=valid_to,
            observed_at=observed_at or datetime.now(),
            ingested_at=datetime.now(),
            source_snapshot_id=source_snapshot_id,
            record_hash=cls.compute_hash(payload),
            payload=payload,
        )


@dataclass
class BitemporalQuery:
    """A point-in-time query against a set of BitemporalRecords.

    Filters records to those visible at the given business_time and
    as_of_system_time. Returns the most recent valid record (by valid_from).

    Example:
        records = [
            BitemporalRecord(valid_from=date(2024,1,1), observed_at=datetime(2024,1,1,8,0), payload={"benchmark": "CSI300"}),
            BitemporalRecord(valid_from=date(2024,6,1), observed_at=datetime(2024,6,3,8,0), payload={"benchmark": "CSI500"}),
        ]
        query = BitemporalQuery(business_time=date(2024,6,2), as_of=datetime(2024,6,2,18,0))
        result = query.execute(records)
        # Should return the first record (benchmark=CSI300) because the June 1 change
        # was only observed on June 3, and we're querying at June 2 system time.
    """

    business_time: date
    as_of: Optional[datetime] = None

    def execute(self, records: list[BitemporalRecord]) -> Optional[BitemporalRecord]:
        """Execute the query and return the most recent valid record."""
        candidates = [r for r in records if r.is_visible_at(self.business_time, self.as_of)]
        if not candidates:
            return None
        # Return the one with the latest valid_from (most recent version)
        return max(candidates, key=lambda r: r.valid_from)

    def execute_all(self, records: list[BitemporalRecord]) -> list[BitemporalRecord]:
        """Return all visible records at this point-in-time."""
        return [r for r in records if r.is_visible_at(self.business_time, self.as_of)]


def validate_no_future_observation(
    records: list[BitemporalRecord],
    max_observed_at: Optional[datetime] = None,
) -> list[BitemporalRecord]:
    """Reject records whose observed_at is in the future.

    This is a data-quality gate: we cannot have observed a fact before we observed it.
    If max_observed_at is None, uses datetime.now().
    """
    cutoff = max_observed_at or datetime.now()
    rejected = []
    for r in records:
        if r.observed_at > cutoff:
            rejected.append(r)

    if rejected:
        symbols = {r.payload.get("symbol", "?") for r in rejected}
        raise ValueError(
            f"Rejected {len(rejected)} record(s) with future observed_at "
            f"(symbols: {symbols}). Max allowed: {cutoff.isoformat()}"
        )

    return records
