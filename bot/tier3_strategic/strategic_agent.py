from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import structlog  # type: ignore[import]

from bot.bus.state_bus import SharedStateBus, StrategicGoal

if TYPE_CHECKING:
    from bot.llm.base import LLMProvider
    from bot.tier3_strategic.skill_library import Skill, SkillLibrary

log = structlog.get_logger()

STRATEGIC_SYSTEM = (
    "You are the strategic brain of a Roblox FPS bot. "
    "Analyse the game state and call set_strategic_goal to set the bot's next objective. "
    "The objective should be achievable within ~30 seconds."
)

STRATEGIC_TOOLS = [
    {
        "name": "set_strategic_goal",
        "description": "Set the bot's high-level objective for the next ~30 seconds.",
        "input_schema": {
            "type": "object",
            "properties": {
                "objective": {
                    "type": "string",
                    "description": "Concrete, short objective (e.g. 'Capture the flag on the east side').",
                },
                "priority": {
                    "type": "string",
                    "enum": ["survival", "objective", "explore"],
                },
                "context": {
                    "type": "string",
                    "description": "Brief tactical guidance injected into the Tier 2 system prompt.",
                },
            },
            "required": ["objective", "priority", "context"],
        },
    }
]


class StrategicStateBuilder:
    @staticmethod
    def build(
        bus: SharedStateBus,
        skills: list[Skill],
        aux_state: Optional[dict],
    ) -> str:
        lines = [
            "=== STRATEGIC STATE ===",
            f"Health: {bus.player_health_pct:.0f}%  Ammo: {bus.player_ammo}",
            f"Current sub-goal: {bus.tactical_intent.sub_goal}",
            f"Enemies in view: {sum(1 for o in bus.detected_objects if o.label == 'enemy')}",
        ]
        if aux_state:
            lines.append(f"Active objectives: {aux_state.get('objectives', 'none')}")
        if skills:
            lines.append("\n=== RELEVANT SKILLS ===")
            for s in skills:
                lines.append(f"[{s.name}] {s.description} (success rate: {s.success_rate:.0%})")
        lines.append("\nCall set_strategic_goal to set the next objective.")
        return "\n".join(lines)


class StrategicAgent:
    """Tier 3 agent — calls Claude Sonnet with tool calling and returns StrategicGoal."""

    MAX_HISTORY = 20  # keep last 10 turns (user+assistant pairs)

    def __init__(self, llm: LLMProvider, skills: SkillLibrary) -> None:
        self._llm = llm
        self._skills = skills
        self._history: list[dict] = []

    async def decide(
        self,
        bus: SharedStateBus,
        aux_state: Optional[dict],
        screenshot_b64: Optional[str],
    ) -> StrategicGoal:
        relevant = await self._skills.query(bus)
        context = StrategicStateBuilder.build(bus, relevant, aux_state)

        response = await self._llm.chat(
            system=STRATEGIC_SYSTEM,
            history=self._history,
            user_message=context,
            tools=STRATEGIC_TOOLS,
            image_b64=screenshot_b64,
        )

        # Maintain rolling conversation history for strategic continuity
        self._history.append({"role": "user", "content": context})
        self._history.append({"role": "assistant", "content": response.raw})
        if len(self._history) > self.MAX_HISTORY:
            self._history = self._history[-self.MAX_HISTORY:]

        if response.tool_input is None:
            log.warning("tier3_no_tool_call", raw=response.raw[:200])
            return bus.strategic_goal  # retain last goal

        # model_validate: ignores extra keys, validates priority enum,
        # raises ValidationError with a clear message on bad tool output.
        goal = StrategicGoal.model_validate(response.tool_input)
        log.info("tier3_goal_set", objective=goal.objective, priority=goal.priority)
        return goal
