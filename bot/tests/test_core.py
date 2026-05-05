from __future__ import annotations

import pytest
from bot.bus.state_bus import BoundingBox, SharedStateBus, TacticalIntent, StrategicGoal


def _bus() -> SharedStateBus:
    return SharedStateBus()


# ── TacticalIntent validation ─────────────────────────────────────────────────

def test_tactical_intent_defaults():
    t = TacticalIntent()
    assert t.fsm_state == "WAIT"
    assert t.movement_vector == [0.0, 0.0]


def test_tactical_intent_vector_clamped():
    t = TacticalIntent(fsm_state="FLEE", movement_vector=[5.0, -9.0])
    assert t.movement_vector == [1.0, -1.0]


def test_tactical_intent_extra_keys_ignored():
    t = TacticalIntent.model_validate({"fsm_state": "ENGAGE", "unknown_key": "garbage"})
    assert t.fsm_state == "ENGAGE"


def test_tactical_intent_list_not_tuple():
    """movement_vector must be list, not tuple, to survive JSON round-trip."""
    t = TacticalIntent.model_validate({"movement_vector": [0.5, -0.3]})
    assert isinstance(t.movement_vector, list)


# ── StrategicGoal validation ──────────────────────────────────────────────────

def test_strategic_goal_defaults():
    g = StrategicGoal()
    assert g.priority == "survival"


def test_strategic_goal_extra_keys_ignored():
    g = StrategicGoal.model_validate({"objective": "capture flag", "priority": "objective", "extra": 1})
    assert g.objective == "capture flag"


# ── SharedStateBus thread-safety helpers ──────────────────────────────────────

def test_bus_update_tactical():
    bus = _bus()
    intent = TacticalIntent(fsm_state="ENGAGE")
    bus.update_tactical(intent)
    assert bus.tactical_intent.fsm_state == "ENGAGE"


def test_bus_update_strategic():
    bus = _bus()
    goal = StrategicGoal(objective="push east", priority="objective")
    bus.update_strategic(goal)
    assert bus.strategic_goal.objective == "push east"


def test_bus_snapshot_frame_empty():
    bus = _bus()
    frame, objects, health, ammo = bus.snapshot_frame()
    assert frame is None
    assert objects == []
    assert health == 100.0
    assert ammo == 0


# ── FSM ───────────────────────────────────────────────────────────────────────

def test_fsm_state_enum():
    from bot.tier1_reactive.fsm import FSMState
    assert FSMState("ENGAGE") == FSMState.ENGAGE


def test_nearest_2d():
    """_nearest should pick the object closest to screen centre in 2D."""
    from bot.tier1_reactive.fsm import _nearest

    bus = SharedStateBus()
    # Object A: directly above centre (0 horizontal offset, large vertical)
    # Object B: to the right (moderate horizontal, 0 vertical)
    # 2D distance: A = sqrt(0² + 200²) = 200, B = sqrt(100² + 0²) = 100 → B wins
    bus.detected_objects = [
        BoundingBox("enemy", 0.9, 950, 330, 970, 350),  # A: cx=960, cy=340 → dist≈200
        BoundingBox("enemy", 0.9, 1000, 530, 1020, 550),  # B: cx=1010, cy=540 → dist≈50
    ]
    result = _nearest(bus, "enemy")
    assert result is not None
    assert result.cx == 1010  # B is closer in 2D
