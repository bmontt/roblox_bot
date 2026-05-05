from __future__ import annotations

import asyncio
import signal
import time
from concurrent.futures import ThreadPoolExecutor

import structlog  # type: ignore[import]

from bot.bus.state_bus import BoundingBox, SharedStateBus
from bot.config import settings
from bot.tier1_reactive.capture import ScreenCapture
from bot.tier1_reactive.cv_readers import HUDReader
from bot.tier1_reactive.detector import ObjectDetector
from bot.tier1_reactive.fsm import FSMState, execute_fsm
from bot.tier1_reactive.input_executor import InputExecutor

log = structlog.get_logger()

FRAME_BUDGET = 1.0 / settings.target_fps  # 16.67ms at 60fps

# One dedicated thread for all blocking CV work (YOLO + OCR).
# Offloading to a ThreadPoolExecutor yields the asyncio event loop during
# inference so Tier 2 and Tier 3 can run concurrently without starvation.
_CV_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tier1-cv")


def _cv_pipeline(
    capture: ScreenCapture,
    detector: ObjectDetector,
    hud: HUDReader,
) -> tuple[object, list[BoundingBox], float, int]:
    """Runs entirely in the CV thread — no event loop interaction allowed."""
    frame = capture.grab()              # ~5ms
    objects = detector.detect(frame)    # ~8–12ms GPU, 0ms in stub mode
    health = hud.read_health_pct(frame)  # ~0.5ms
    ammo = hud.read_ammo(frame)         # ~0.5ms (cached most frames)
    return frame, objects, health, ammo


async def run(bus: SharedStateBus, stop_event: asyncio.Event) -> None:
    """Tier 1 reactive loop — targets TARGET_FPS.

    Dispatches all blocking CV/GPU work to a ThreadPoolExecutor so the
    asyncio event loop is free for Tier 2 and Tier 3 between frames.

    On stop_event, exits cleanly and releases all held keys.
    """
    loop = asyncio.get_running_loop()
    capture = ScreenCapture(monitor_idx=settings.monitor_index)
    detector = ObjectDetector(
        model_path=settings.yolo_model_path,
        confidence=settings.yolo_confidence,
    )
    hud = HUDReader()
    executor = InputExecutor()

    # Compute pixel ROIs from actual capture resolution
    hud.recalibrate(*capture.resolution)
    log.info("tier1_started", resolution=capture.resolution, fps=settings.target_fps)

    frame_count = 0
    try:
        while not stop_event.is_set():
            t0 = time.perf_counter()

            frame, objects, health, ammo = await loop.run_in_executor(
                _CV_EXECUTOR, _cv_pipeline, capture, detector, hud
            )
            bus.update_frame(frame, objects, health, ammo)

            intent = bus.tactical_intent
            execute_fsm(FSMState(intent.fsm_state), intent, executor, bus)

            frame_count += 1
            elapsed = time.perf_counter() - t0
            if elapsed > FRAME_BUDGET:
                log.debug("tier1_over_budget", frame=frame_count, elapsed_ms=round(elapsed * 1000, 1))

            await asyncio.sleep(max(0.0, FRAME_BUDGET - elapsed))

    finally:
        # Guarantee no keys are left held regardless of how the loop exits
        executor.release_movement()
        log.info("tier1_shutdown", frames=frame_count)
