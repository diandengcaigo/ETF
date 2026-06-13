"""Raw snapshot store — immutable, append-only data persistence.

Each fetch operation produces a SnapshotBundle identified by a unique
snapshot_id. Data is written to:

    data/raw/{provider}/{snapshot_id}/{entity}/{symbol}.parquet

Raw snapshots are NEVER modified after writing. This is the foundation
of reproducible research — every downstream artifact can be traced to
an immutable raw snapshot.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from loguru import logger


@dataclass
class RawSnapshot:
    """Metadata for a single raw data snapshot."""

    snapshot_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    provider: str = ""
    entity: str = ""  # e.g. "daily_bars", "instruments"
    symbol: str = ""
    fetched_at: datetime = field(default_factory=datetime.now)
    source_url: str = ""
    response_hash: str = ""
    row_count: int = 0
    file_path: str = ""

    def to_dict(self) -> dict:
        return {
            "snapshot_id": self.snapshot_id,
            "provider": self.provider,
            "entity": self.entity,
            "symbol": self.symbol,
            "fetched_at": self.fetched_at.isoformat(),
            "source_url": self.source_url,
            "response_hash": self.response_hash,
            "row_count": self.row_count,
            "file_path": self.file_path,
        }


class RawSnapshotStore:
    """Immutable raw data store.

    Usage:
        store = RawSnapshotStore(data_dir=Path("data"))
        snapshot = store.save(
            provider="akshare",
            entity="daily_bars",
            symbol="SH.510300",
            df=some_dataframe,
            source_url="https://...",
        )
    """

    def __init__(self, data_dir: Path = Path("data")) -> None:
        self._data_dir = data_dir
        self._raw_dir = data_dir / "raw"
        self._manifest_dir = data_dir / "metadata" / "snapshots"

    def save(
        self,
        provider: str,
        entity: str,
        symbol: str,
        df: pd.DataFrame,
        source_url: str = "",
    ) -> RawSnapshot:
        """Save a DataFrame as an immutable raw snapshot.

        Returns a RawSnapshot with metadata for lineage tracking.
        """
        snapshot_id = uuid.uuid4().hex[:12]
        fetched_at = datetime.now()

        # Compute response hash (deterministic content fingerprint)
        response_hash = self._compute_hash(df)

        # Write Parquet file
        file_dir = self._raw_dir / provider / snapshot_id / entity
        file_dir.mkdir(parents=True, exist_ok=True)
        file_path = file_dir / f"{symbol}.parquet"
        df.to_parquet(file_path, index=False)

        snapshot = RawSnapshot(
            snapshot_id=snapshot_id,
            provider=provider,
            entity=entity,
            symbol=symbol,
            fetched_at=fetched_at,
            source_url=source_url,
            response_hash=response_hash,
            row_count=len(df),
            file_path=str(file_path),
        )

        # Write manifest
        self._write_manifest(snapshot)

        logger.info(
            f"Saved raw snapshot {snapshot_id}: {provider}/{entity}/{symbol} "
            f"({snapshot.row_count} rows)"
        )
        return snapshot

    def load(self, snapshot_id: str, provider: str, entity: str, symbol: str) -> pd.DataFrame:
        """Load a raw snapshot by its identifiers."""
        file_path = (
            self._raw_dir / provider / snapshot_id / entity / f"{symbol}.parquet"
        )
        if not file_path.exists():
            raise FileNotFoundError(f"Snapshot not found: {file_path}")
        return pd.read_parquet(file_path)

    def list_snapshots(
        self, provider: Optional[str] = None, symbol: Optional[str] = None
    ) -> list[RawSnapshot]:
        """List snapshots, optionally filtered by provider/symbol."""
        results = []
        manifest_dir = self._manifest_dir
        if not manifest_dir.exists():
            return results

        for manifest_file in sorted(manifest_dir.glob("*.json")):
            snap = self._read_manifest(manifest_file)
            if snap is None:
                continue
            if provider and snap.provider != provider:
                continue
            if symbol and snap.symbol != symbol:
                continue
            results.append(snap)
        return results

    @staticmethod
    def _compute_hash(df: pd.DataFrame) -> str:
        """Compute a deterministic hash of DataFrame content."""
        import hashlib
        # Use CSV representation for hash (stable across Parquet versions)
        csv_bytes = df.to_csv(index=False).encode("utf-8")
        return hashlib.sha256(csv_bytes).hexdigest()[:16]

    def _write_manifest(self, snapshot: RawSnapshot) -> None:
        self._manifest_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = self._manifest_dir / f"{snapshot.snapshot_id}.json"
        with open(manifest_path, "w") as f:
            json.dump(snapshot.to_dict(), f, indent=2, ensure_ascii=False)

    @staticmethod
    def _read_manifest(path: Path) -> Optional[RawSnapshot]:
        try:
            with open(path) as f:
                data = json.load(f)
            return RawSnapshot(
                snapshot_id=data["snapshot_id"],
                provider=data["provider"],
                entity=data["entity"],
                symbol=data["symbol"],
                fetched_at=datetime.fromisoformat(data["fetched_at"]),
                source_url=data.get("source_url", ""),
                response_hash=data.get("response_hash", ""),
                row_count=data.get("row_count", 0),
                file_path=data.get("file_path", ""),
            )
        except Exception:
            return None
