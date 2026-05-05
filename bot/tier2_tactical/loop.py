from __future__ import annotations

import asyncio
import time

import structlog  # type: ignore[import]

from bot.bus.state_bus import SharedStateBus
from bot.config import settings
from bot.tier2_tactical.tactical_agent import TacticalAgent

log = structlog.get_logger()

TACTICAL_TIMEOUT_S = settings.tactical_interval_s * 3  # 600ms — fail fast
TACTICAL_MIN_SLEEP = 0.05  # never spin faster than 20Hz

_BACKOFF_SCHEDULE = [1.0, 2.0, 4.0, 8.0]  # exponential backoff on repeated errors


async def run(
    bus: SharedStateBus,
    agent: TacticalAgent,
    stop_event: asyncio.Event,
) -> None:
    """Tier 2 tactical loop — targets ~5fps (200ms interval).

    - Wraps every LLM call in asyncio.wait_for to prevent a hung API call
      from stalling this loop indefinitely.
    - Exponential backoff on repeated errors (e.g. rate-limit 429).
    - On failure, retains the last known TacticalIntent (Tier 1 keeps running).
    """
    from bot.tier2_tactical.tactical_agent import StateCompressor

    compressor = StateCompressor()
    consecutive_errors = 0

    log.info("tier2_started", interval_s=settings.tactical_interval_s)

    while not stop_event.is_set():
        t0 = time.perf_counter()
        try:
            intent = await asyncio.wait_for(
                agent.decide(compressor.compress(bus)),
                timeout=TACTICAL_TIMEOUT_S,
            )
            bus.update_tactical(intent)
            consecutive_errors = 0

        except asyncio.TimeoutError:
            consecutive_errors += 1
            log.warning("tier2_timeout", timeout_s=TACTICAL_TIMEOUT_S, consecutive=consecutive_errors)

        except Exception as exc:
            consecutive_errors += 1
            backoff = _BACKOFF_SCHEDULE[min(consecutive_errors - 1, len(_BACKOFF_SCHEDULE) - 1)]
            log.warning("tier2_error", error=str(exc), backoff_s=backoff)
            await asyncio.sleep(backoff)
            continue  # skip the normal sleep below; backoff IS the sleep

        elapsed = time.perf_counter() - t0
        await asyncio.sleep(max(TACTICAL_MIN_SLEEP, settings.tactical_interval_s - elapsed))

    log.info("tier2_shutdown")
