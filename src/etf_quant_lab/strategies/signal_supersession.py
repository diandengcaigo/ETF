"""Signal Supersession — old signals must not overwrite new ones.

SignalContract v3:
  - contract_id: unique identifier
  - sequence_no: monotonically increasing
  - generated_at: when signal was computed
  - valid_until: signal expiry
  - supersedes_contract_id: which previous signal this replaces
  - bundle_id: SnapshotBundle this signal was derived from

Consumer rules:
  - Reject sequence_no ≤ last accepted
  - Reject expired signals (valid_until < now)
  - Reject signals from unverified bundles
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass(frozen=True)
class SignalContract:
    """A versioned, immutable trading signal.

    Each signal supersedes a previous signal (or is the first in a chain).
    The consumer must verify sequence ordering, expiry, and bundle integrity
    before acting on the signal.
    """

    contract_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    sequence_no: int = 1
    generated_at: datetime = field(default_factory=datetime.now)
    valid_until: Optional[datetime] = None  # None = no expiry
    supersedes_contract_id: Optional[str] = None
    bundle_id: Optional[str] = None
    symbol: str = ""
    target_weight: float = 0.0  # 0.0 = exit position
    reason: str = ""

    def is_expired(self, at: Optional[datetime] = None) -> bool:
        """Check if this signal has expired."""
        if self.valid_until is None:
            return False
        check_at = at or datetime.now()
        return check_at > self.valid_until


class SignalValidator:
    """Validates incoming signals against ordering and expiry rules."""

    def __init__(self, verified_bundles: Optional[set[str]] = None) -> None:
        self._last_sequence: dict[str, int] = {}  # symbol → last sequence_no
        self._verified_bundles = verified_bundles or set()

    def accept(self, signal: SignalContract, now: Optional[datetime] = None) -> tuple[bool, str]:
        """Validate and accept (or reject) a signal.

        Returns (accepted, reason).
        """
        check_at = now or datetime.now()

        # Rule 1: Check expiry
        if signal.is_expired(check_at):
            return False, f"Signal {signal.contract_id} expired at {signal.valid_until}"

        # Rule 2: Check sequence ordering
        symbol = signal.symbol
        last_seq = self._last_sequence.get(symbol, 0)
        if signal.sequence_no <= last_seq:
            return False, (
                f"Signal {signal.contract_id} sequence_no={signal.sequence_no} "
                f"≤ last accepted={last_seq} for {symbol}"
            )

        # Rule 3: Check bundle verification
        if signal.bundle_id and signal.bundle_id not in self._verified_bundles:
            return False, (
                f"Signal {signal.contract_id} bundle {signal.bundle_id} not verified"
            )

        # Accept
        self._last_sequence[symbol] = signal.sequence_no
        return True, f"Accepted {signal.contract_id} (seq={signal.sequence_no})"

    def verify_bundle(self, bundle_id: str) -> None:
        """Mark a bundle as verified."""
        self._verified_bundles.add(bundle_id)

    def get_last_sequence(self, symbol: str) -> int:
        """Get the last accepted sequence number for a symbol."""
        return self._last_sequence.get(symbol, 0)
