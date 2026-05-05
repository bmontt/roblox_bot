from __future__ import annotations

import numpy as np
import cv2
import mss


class ScreenCapture:
    """Fast screen capture using mss.

    Returns RGB np.ndarray (H, W, 3). mss natively produces BGRA —
    ``[:, :, 2::-1]`` reverses channel order to RGB with zero copy.
    YOLO and OpenCV functions in this project all expect RGB.

    Linux/Wine note:
        mss monitors[0] is the virtual "all screens" monitor.
        monitors[1] is typically the primary display.
        On a Wine virtual desktop the Roblox window may be a sub-region —
        find the correct index with:
            python -c "import mss; [print(i,m) for i,m in enumerate(mss.mss().monitors)]"
    """

    def __init__(self, monitor_idx: int = 1) -> None:
        self._sct = mss.mss()
        self._monitor = self._sct.monitors[monitor_idx]
        self._w: int = self._monitor["width"]
        self._h: int = self._monitor["height"]

    @property
    def resolution(self) -> tuple[int, int]:
        """(width, height) of the capture region."""
        return self._w, self._h

    def grab(self) -> np.ndarray:
        """Capture one frame. Target: < 5ms on a typical system.

        Returns:
            RGB np.ndarray of shape (H, W, 3), dtype uint8.
        """
        raw = self._sct.grab(self._monitor)
        # BGRA → RGB: reverse the first 3 channels, drop alpha
        return np.array(raw)[:, :, 2::-1]

    def capture_b64(self) -> str:
        """Capture and return a base64-encoded JPEG for the vision LLM.

        Encodes at 85% quality — sufficient for Claude/GPT-4o vision while
        keeping payload size small. Called from Tier 3 (blocking, run in
        executor).
        """
        import base64
        frame_rgb = self.grab()
        frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
        ok, buf = cv2.imencode(".jpg", frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            raise RuntimeError("Failed to JPEG-encode screenshot")
        return base64.b64encode(buf.tobytes()).decode()
