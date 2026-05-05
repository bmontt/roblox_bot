from __future__ import annotations

import asyncio
import time
from typing import Optional

import structlog  # type: ignore[import]

from bot.bus.state_bus import SharedStateBus
from bot.config import settings
from bot.tier3_strategic.strategic_agent import StrategicAgent

log = structlog.get_logger()

STRATEGIC_TIMEOUT_S = 30.0   # Sonnet + vision can take up to ~10s; be generous
STRATEGIC_MIN_SLEEP = 1.0    # never immediately re-fire if Sonnet runs over budget


async def run(
    bus: SharedStateBus,
    agent: StrategicAgent,
    screenshotter,   # ScreenCapture instance — capture_b64() is blocking, run in executor
    aux_fetcher,     # AuxFetcher instance — async fetch()
    stop_event: asyncio.Event,
) -> None:
    """Tier 3 strategic loop — targets ~0.2fps (5s interval).

    - Screenshot capture is dispatched to a thread (mss is blocking).
    - Hard timeout prevents a stalled Sonnet call from looping indefinitely.
    - Minimum sleep floor of 1s prevents a re-fire storm on API overruns.
    - On failure, retains the last known StrategicGoal.
    """
    loop = asyncio.get_running_loop()
    log.info("tier3_started", interval_s=settings.strategic_interval_s)

    while not stop_event.is_set():
        t0 = time.perf_counter()
        try:
            # Offload blocking mss capture to default thread pool
            screenshot_b64: Optional[str] = (
                await loop.run_in_executor(None, screenshotter.capture_b64)
                if settings.vision_enabled else None
            )
            aux_state = await aux_fetcher.fetch()

            goal = await asyncio.wait_for(
                agent.decide(bus, aux_state, screenshot_b64),
                timeout=STRATEGIC_TIMEOUT_S,
            )
            bus.update_strategic(goal)

        except asyncio.TimeoutError:
            log.error("tier3_timeout", timeout_s=STRATEGIC_TIMEOUT_S)
        except Exception as exc:
            log.error("tier3_error", error=str(exc))

        elapsed = time.perf_counter() - t0
        await asyncio.sleep(max(STRATEGIC_MIN_SLEEP, settings.strategic_interval_s - elapsed))

    log.info("tier3_shutdown")
