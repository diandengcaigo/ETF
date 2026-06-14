"""Lineage DAG — simplified dependency tracking.

Records upstream → downstream relationships between data artifacts.
First version: tracks parent_snapshot_id → child_artifact links.
Does NOT auto-propagate invalidation (P1 — warn only).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger


@dataclass
class LineageEdge:
    """A single edge in the lineage DAG."""

    parent_snapshot_id: str
    child_artifact: str
    artifact_type: str = ""  # e.g. "normalized_bars", "bundle", "feature", "report"
    created_at: datetime = field(default_factory=datetime.now)
    is_dirty: bool = False  # Marked dirty when parent is revised


class LineageDAG:
    """Simplified lineage DAG for tracking data provenance.

    Usage:
        dag = LineageDAG(data_dir=Path("data"))
        dag.record("snap_abc", "normalized_SH.510300", "normalized_bars")
        dag.mark_dirty("snap_abc")  # Upstream revised
        dag.check_downstream("snap_abc")  # Warn on affected artifacts
    """

    def __init__(self, data_dir: Path = Path("data")) -> None:
        self._dag_path = data_dir / "metadata" / "lineage_dag.json"
        self._edges: dict[str, list[LineageEdge]] = {}  # parent → children
        self._artifacts: dict[str, LineageEdge] = {}  # child → edge
        self._dirty_parents: set[str] = set()
        self._load()

    def record(
        self,
        parent_snapshot_id: str,
        child_artifact: str,
        artifact_type: str = "",
    ) -> None:
        """Record a parent → child lineage edge."""
        edge = LineageEdge(
            parent_snapshot_id=parent_snapshot_id,
            child_artifact=child_artifact,
            artifact_type=artifact_type,
        )
        if parent_snapshot_id not in self._edges:
            self._edges[parent_snapshot_id] = []
        self._edges[parent_snapshot_id].append(edge)
        self._artifacts[child_artifact] = edge
        self._save()

    def mark_dirty(self, parent_snapshot_id: str) -> list[str]:
        """Mark a parent snapshot as dirty (data revised upstream).

        All downstream artifacts get a warning, not auto-invalidation.
        Returns list of affected artifact names.
        """
        self._dirty_parents.add(parent_snapshot_id)
        if parent_snapshot_id in self._edges:
            for edge in self._edges[parent_snapshot_id]:
                edge.is_dirty = True
        self._save()
        return self.check_downstream(parent_snapshot_id)

    def check_downstream(self, parent_snapshot_id: str) -> list[str]:
        """Check and warn about affected downstream artifacts.

        Returns list of affected artifact names.
        """
        affected = []
        if parent_snapshot_id in self._edges:
            for edge in self._edges[parent_snapshot_id]:
                affected.append(edge.child_artifact)
                logger.warning(
                    f"Lineage: {edge.child_artifact} ({edge.artifact_type}) "
                    f"may be stale — parent {parent_snapshot_id} was revised"
                )
        return affected

    def get_lineage(self, artifact: str) -> Optional[str]:
        """Get the parent snapshot for an artifact."""
        edge = self._artifacts.get(artifact)
        return edge.parent_snapshot_id if edge else None

    def to_report(self) -> dict:
        """Generate a lineage report for the Gate A/B evidence."""
        edges = []
        for parent, children in self._edges.items():
            for child in children:
                edges.append({
                    "parent": parent,
                    "child": child.child_artifact,
                    "type": child.artifact_type,
                    "dirty": child.is_dirty,
                })
        return {
            "total_edges": len(edges),
            "dirty_parents": len(self._dirty_parents),
            "edges": edges,
        }

    def _save(self) -> None:
        self._dag_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "edges": {
                parent: [
                    {
                        "parent_snapshot_id": e.parent_snapshot_id,
                        "child_artifact": e.child_artifact,
                        "artifact_type": e.artifact_type,
                        "created_at": e.created_at.isoformat(),
                        "is_dirty": e.is_dirty,
                    }
                    for e in children
                ]
                for parent, children in self._edges.items()
            },
            "dirty_parents": list(self._dirty_parents),
        }
        with open(self._dag_path, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def _load(self) -> None:
        if not self._dag_path.exists():
            return
        try:
            with open(self._dag_path) as f:
                data = json.load(f)
            for parent, children in data.get("edges", {}).items():
                self._edges[parent] = [
                    LineageEdge(
                        parent_snapshot_id=e["parent_snapshot_id"],
                        child_artifact=e["child_artifact"],
                        artifact_type=e.get("artifact_type", ""),
                        created_at=datetime.fromisoformat(e["created_at"]),
                        is_dirty=e.get("is_dirty", False),
                    )
                    for e in children
                ]
                for edge in self._edges[parent]:
                    self._artifacts[edge.child_artifact] = edge
            self._dirty_parents = set(data.get("dirty_parents", []))
        except Exception as e:
            logger.warning(f"Failed to load lineage DAG: {e}")
