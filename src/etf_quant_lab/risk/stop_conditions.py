"""Production Halt Conditions (STOP conditions).

System-level safety checks that stop signal generation when
data, strategy, or execution anomalies are detected.

Loads from configs/stop_conditions/*.yaml.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional

import yaml

from loguru import logger


class STOPAction(str, Enum):
    HARD_BLOCK = "hard_block"       # Stop everything
    BLOCK_SIGNALS = "block_signals"  # Stop new signals only
    WARN = "warn"                    # Alert only
    SHADOW = "shadow"               # Downgrade to shadow mode


class STOPLayer(str, Enum):
    DATA = "data"
    STRATEGY = "strategy"
    EXECUTION = "execution"


@dataclass
class STOPCondition:
    """A single halt condition."""

    id: str
    name: str
    layer: STOPLayer
    action: STOPAction
    metric: str = ""
    threshold: float = 0.0
    unit: str = ""
    check_frequency: str = "daily"
    description: str = ""
    auto_resolve: bool = False
    auto_resolve_after: str = ""

    # Runtime state
    triggered: bool = False
    triggered_at: Optional[datetime] = None
    last_checked: Optional[datetime] = None
    current_value: float = 0.0

    def check(self, value: float, now: Optional[datetime] = None) -> bool:
        """Check if this condition is triggered.

        Returns True if the condition is triggered (halt).
        """
        self.last_checked = now or datetime.now()
        self.current_value = value

        triggered = value >= self.threshold
        if triggered and not self.triggered:
            self.triggered = True
            self.triggered_at = now or datetime.now()
            logger.error(
                f"STOP [{self.id}] {self.name}: {value} >= {self.threshold} "
                f"→ {self.action.value}"
            )
        elif not triggered and self.triggered and self.auto_resolve:
            self.triggered = False
            logger.info(f"STOP [{self.id}] auto-resolved")

        return triggered


class STOPEngine:
    """STOP condition engine.

    Usage:
        engine = STOPEngine()
        engine.load_configs(Path("configs/stop_conditions"))
        engine.check("D-HALT-01", value=4)  # 4 consecutive failures
        if engine.any_hard_block():
            raise SystemExit("STOP: hard block triggered")
    """

    def __init__(self) -> None:
        self._conditions: dict[str, STOPCondition] = {}

    def load_configs(self, config_dir: Path) -> None:
        """Load all STOP condition configs from a directory."""
        for yaml_file in sorted(config_dir.glob("*.yaml")):
            with open(yaml_file) as f:
                data = yaml.safe_load(f)
            conditions = data.get("conditions", {})
            for cond_id, cfg in conditions.items():
                self._conditions[cond_id] = STOPCondition(
                    id=cond_id,
                    name=cfg.get("name", cond_id),
                    layer=STOPLayer(
                        "data" if cond_id.startswith("D-")
                        else "strategy" if cond_id.startswith("S-")
                        else "execution"
                    ),
                    action=STOPAction(
                        "hard_block" if "hard_block" in cfg.get("action", "").lower()
                        or "硬阻断" in cfg.get("action", "")
                        else "block_signals" if "阻断" in cfg.get("action", "")
                        else "shadow" if "shadow" in cfg.get("action", "").lower()
                        else "warn"
                    ),
                    metric=cfg.get("metric", ""),
                    threshold=cfg.get("threshold", 0),
                    unit=cfg.get("unit", ""),
                    check_frequency=cfg.get("check_frequency", "daily"),
                    auto_resolve=cfg.get("auto_resolve", False),
                    auto_resolve_after=cfg.get("auto_resolve_after", ""),
                )

    def register(self, condition: STOPCondition) -> None:
        """Register a STOP condition programmatically."""
        self._conditions[condition.id] = condition

    def check(self, condition_id: str, value: float) -> bool:
        """Check a specific condition. Returns True if triggered."""
        if condition_id not in self._conditions:
            logger.warning(f"Unknown STOP condition: {condition_id}")
            return False
        return self._conditions[condition_id].check(value)

    def any_hard_block(self) -> bool:
        """Check if any condition has triggered a hard block."""
        return any(
            c.triggered and c.action == STOPAction.HARD_BLOCK
            for c in self._conditions.values()
        )

    def any_block_signals(self) -> bool:
        """Check if any condition blocks signal generation."""
        return any(
            c.triggered and c.action in (STOPAction.HARD_BLOCK, STOPAction.BLOCK_SIGNALS)
            for c in self._conditions.values()
        )

    def get_triggered(self) -> list[STOPCondition]:
        """Get all currently triggered conditions."""
        return [c for c in self._conditions.values() if c.triggered]

    def get_status_report(self) -> dict:
        """Generate a status report for all STOP conditions."""
        conditions = {}
        for cid, c in self._conditions.items():
            conditions[cid] = {
                "name": c.name,
                "layer": c.layer.value,
                "triggered": c.triggered,
                "current_value": c.current_value,
                "threshold": c.threshold,
                "action": c.action.value,
            }
        return {
            "total_conditions": len(self._conditions),
            "triggered_count": len(self.get_triggered()),
            "hard_block": self.any_hard_block(),
            "signal_block": self.any_block_signals(),
            "conditions": conditions,
        }
