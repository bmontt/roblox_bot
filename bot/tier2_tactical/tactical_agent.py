from __future__ import annotations

import json
from typing import TYPE_CHECKING

import structlog  # type: ignore[import]

from bot.bus.state_bus import SharedStateBus, StrategicGoal, TacticalIntent

if TYPE_CHECKING:
    from bot.llm.base import LLMProvider

log = structlog.get_logger()

TACTICAL_SYSTEM = """
You control a Roblox FPS character. Output ONLY valid JSON matching the TacticalIntent schema.
Apply these rules in priority order:
1. health < 30% AND enemies visible → FLEE, set movement_vector away from enemies (e.g. [-1,0])
2. enemies visible AND health >= 30% → ENGAGE, aim_target = "enemy"
3. healthpack nearby AND health < 60% → LOOT
4. otherwise → NAVIGATE toward the strategic goal, set movement_vector toward objective

Schema:
{
  "fsm_state": "ENGAGE"|"FLEE"|"NAVIGATE"|"LOOT"|"WAIT",
  "aim_target": string|null,
  "movement_vector": [dx, dy],  // each in range -1.0 to 1.0
  "item_to_use": string|null,
  "sub_goal": string
}
Output nothing except the JSON object.
""".strip()


class StateCompressor:
    """Converts SharedStateBus state into a <200-token text snapshot for Tier 2."""

    @staticmethod
    def compress(bus: SharedStateBus) -> str:
        enemies = [o for o in bus.detected_objects if o.label == "enemy"]
        items = [o for o in bus.detected_objects if o.label in ("healthpack", "ammo_crate")]
        g = bus.strategic_goal
        return "\n".join([
            f"Health: {bus.player_health_pct:.0f}%  Ammo: {bus.player_ammo}",
            f"Enemies visible: {len(enemies)}",
            f"Items nearby: {', '.join(o.label for o in items) or 'none'}",
            f"Strategic goal: {g.objective} (priority: {g.priority})",
            f"Context: {g.context}" if g.context else "",
            "Output TacticalIntent JSON.",
        ]).strip()


class TacticalAgent:
    """Tier 2 agent — calls a fast LLM and returns a validated TacticalIntent."""

    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    async def decide(self, compressed: str) -> TacticalIntent:
        resp = await self._llm.chat(
            system=TACTICAL_SYSTEM,
            history=[],
            user_message=compressed,
            tools=[],
            response_format={"type": "json_object"},
        )
        # model_validate: ignores extra keys, coerces types, raises ValidationError
        # with a clear message on bad LLM output (not a cryptic TypeError).
        intent = TacticalIntent.model_validate(json.loads(resp.raw))
        log.debug("tier2_decision", fsm=intent.fsm_state, sub_goal=intent.sub_goal)
        return intent
