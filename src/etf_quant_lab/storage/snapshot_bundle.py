"""SnapshotBundle — atomic, time-consistent data bundle.

A SnapshotBundle is a point-in-time collection of all data components needed
for reproducible research. It enforces that all components are from the same
or earlier watermark (no mixed vintage) and that all required components
are present.

Six required components:
  DAILY_BARS, TRADING_CALENDAR, INSTRUMENT_MASTER,
  CORPORATE_ACTIONS, UNIVERSE_SNAPSHOT, EFFECTIVE_CONFIG
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional

from loguru import logger


class ComponentName(str, Enum):
    """Required SnapshotBundle components."""
    DAILY_BARS = "DAILY_BARS"
    TRADING_CALENDAR = "TRADING_CALENDAR"
    INSTRUMENT_MASTER = "INSTRUMENT_MASTER"
    CORPORATE_ACTIONS = "CORPORATE_ACTIONS"
    UNIVERSE_SNAPSHOT = "UNIVERSE_SNAPSHOT"
    EFFECTIVE_CONFIG = "EFFECTIVE_CONFIG"


REQUIRED_COMPONENTS: frozenset[ComponentName] = frozenset(ComponentName)


class MixedVintagePolicy(str, Enum):
    """Policy for when components have different data vintages."""
    FAIL_CLOSED = "FAIL_CLOSED"  # Hard block — refuse to publish
    WARN_ONLY = "WARN_ONLY"      # Publish with warning (test only)


@dataclass
class ComponentVersion:
    """A single component's version within a bundle."""

    component: ComponentName
    snapshot_id: str
    available_at: datetime
    content_hash: str = ""
    description: str = ""

    def to_dict(self) -> dict:
        return {
            "component": self.component.value,
            "snapshot_id": self.snapshot_id,
            "available_at": self.available_at.isoformat(),
            "content_hash": self.content_hash,
            "description": self.description,
        }


@dataclass
class SnapshotBundle:
    """A time-consistent collection of all required data components.

    Usage:
        bundle = SnapshotBundle.publish(
            watermark=datetime(2024, 6, 30, 18, 0),
            components=[daily_bars_v1, calendar_v1, ...],
        )
    """

    bundle_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    watermark: datetime = field(default_factory=datetime.now)
    components: list[ComponentVersion] = field(default_factory=list)
    bundle_hash: str = ""
    published_at: datetime = field(default_factory=datetime.now)
    mixed_vintage_policy: MixedVintagePolicy = MixedVintagePolicy.FAIL_CLOSED
    is_valid: bool = False

    @classmethod
    def publish(
        cls,
        watermark: datetime,
        components: list[ComponentVersion],
        mixed_vintage_policy: MixedVintagePolicy = MixedVintagePolicy.FAIL_CLOSED,
    ) -> "SnapshotBundle":
        """Validate and publish a SnapshotBundle.

        Steps:
          1. Check all 6 required components are present
          2. Verify all components' available_at ≤ watermark
          3. Check mixed vintage (all components must be at or before watermark)
          4. Compute bundle_hash
          5. Return validated bundle (or raise on FAIL_CLOSED)

        Raises:
            ValueError: if required components are missing (FAIL_CLOSED)
            ValueError: if components have mixed vintage beyond watermark (FAIL_CLOSED)
        """
        bundle = cls(
            watermark=watermark,
            mixed_vintage_policy=mixed_vintage_policy,
            published_at=datetime.now(),
        )

        # 1. Check required components
        present = {c.component for c in components}
        missing = REQUIRED_COMPONENTS - present
        if missing:
            msg = f"Missing required components: {[m.value for m in missing]}"
            if mixed_vintage_policy == MixedVintagePolicy.FAIL_CLOSED:
                raise ValueError(msg)
            logger.warning(msg)
            bundle.is_valid = False
        else:
            bundle.is_valid = True

        # 2. Check watermark
        future_components = [c for c in components if c.available_at > watermark]
        if future_components:
            names = [f"{c.component.value}({c.available_at.isoformat()})" for c in future_components]
            msg = (
                f"Components have available_at beyond watermark {watermark.isoformat()}: {names}"
            )
            if mixed_vintage_policy == MixedVintagePolicy.FAIL_CLOSED:
                raise ValueError(f"Mixed vintage detected (FAIL_CLOSED): {msg}")
            logger.warning(f"Mixed vintage (WARN_ONLY): {msg}")
            bundle.is_valid = False

        # 3. Bundle is ready
        bundle.components = components

        # 4. Compute bundle hash
        bundle.bundle_hash = cls._compute_bundle_hash(components)

        logger.info(
            f"Published SnapshotBundle {bundle.bundle_id}: "
            f"watermark={watermark.isoformat()}, "
            f"hash={bundle.bundle_hash[:12]}, "
            f"components={len(components)}"
        )
        return bundle

    def to_dict(self) -> dict:
        return {
            "bundle_id": self.bundle_id,
            "watermark": self.watermark.isoformat(),
            "published_at": self.published_at.isoformat(),
            "bundle_hash": self.bundle_hash,
            "mixed_vintage_policy": self.mixed_vintage_policy.value,
            "is_valid": self.is_valid,
            "components": [c.to_dict() for c in self.components],
        }

    def save_manifest(self, path: Path) -> Path:
        """Save bundle manifest to a JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        manifest = self.to_dict()
        with open(path, "w") as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)
        return path

    @staticmethod
    def _compute_bundle_hash(components: list[ComponentVersion]) -> str:
        """Compute sha256 of all component hashes combined."""
        combined = "|".join(
            f"{c.component.value}:{c.snapshot_id}:{c.content_hash}"
            for c in sorted(components, key=lambda x: x.component.value)
        )
        return hashlib.sha256(combined.encode()).hexdigest()


def make_component_version(
    component: ComponentName,
    snapshot_id: str = "",
    available_at: Optional[datetime] = None,
    content_hash: str = "",
    description: str = "",
) -> ComponentVersion:
    """Factory for creating ComponentVersion objects."""
    if not snapshot_id:
        snapshot_id = uuid.uuid4().hex[:12]
    if available_at is None:
        available_at = datetime.now()
    return ComponentVersion(
        component=component,
        snapshot_id=snapshot_id,
        available_at=available_at,
        content_hash=content_hash,
        description=description,
    )
