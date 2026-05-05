from __future__ import annotations

import cv2
import numpy as np

from bot.bus.state_bus import BoundingBox


class HUDReader:
    """Reads health bar and ammo counter from the HUD using classical CV.

    ROIs are stored as fractions of (width, height) so they work at any
    resolution. Call ``recalibrate(width, height)`` once before the first
    frame to compute pixel coordinates from the actual capture dimensions.

    Default fractional ROIs are calibrated for a typical Roblox FPS HUD —
    adjust _HEALTH_ROI_F and _AMMO_ROI_F per experience if readings are off.
    """

    # Fractional ROIs: (x1_frac, y1_frac, x2_frac, y2_frac)
    _HEALTH_ROI_F: tuple[float, float, float, float] = (0.026, 0.879, 0.156, 0.907)
    _AMMO_ROI_F: tuple[float, float, float, float] = (0.833, 0.879, 0.990, 0.907)

    # Read ammo OCR only once per N frames to stay inside the 16ms budget.
    # pytesseract adds ~20–50ms per call; sampling at 10 frames → ~6Hz at 60fps.
    AMMO_SAMPLE_EVERY: int = 10

    def __init__(self) -> None:
        self._health_roi: tuple[int, int, int, int] | None = None
        self._ammo_roi: tuple[int, int, int, int] | None = None
        self._ammo_cache: int = 0
        self._ammo_counter: int = 0
        self._calibrated: bool = False

    def recalibrate(self, width: int, height: int) -> None:
        """Compute pixel ROIs from the actual capture resolution.

        Must be called once after the first frame grab.
        """

        def _px(f: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
            x1, y1, x2, y2 = f
            return int(x1 * width), int(y1 * height), int(x2 * width), int(y2 * height)

        self._health_roi = _px(self._HEALTH_ROI_F)
        self._ammo_roi = _px(self._AMMO_ROI_F)
        self._calibrated = True

    def read_health_pct(self, frame: np.ndarray) -> float:
        """Color histogram health read. Target: ~0.5ms.

        Args:
            frame: RGB np.ndarray.

        Returns:
            Health as a percentage 0.0–100.0.
        """
        assert self._calibrated, "Call recalibrate() before reading HUD"
        assert self._health_roi is not None
        x1, y1, x2, y2 = self._health_roi
        roi = frame[y1:y2, x1:x2]
        # Green-dominant pixels indicate health (adjust thresholds per game palette)
        green_mask = cv2.inRange(roi, (0, 100, 0), (80, 255, 80))
        return float(np.clip(green_mask.sum() / max(green_mask.size * 255, 1) * 100, 0, 100))

    def read_ammo(self, frame: np.ndarray) -> int:
        """OCR ammo counter, sampled every AMMO_SAMPLE_EVERY frames.

        Returns the cached value on non-sampled frames to stay inside
        the 16ms frame budget (pytesseract = 20–50ms per call).

        Args:
            frame: RGB np.ndarray.

        Returns:
            Current ammo count (0 if unreadable).
        """
        assert self._calibrated, "Call recalibrate() before reading HUD"
        assert self._ammo_roi is not None

        self._ammo_counter += 1
        if self._ammo_counter % self.AMMO_SAMPLE_EVERY != 0:
            return self._ammo_cache

        import pytesseract  # type: ignore[import]  # lazy import — not on critical path

        x1, y1, x2, y2 = self._ammo_roi
        roi = frame[y1:y2, x1:x2]
        gray = cv2.cvtColor(roi, cv2.COLOR_RGB2GRAY)
        _, thresh = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY)
        text: str = pytesseract.image_to_string(
            thresh,
            config="--psm 8 -c tessedit_char_whitelist=0123456789/",
        )
        try:
            self._ammo_cache = int(text.split("/")[0].strip())
        except ValueError:
            pass  # retain last known value
        return self._ammo_cache
