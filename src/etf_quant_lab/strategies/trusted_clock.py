"""Trusted Clock — monotonic, drift-monitored time source.

In single-machine mode, uses system clock with basic drift detection.
Records the clock source for every signal generation for audit trail.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime


MAX_CLOCK_DRIFT_SECONDS: float = 5.0  # Max allowed drift before warning


@dataclass
class ClockReading:
    """A single trusted clock reading."""

    timestamp: datetime = field(default_factory=datetime.now)
    monotonic_seconds: float = field(default_factory=time.monotonic)
    source: str = "system"
    drift_seconds: float = 0.0
    is_trusted: bool = True

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "monotonic_seconds": self.monotonic_seconds,
            "source": self.source,
            "drift_seconds": self.drift_seconds,
            "is_trusted": self.is_trusted,
        }


class TrustedClock:
    """Monotonic clock with drift detection for audit trails.

    Usage:
        clock = TrustedClock()
        reading = clock.now()
        if not reading.is_trusted:
            logger.error("Clock drift detected — STOP")
    """

    def __init__(self, max_drift: float = MAX_CLOCK_DRIFT_SECONDS) -> None:
        self._max_drift = max_drift
        self._last_monotonic: float = 0.0
        self._last_wall: datetime = datetime.min
        self._initialized = False

    def now(self) -> ClockReading:
        """Get the current trusted time.

        On first call, initializes baseline.
        On subsequent calls, checks that monotonic and wall clock agree
        within max_drift tolerance.
        """
        mono = time.monotonic()
        wall = datetime.now()
        drift = 0.0
        trusted = True

        if not self._initialized:
            self._initialized = True
        else:
            # Check: monotonic difference should roughly equal wall clock difference
            mono_diff = mono - self._last_monotonic
            wall_diff = (wall - self._last_wall).total_seconds()

            drift = abs(mono_diff - wall_diff)

            if drift > self._max_drift:
                trusted = False

        self._last_monotonic = mono
        self._last_wall = wall

        return ClockReading(
            timestamp=wall,
            monotonic_seconds=mono,
            drift_seconds=drift,
            is_trusted=trusted,
        )

    @property
    def max_drift(self) -> float:
        return self._max_drift
