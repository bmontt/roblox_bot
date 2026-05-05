from __future__ import annotations

import math
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bot.bus.state_bus import BoundingBox, SharedStateBus, TacticalIntent
    from bot.tier1_reactive.input_executor import InputExecutor


class FSMState(str, Enum):
    ENGAGE = "ENGAGE"      # attack nearest visible enemy
    FLEE = "FLEE"          # retreat when health is critical
    NAVIGATE = "NAVIGATE"  # move toward sub_goal
    LOOT = "LOOT"          # collect nearest pickup
    WAIT = "WAIT"          # hold position


def _nearest(bus: SharedStateBus, label: str) -> BoundingBox | None:
    """Return the detected object closest to the screen centre in 2D.

    Uses Euclidean distance from both axes (not horizontal-only) so an enemy
    directly above the crosshair isn't deprioritised over one to the side.
    SCR_CX/SCR_CY default to 1080p centre — pass from ScreenCapture.resolution
    for other resolutions.
    """
    SCR_CX, SCR_CY = 960, 540  # TODO: derive from ScreenCapture.resolution
    candidates = [o for o in bus.detected_objects if o.label == label]
    return min(
        candidates,
        key=lambda b: math.dist((b.cx, b.cy), (SCR_CX, SCR_CY)),
        default=None,
    )


def execute_fsm(
    state: FSMState,
    intent: TacticalIntent,
    executor: InputExecutor,
    bus: SharedStateBus,
) -> None:
    """Dispatch FSM state to the correct InputExecutor action.

    CRITICAL: every branch that does NOT call executor.move() must call
    executor.release_movement() instead — otherwise WASD keys remain held
    from a previous NAVIGATE/FLEE state after a state transition.
    """
    if state == FSMState.ENGAGE:
        executor.release_movement()
        executor.aim_and_shoot(_nearest(bus, "enemy"))

    elif state == FSMState.FLEE:
        executor.move(intent.movement_vector)

    elif state == FSMState.NAVIGATE:
        executor.move(intent.movement_vector)

    elif state == FSMState.LOOT:
        executor.release_movement()
        executor.interact_nearest()

    elif state == FSMState.WAIT:
        executor.release_movement()
