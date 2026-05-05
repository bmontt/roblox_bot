from __future__ import annotations

import asyncio
import signal

import structlog  # type: ignore[import]

from bot.aux.open_cloud import AuxFetcher
from bot.bus.state_bus import SharedStateBus
from bot.config import settings
from bot.llm.anthropic_provider import AnthropicProvider
from bot.tier1_reactive.capture import ScreenCapture
from bot.tier1_reactive.loop import run as tier1_run
from bot.tier2_tactical.loop import run as tier2_run
from bot.tier2_tactical.tactical_agent import TacticalAgent
from bot.tier3_strategic.loop import run as tier3_run
from bot.tier3_strategic.skill_library import SkillLibrary
from bot.tier3_strategic.strategic_agent import StrategicAgent

log = structlog.get_logger()


async def main() -> None:
    bus = SharedStateBus()
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    # Graceful shutdown on SIGINT (Ctrl+C) or SIGTERM — sets stop_event,
    # which causes all tier loops to exit cleanly and release held keys.
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    # Shared infrastructure
    skills = SkillLibrary(persist_dir=settings.chromadb_dir)
    screenshotter = ScreenCapture(monitor_idx=settings.monitor_index)
    aux_fetcher = AuxFetcher(
        api_key=settings.roblox_api_key,
        universe_id=settings.roblox_universe_id,
    )

    # Tier 2 — tactical (fast LLM)
    tactical_llm = AnthropicProvider(model=settings.tactical_model)
    tactical = TacticalAgent(llm=tactical_llm)

    # Tier 3 — strategic (full LLM)
    strategic_llm = AnthropicProvider(model=settings.strategic_model)
    strategic = StrategicAgent(llm=strategic_llm, skills=skills)

    log.info(
        "bot_starting",
        tactical_model=settings.tactical_model,
        strategic_model=settings.strategic_model,
        vision=settings.vision_enabled,
        monitor=settings.monitor_index,
    )

    results = await asyncio.gather(
        tier1_run(bus, stop_event),
        tier2_run(bus, tactical, stop_event),
        tier3_run(bus, strategic, screenshotter, aux_fetcher, stop_event),
        return_exceptions=True,  # one tier crash won't silently kill the others
    )

    # Log any unexpected exceptions from tiers
    tier_names = ["tier1", "tier2", "tier3"]
    for name, result in zip(tier_names, results):
        if isinstance(result, Exception):
            log.error("tier_crashed", tier=name, error=str(result))

    log.info("bot_stopped")


def cli() -> None:
    """Entry point for the ``roblox-bot`` console script."""
    asyncio.run(main())


if __name__ == "__main__":
    cli()
