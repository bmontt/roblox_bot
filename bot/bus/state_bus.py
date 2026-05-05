from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from typing import Literal, Optional

import numpy as np
from pydantic import BaseModel, Field, field_validator

# ---------------------------------------------------------------------------
# Primitive types
# ---------------------------------------------------------------------------

FSMStateLiteral = Literal["ENGAGE", "FLEE", "NAVIGATE", "LOOT", "WAIT"]
PriorityLiteral = Literal["survival", "objective", "explore"]


@dataclass
class BoundingBox:
    label: str  # "enemy" | "healthpack" | "ammo_crate" | "chest" | "flag"
    confidence: float
    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def cx(self) -> int:
        return (self.x1 + self.x2) // 2

    @property
    def cy(self) -> int:
        return (self.y1 + self.y2) // 2


# ---------------------------------------------------------------------------
# LLM output models (Pydantic — validated on deserialization from JSON)
# ---------------------------------------------------------------------------


class TacticalIntent(BaseModel):
    """Output schema for Tier 2 (Claude Haiku / Ollama).

    movement_vector is list[float], NOT tuple — JSON has no tuple type.
    Values are clamped to [-1, 1] by the validator.
    """

    fsm_state: FSMStateLiteral = "WAIT"
    aim_target: Optional[str] = None
    movement_vector: list[float] = Field(default=[0.0, 0.0], min_length=2, max_length=2)
    item_to_use: Optional[str] = None
    sub_goal: str = "Initializing"

    @field_validator("movement_vector")
    @classmethod
    def clamp_vector(cls, v: list[float]) -> list[float]:
        return [max(-1.0, min(1.0, x)) for x in v]

    model_config = {"extra": "ignore"}


class StrategicGoal(BaseModel):
    """Output schema for Tier 3 (Claude Sonnet)."""

    objective: str = "Explore and survive"
    priority: PriorityLiteral = "survival"
    context: str = ""  # injected into Tier 2 system prompt

    model_config = {"extra": "ignore"}


# ---------------------------------------------------------------------------
# Shared state bus
# ---------------------------------------------------------------------------


@dataclass
class SharedStateBus:
    """Single source of truth shared across all three tiers.

    One threading.Lock per field group so Tier 1 (60fps writes) and
    Tier 2 (5fps writes) never block each other.

    Lock fields are marked repr=False / compare=False to prevent
    serialization errors (e.g. json.dumps, dataclasses.asdict).
    """

    # ── Written by Tier 1 at ~60fps ──────────────────────────────────────────
    screen_frame: Optional[np.ndarray] = None
    detected_objects: list[BoundingBox] = field(default_factory=list)
    player_health_pct: float = 100.0
    player_ammo: int = 0
    _frame_lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    # ── Written by Tier 2 at ~5fps ───────────────────────────────────────────
    tactical_intent: TacticalIntent = field(default_factory=TacticalIntent)
    _tactical_lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    # ── Written by Tier 3 at ~0.2fps ─────────────────────────────────────────
    strategic_goal: StrategicGoal = field(default_factory=StrategicGoal)
    _strategic_lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    # ── Write methods (always acquire the relevant lock) ─────────────────────

    def update_frame(
        self,
        frame: np.ndarray,
        objects: list[BoundingBox],
        health: float,
        ammo: int,
    ) -> None:
        with self._frame_lock:
            self.screen_frame = frame
            self.detected_objects = objects
            self.player_health_pct = health
            self.player_ammo = ammo

    def update_tactical(self, intent: TacticalIntent) -> None:
        with self._tactical_lock:
            self.tactical_intent = intent

    def update_strategic(self, goal: StrategicGoal) -> None:
        with self._strategic_lock:
            self.strategic_goal = goal

    # ── Thread-safe snapshot read (avoids partial reads across locks) ─────────

    def snapshot_frame(
        self,
    ) -> tuple[Optional[np.ndarray], list[BoundingBox], float, int]:
        with self._frame_lock:
            return (
                self.screen_frame,
                list(self.detected_objects),
                self.player_health_pct,
                self.player_ammo,
            )
