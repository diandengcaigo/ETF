"""Tests for SnapshotBundle + Watermark."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from etf_quant_lab.storage.snapshot_bundle import (
    SnapshotBundle,
    ComponentName,
    ComponentVersion,
    MixedVintagePolicy,
    make_component_version,
    REQUIRED_COMPONENTS,
)


@pytest.fixture
def all_components():
    """Create one ComponentVersion for each required component."""
    now = datetime(2024, 6, 30, 18, 0)
    components = []
    for name in ComponentName:
        components.append(make_component_version(
            component=name,
            snapshot_id=f"snap_{name.value}",
            available_at=now - timedelta(hours=1),
            content_hash=f"hash_{name.value}",
            description=f"Test {name.value}",
        ))
    return components


@pytest.fixture
def watermark():
    return datetime(2024, 6, 30, 18, 0)


class TestSnapshotBundlePublish:
    """SnapshotBundle publishing and validation."""

    def test_publish_all_components(self, all_components, watermark):
        """Bundle with all 6 components should publish successfully."""
        bundle = SnapshotBundle.publish(
            watermark=watermark,
            components=all_components,
        )
        assert bundle.is_valid is True
        assert len(bundle.components) == 6
        assert len(bundle.bundle_hash) == 64  # SHA-256
        assert bundle.bundle_id is not None

    def test_missing_component_fails(self, watermark):
        """Missing any required component should raise ValueError."""
        # Only provide 5 components
        partial = [
            make_component_version(ComponentName.DAILY_BARS, available_at=watermark),
            make_component_version(ComponentName.TRADING_CALENDAR, available_at=watermark),
            make_component_version(ComponentName.INSTRUMENT_MASTER, available_at=watermark),
            make_component_version(ComponentName.CORPORATE_ACTIONS, available_at=watermark),
            make_component_version(ComponentName.UNIVERSE_SNAPSHOT, available_at=watermark),
            # Missing EFFECTIVE_CONFIG
        ]
        with pytest.raises(ValueError, match="Missing required components"):
            SnapshotBundle.publish(watermark=watermark, components=partial)

    def test_missing_single_component(self, all_components, watermark):
        """Remove just one component — should fail."""
        partial = all_components[:-1]  # Remove last
        with pytest.raises(ValueError, match="Missing required components"):
            SnapshotBundle.publish(watermark=watermark, components=partial)

    def test_mixed_vintage_fail_closed(self, all_components, watermark):
        """Component with future available_at should cause FAIL_CLOSED."""
        # Make UNIVERSE_SNAPSHOT have a future available_at
        components = list(all_components)
        for i, c in enumerate(components):
            if c.component == ComponentName.UNIVERSE_SNAPSHOT:
                components[i] = make_component_version(
                    component=ComponentName.UNIVERSE_SNAPSHOT,
                    snapshot_id="future_snap",
                    available_at=watermark + timedelta(days=1),  # Future!
                )

        with pytest.raises(ValueError, match="Mixed vintage"):
            SnapshotBundle.publish(watermark=watermark, components=components)

    def test_mixed_vintage_warn_only(self, all_components, watermark):
        """WARN_ONLY mode should allow future available_at with warning."""
        components = list(all_components)
        for i, c in enumerate(components):
            if c.component == ComponentName.CORPORATE_ACTIONS:
                components[i] = make_component_version(
                    component=ComponentName.CORPORATE_ACTIONS,
                    available_at=watermark + timedelta(days=1),
                )

        bundle = SnapshotBundle.publish(
            watermark=watermark,
            components=components,
            mixed_vintage_policy=MixedVintagePolicy.WARN_ONLY,
        )
        # Should still publish (with warning)
        assert bundle.is_valid is False  # Future component detected

    def test_bundle_hash_deterministic(self, all_components, watermark):
        """Same components in different order should produce same hash."""
        bundle1 = SnapshotBundle.publish(watermark=watermark, components=all_components)

        # Reverse order
        reversed_components = list(reversed(all_components))
        bundle2 = SnapshotBundle.publish(watermark=watermark, components=reversed_components)

        assert bundle1.bundle_hash == bundle2.bundle_hash

    def test_bundle_hash_changes_with_content(self, all_components, watermark):
        """Different component hash should produce different bundle hash."""
        bundle1 = SnapshotBundle.publish(watermark=watermark, components=all_components)

        # Change one component's hash
        components = list(all_components)
        components[0] = make_component_version(
            component=ComponentName.DAILY_BARS,
            snapshot_id="different_snap",
            content_hash="completely_different_hash",
            available_at=watermark - timedelta(hours=1),  # within watermark
        )
        bundle2 = SnapshotBundle.publish(watermark=watermark, components=components)

        assert bundle1.bundle_hash != bundle2.bundle_hash


class TestSnapshotBundleManifest:
    """Manifest serialization."""

    def test_save_and_load_manifest(self, all_components, watermark, tmp_path):
        """Save manifest to file and verify structure."""
        bundle = SnapshotBundle.publish(watermark=watermark, components=all_components)

        manifest_path = tmp_path / "bundles" / f"{bundle.bundle_id}.json"
        bundle.save_manifest(manifest_path)

        assert manifest_path.exists()

        import json
        with open(manifest_path) as f:
            data = json.load(f)

        assert data["bundle_id"] == bundle.bundle_id
        assert len(data["components"]) == 6
        assert data["is_valid"] is True


class TestComponentFactory:
    """make_component_version factory."""

    def test_auto_generates_ids(self):
        c = make_component_version(ComponentName.DAILY_BARS)
        assert len(c.snapshot_id) == 12
        assert c.available_at is not None

    def test_custom_values(self):
        now = datetime(2024, 1, 1, 8, 0)
        c = make_component_version(
            component=ComponentName.DAILY_BARS,
            snapshot_id="my_snap",
            available_at=now,
            content_hash="abc123",
        )
        assert c.snapshot_id == "my_snap"
        assert c.available_at == now
        assert c.content_hash == "abc123"

    def test_component_count(self):
        """Verify we have exactly 6 required components."""
        assert len(REQUIRED_COMPONENTS) == 6
        assert ComponentName.DAILY_BARS in REQUIRED_COMPONENTS
        assert ComponentName.EFFECTIVE_CONFIG in REQUIRED_COMPONENTS
