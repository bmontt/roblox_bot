from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from bot.bus.state_bus import BoundingBox


class ObjectDetector:
    """YOLOv8n wrapper for enemy/item detection.

    Uses a stub (returns empty list) when the model file does not exist —
    this lets the rest of the pipeline run during Phase 1 before training.
    Swap in the real weights after Phase 2 by setting YOLO_MODEL_PATH.
    """

    LABELS = {"enemy", "healthpack", "ammo_crate", "chest", "flag"}

    def __init__(self, model_path: str, confidence: float = 0.5) -> None:
        self._confidence = confidence
        self._stub = not Path(model_path).exists()

        if self._stub:
            import structlog
            structlog.get_logger().warning(
                "yolo_model_not_found",
                path=model_path,
                note="Running stub detector — returns empty detections",
            )
            self._model = None
        else:
            from ultralytics import YOLO  # type: ignore[import]
            self._model = YOLO(model_path)

    def detect(self, frame: np.ndarray) -> list[BoundingBox]:
        """Run inference on an RGB frame.

        Returns:
            List of BoundingBox for detected objects whose label is in LABELS.
            Returns empty list when running in stub mode.
        """
        if self._stub or self._model is None:
            return []

        results = self._model(frame, verbose=False, conf=self._confidence)[0]
        boxes: list[BoundingBox] = []
        for b in results.boxes:
            label = results.names[int(b.cls)]
            if label in self.LABELS:
                x1, y1, x2, y2 = map(int, b.xyxy[0])
                boxes.append(
                    BoundingBox(
                        label=label,
                        confidence=float(b.conf),
                        x1=x1,
                        y1=y1,
                        x2=x2,
                        y2=y2,
                    )
                )
        return boxes
