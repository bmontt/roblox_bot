# LLD-001: Roblox LLM Bot — Low-Level Design

**Status:** Revised  
**Date:** 2026-05-05  
**References:** [ADR-001](./ADR-001-roblox-llm-bot-architecture.md)

---

## 1. System Overview

The bot is a **3-tier hierarchical async agent**. Three independent loops run concurrently and communicate via a shared in-memory state bus. No tier ever blocks another.

```
Tier 3 (Strategic, ~0.2fps) ──writes──▶ SharedStateBus.strategic_goal
Tier 2 (Tactical,  ~5fps  ) ──writes──▶ SharedStateBus.tactical_intent
Tier 1 (Reactive,  ~60fps ) ──reads ──▶ SharedStateBus.tactical_intent
                             ──writes──▶ SharedStateBus.{frame, enemies, health}
```

---

## 2. Why Three Tiers?

| Requirement | Cadence Needed | Achievable With |
|---|---|---|
| Enemy aim, obstacle avoidance | < 16ms | Computer Vision (YOLO + OpenCV) |
| FSM state transitions (engage/flee) | ~200ms | Fast LLM (Haiku / Ollama) |
| Objective planning, skill recall | ~5s | Full LLM (Sonnet + ChromaDB) |

Putting the LLM in the per-frame loop would require < 16ms inference — impossible even with local models. The 3-tier separation keeps each concern at the right speed.

---

## 3. Former Layer Structure (Superseded)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  Layer 1 — Roblox Experience (Lua)                                          │
│  LuaAgentScript: state serializer + action receiver                         │
└───────────────────────────────┬─────────────────────────────────────────────┘
                                │ HTTP POST /state
                                ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  Layer 2 — State Ingestion (Python / FastAPI)                               │
│  StateReceiver: validates, normalizes, and stores incoming game state        │
└───────────────────────────────┬─────────────────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  Layer 3 — Agent Core (Python)                                              │
│  StateBuilder → LLM Agent (ReAct loop) → ActionDispatcher                  │
│  Skill Library (ChromaDB) ↔ LLM Agent                                      │
└───────────────────────────────┬─────────────────────────────────────────────┘
                                │ Open Cloud Messaging API
                                ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  Layer 4 — Roblox Open Cloud API                                           │
│  Messaging Service: delivers action commands to live game server            │
└─────────────────────────────────────────────────────────────────────────────┘
                                │ MessagingService:Subscribe
                                ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  Layer 5 — Action Execution (Lua)                                           │
│  ActionHandler: receives parsed action, calls Roblox engine APIs            │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 4. Directory Structure

```
roblox_bot/
├── docs/
│   ├── ADR-001-roblox-llm-bot-architecture.md
│   ├── LLD-001-low-level-design.md             ← this file
│   ├── TECH-STACK.md
│   └── IMPLEMENTATION-ROADMAP.md
│
├── lua/                            # Auxiliary only (Tier 3 supplement)
│   ├── AuxStateScript.lua          # Reads datastore objectives → POSTs to /aux-state
│   └── OverrideListener.lua        # Subscribes to MessagingService "HumanOverride"
│
├── bot/
│   ├── main.py                     # Entry point: starts all three tier tasks
│   ├── config.py                   # Pydantic settings from .env
│   │
│   ├── bus/
│   │   ├── __init__.py
│   │   └── state_bus.py            # SharedStateBus dataclass + threading locks
│   │
│   ├── tier1_reactive/
│   │   ├── __init__.py
│   │   ├── loop.py                 # Main 60fps asyncio loop
│   │   ├── capture.py              # mss screen capture → np.ndarray
│   │   ├── detector.py             # YOLOv8 inference wrapper
│   │   ├── cv_readers.py           # Health bar, ammo CV readers (OpenCV)
│   │   ├── fsm.py                  # FSM: ENGAGE/FLEE/NAVIGATE/LOOT/WAIT
│   │   └── input_executor.py       # pyautogui/xdotool action executor
│   │
│   ├── tier2_tactical/
│   │   ├── __init__.py
│   │   ├── loop.py                 # 200ms asyncio loop
│   │   ├── state_compressor.py     # SharedStateBus → CompressedState text (<200 tokens)
│   │   └── tactical_agent.py       # LLM call → TacticalIntent (JSON-mode)
│   │
│   ├── tier3_strategic/
│   │   ├── __init__.py
│   │   ├── loop.py                 # 5s asyncio loop
│   │   ├── state_builder.py        # Full context: CV state + Lua aux + screenshot
│   │   ├── strategic_agent.py      # LLM call → StrategicGoal (tool calling)
│   │   └── skill_library.py        # ChromaDB wrapper
│   │
│   ├── llm/
│   │   ├── __init__.py
│   │   ├── base.py                 # Abstract LLMProvider + LLMResponse
│   │   ├── anthropic_provider.py
│   │   ├── openai_provider.py
│   │   └── ollama_provider.py
│   │
│   ├── aux/
│   │   ├── __init__.py
│   │   └── open_cloud.py           # Human override via Open Cloud Messaging
│   │
│   └── tests/
│       ├── test_fsm.py
│       ├── test_detector.py
│       ├── test_tactical_agent.py
│       ├── test_strategic_agent.py
│       └── fixtures/
│           ├── sample_frame.png
│           └── sample_compressed_state.json
│
├── models/
│   └── yolov8_roblox.pt            # Fine-tuned YOLO weights (Git LFS)
│
├── data/
│   ├── skills/                     # ChromaDB persistent storage
│   └── sessions/                   # JSONL session replays
│
├── pyproject.toml
├── .env.example
└── README.md
```

---

## 5. Shared State Bus (`bot/bus/state_bus.py`)

The state bus is the single source of truth shared across all tiers. Each field group has its own `threading.Lock` — Tier 1 writes at 60fps while Tier 2 writes at 5fps; they must never block each other.

```python
from __future__ import annotations
from dataclasses import dataclass, field
from threading import Lock
from typing import Annotated, Literal, Optional
import numpy as np
from pydantic import BaseModel, Field, field_validator, model_validator

# ---------------------------------------------------------------------------
# BoundingBox — plain dataclass, never serialized externally
# ---------------------------------------------------------------------------
@dataclass
class BoundingBox:
    label: str          # "enemy" | "healthpack" | "ammo_crate" | "chest" | "flag"
    confidence: float
    x1: int; y1: int; x2: int; y2: int

    @property
    def cx(self) -> int: return (self.x1 + self.x2) // 2
    @property
    def cy(self) -> int: return (self.y1 + self.y2) // 2

# ---------------------------------------------------------------------------
# TacticalIntent — Pydantic model (LLM JSON → Python with validation)
# movement_vector is list[float] not tuple: JSON has no tuple type;
# using a list avoids silent type mismatches downstream in InputExecutor.
# ---------------------------------------------------------------------------
FSMStateLiteral = Literal["ENGAGE", "FLEE", "NAVIGATE", "LOOT", "WAIT"]
PriorityLiteral = Literal["survival", "objective", "explore"]

class TacticalIntent(BaseModel):
    fsm_state: FSMStateLiteral = "WAIT"
    aim_target: Optional[str] = None           # YOLO label to aim at, or None
    movement_vector: list[float] = Field(default=[0.0, 0.0], min_length=2, max_length=2)
    item_to_use: Optional[str] = None
    sub_goal: str = "Initializing"

    @field_validator("movement_vector")
    @classmethod
    def clamp_vector(cls, v: list[float]) -> list[float]:
        return [max(-1.0, min(1.0, x)) for x in v]

    model_config = {"extra": "ignore"}  # tolerate extra keys from LLM

class StrategicGoal(BaseModel):
    objective: str = "Explore and survive"
    priority: PriorityLiteral = "survival"
    context: str = ""  # injected into Tier 2 system prompt

    model_config = {"extra": "ignore"}

# ---------------------------------------------------------------------------
# SharedStateBus — one threading.Lock per field group.
# Locks are excluded from repr/dict to prevent serialization errors (#16).
# ---------------------------------------------------------------------------
@dataclass
class SharedStateBus:
    # Written by Tier 1 at ~60fps
    screen_frame: Optional[np.ndarray] = None
    detected_objects: list[BoundingBox] = field(default_factory=list)
    player_health_pct: float = 100.0
    player_ammo: int = 0
    _frame_lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    # Written by Tier 2 at ~5fps
    tactical_intent: TacticalIntent = field(
        default_factory=TacticalIntent
    )
    _tactical_lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    # Written by Tier 3 at ~0.2fps
    strategic_goal: StrategicGoal = field(
        default_factory=StrategicGoal
    )
    _strategic_lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    def update_frame(
        self, frame: np.ndarray, objects: list[BoundingBox],
        health: float, ammo: int
    ) -> None:
        with self._frame_lock:
            self.screen_frame = frame
            self.detected_objects = objects
            self.player_health_pct = health
            self.player_ammo = ammo

    def update_tactical(self, intent: TacticalIntent) -> None:
        with self._tactical_lock:
            self.tactical_intent = intent

    def update_strategic(self, goal: StrategicGoal) -> None:
        with self._strategic_lock:
            self.strategic_goal = goal

    def snapshot_frame(self) -> tuple[Optional[np.ndarray], list[BoundingBox], float, int]:
        """Thread-safe read of all Tier 1 fields at once."""
        with self._frame_lock:
            return (self.screen_frame, list(self.detected_objects),
                    self.player_health_pct, self.player_ammo)
```

---

## 6. Tier 1 — Reactive Layer

### 6.1 Screen Capture (`tier1_reactive/capture.py`)

```python
import mss
import numpy as np
import cv2

class ScreenCapture:
    def __init__(self, monitor_idx: int = 1):
        self.sct = mss.mss()
        # monitor_idx=1 is the primary display in mss. On multi-monitor or
        # Wine virtual desktop setups, verify with: python -c "import mss; print(mss.mss().monitors)"
        self.monitor = self.sct.monitors[monitor_idx]
        self._h = self.monitor["height"]
        self._w = self.monitor["width"]

    def grab(self) -> np.ndarray:
        """Returns RGB np.ndarray (H, W, 3). Target: < 5ms.

        mss returns BGRA — drop alpha and reverse channel order for YOLO
        which expects RGB. Using [:, :, 2::-1] is a zero-copy view.
        """
        raw = self.sct.grab(self.monitor)
        return np.array(raw)[:, :, 2::-1]  # BGRA → RGB, no copy

    @property
    def resolution(self) -> tuple[int, int]:
        """(width, height) of the capture region."""
        return self._w, self._h
```

### 6.2 Object Detector (`tier1_reactive/detector.py`)

YOLOv8n (nano variant) fine-tuned on Roblox assets. Nano chosen for < 12ms GPU inference — fits within the 16ms frame budget alongside capture and HUD reads.

```python
from ultralytics import YOLO

class ObjectDetector:
    LABELS = {"enemy", "healthpack", "ammo_crate", "chest", "flag"}

    def __init__(self, model_path: str):
        self.model = YOLO(model_path)

    def detect(self, frame: np.ndarray) -> list[BoundingBox]:
        results = self.model(frame, verbose=False, conf=0.5)[0]
        return [
            BoundingBox(results.names[int(b.cls)], float(b.conf), *map(int, b.xyxy[0]))
            for b in results.boxes
            if results.names[int(b.cls)] in self.LABELS
        ]
```

**YOLO fine-tuning plan:**
- Record 30–60 min of gameplay → extract at 2fps (~4,000–7,000 frames)
- Label in [Roboflow](https://roboflow.com): `enemy`, `healthpack`, `ammo_crate`, `chest`, `flag`, `door`
- Augmentations: brightness jitter, horizontal flip, motion blur
- Fine-tune YOLOv8n for 50 epochs; target mAP@0.5 ≥ 0.75

### 6.3 HUD Readers (`tier1_reactive/cv_readers.py`)

Static UI elements (health bar, ammo counter) are read with classical CV — faster and more reliable than YOLO for fixed-position elements.

```python
import cv2
import numpy as np

class HUDReader:
    """Reads HUD elements using classical CV.

    ROIs are expressed as fractions of (width, height) so they work at any
    resolution. Reference values are calibrated for a standard Roblox FPS HUD.

    IMPORTANT: Call recalibrate(width, height) once after the first frame
    capture so pixel coords are computed from the actual capture dimensions.
    """

    # Fractional ROIs: (x1_frac, y1_frac, x2_frac, y2_frac)
    # Calibrated against a typical Roblox FPS HUD — adjust per experience.
    _HEALTH_ROI_F = (0.026, 0.879, 0.156, 0.907)
    _AMMO_ROI_F   = (0.833, 0.879, 0.990, 0.907)

    def __init__(self):
        self._health_roi: tuple[int,int,int,int] | None = None
        self._ammo_roi:   tuple[int,int,int,int] | None = None
        self._ammo_cache: int = 0
        self._ammo_frame_counter: int = 0
        self.AMMO_SAMPLE_EVERY = 10  # read OCR once per 10 frames (~6Hz at 60fps)

    def recalibrate(self, width: int, height: int) -> None:
        """Compute pixel ROIs from capture resolution. Call once before use."""
        def _to_px(f: tuple[float,float,float,float]) -> tuple[int,int,int,int]:
            x1, y1, x2, y2 = f
            return int(x1*width), int(y1*height), int(x2*width), int(y2*height)
        self._health_roi = _to_px(self._HEALTH_ROI_F)
        self._ammo_roi   = _to_px(self._AMMO_ROI_F)

    def read_health_pct(self, frame: np.ndarray) -> float:
        """Color histogram on the health bar ROI. ~0.5ms."""
        assert self._health_roi, "Call recalibrate() first"
        x1, y1, x2, y2 = self._health_roi
        roi = frame[y1:y2, x1:x2]  # RGB frame
        # Green channel dominant = healthy (adjust thresholds per game palette)
        green_mask = cv2.inRange(roi, (0, 100, 0), (80, 255, 80))
        return float(np.clip(green_mask.sum() / (green_mask.size * 255) * 100, 0, 100))

    def read_ammo(self, frame: np.ndarray) -> int:
        """OCR the ammo counter. Runs every AMMO_SAMPLE_EVERY frames to stay
        within the 16ms frame budget — pytesseract adds 20–50ms per call.
        Returns cached value on non-sampled frames.
        """
        assert self._ammo_roi, "Call recalibrate() first"
        self._ammo_frame_counter += 1
        if self._ammo_frame_counter % self.AMMO_SAMPLE_EVERY != 0:
            return self._ammo_cache

        import pytesseract
        x1, y1, x2, y2 = self._ammo_roi
        roi = frame[y1:y2, x1:x2]
        # Convert RGB → grayscale for better OCR contrast
        gray = cv2.cvtColor(roi, cv2.COLOR_RGB2GRAY)
        _, thresh = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY)
        text = pytesseract.image_to_string(
            thresh,
            config="--psm 8 -c tessedit_char_whitelist=0123456789/"
        )
        try:
            self._ammo_cache = int(text.split("/")[0].strip())
        except ValueError:
            pass  # retain last known value
        return self._ammo_cache
```

### 6.4 FSM (`tier1_reactive/fsm.py`)

Tier 2 **sets** the FSM state via `TacticalIntent.fsm_state`. Tier 1 only **executes** it — never makes transition decisions autonomously.

```python
import math
from enum import Enum

class FSMState(str, Enum):
    ENGAGE   = "ENGAGE"    # attack nearest visible enemy
    FLEE     = "FLEE"      # retreat (Tier 2 decides when health is critical)
    NAVIGATE = "NAVIGATE"  # move toward sub_goal
    LOOT     = "LOOT"      # collect nearest pickup
    WAIT     = "WAIT"      # hold position

def _nearest(bus: SharedStateBus, label: str) -> BoundingBox | None:
    """Return the object closest to the screen centre in 2D.
    Using 2D Euclidean distance instead of horizontal-only distance (#8).
    Screen centre is derived from detected_objects; actual resolution is
    available from ScreenCapture but using a fixed 960,540 here is fine
    for 1080p — make dynamic if supporting other resolutions.
    """
    SCR_CX, SCR_CY = 960, 540  # TODO: pass from ScreenCapture.resolution
    candidates = [o for o in bus.detected_objects if o.label == label]
    return min(
        candidates,
        key=lambda b: math.dist((b.cx, b.cy), (SCR_CX, SCR_CY)),
        default=None,
    )

def _execute_fsm(
    state: FSMState,
    intent: "TacticalIntent",
    executor: "InputExecutor",
    bus: SharedStateBus,
) -> None:
    """Dispatch FSM state to the correct executor action.

    CRITICAL: States that do not call executor.move() must explicitly release
    movement keys to prevent key-stuck bugs when transitioning from a moving
    state (e.g. NAVIGATE → ENGAGE). (#9)
    """
    if state == FSMState.ENGAGE:
        executor.release_movement()          # stop strafing while aiming
        executor.aim_and_shoot(_nearest(bus, "enemy"))
    elif state == FSMState.FLEE:
        executor.move(intent.movement_vector)
    elif state == FSMState.NAVIGATE:
        executor.move(intent.movement_vector)
    elif state == FSMState.LOOT:
        executor.release_movement()          # stand still while looting
        executor.interact_nearest()
    elif state == FSMState.WAIT:
        executor.release_movement()
```

### 6.5 Input Executor (`tier1_reactive/input_executor.py`)

```python
import pyautogui
pyautogui.PAUSE = 0  # remove built-in delay between calls

_MOVE_KEYS = ('w', 'a', 's', 'd')

class InputExecutor:
    """Sends keyboard/mouse input to the focused window.

    Linux/X11 note: pyautogui sends events to the currently focused window.
    If Roblox/Wine loses focus (e.g. a notification steals it), all input
    goes to the wrong window. See IMPLEMENTATION-ROADMAP Phase 4 for the
    xdotool --window targeting workaround. (#14)
    """
    SENSITIVITY = 0.5
    DEAD_ZONE   = 0.1  # ignore movement vectors smaller than this

    def release_movement(self) -> None:
        """Release all WASD keys. Call this in any FSM state that doesn't
        explicitly move, to prevent key-stuck bugs on state transitions. (#9)
        """
        for k in _MOVE_KEYS:
            pyautogui.keyUp(k)

    def move(self, vector: list[float]) -> None:
        """Hold/release WASD based on a normalized [-1, 1] dx/dy vector.
        Both axes are handled every call — no key is left held from a
        previous frame if the new vector component crosses zero.
        """
        dx, dy = vector[0], vector[1]
        # X axis
        if dx > self.DEAD_ZONE:
            pyautogui.keyDown('d'); pyautogui.keyUp('a')
        elif dx < -self.DEAD_ZONE:
            pyautogui.keyDown('a'); pyautogui.keyUp('d')
        else:
            pyautogui.keyUp('a'); pyautogui.keyUp('d')
        # Y axis (w = forward in most Roblox games)
        if dy > self.DEAD_ZONE:
            pyautogui.keyDown('w'); pyautogui.keyUp('s')
        elif dy < -self.DEAD_ZONE:
            pyautogui.keyDown('s'); pyautogui.keyUp('w')
        else:
            pyautogui.keyUp('w'); pyautogui.keyUp('s')

    def aim_and_shoot(self, target: BoundingBox | None) -> None:
        if not target:
            return
        sw, sh = pyautogui.size()
        pyautogui.moveRel(
            (target.cx - sw // 2) * self.SENSITIVITY,
            (target.cy - sh // 2) * self.SENSITIVITY,
            duration=0,
        )
        pyautogui.click()

    def interact_nearest(self) -> None: pyautogui.press('e')
    def use_item(self, slot: int) -> None: pyautogui.press(str(slot))
```

### 6.6 Tier 1 Loop (`tier1_reactive/loop.py`)

```python
import asyncio
import time
import signal
from concurrent.futures import ThreadPoolExecutor

TARGET_FPS   = 60
FRAME_BUDGET = 1.0 / TARGET_FPS  # 16.67ms

# A single thread handles all blocking CV work (YOLO, OCR) so they don't
# starve Tier 2 and Tier 3 which share the same asyncio event loop. (#1)
_CV_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tier1-cv")

def _cv_pipeline(
    capture: ScreenCapture,
    detector: ObjectDetector,
    hud: HUDReader,
) -> tuple["np.ndarray", list[BoundingBox], float, int]:
    """Runs entirely in the CV thread — no event loop interaction."""
    frame   = capture.grab()              # ~5ms
    objects = detector.detect(frame)      # ~8–12ms GPU
    health  = hud.read_health_pct(frame)  # ~0.5ms
    ammo    = hud.read_ammo(frame)        # ~0.5ms (cached most frames)
    return frame, objects, health, ammo

async def run(bus: SharedStateBus, stop_event: asyncio.Event) -> None:
    """Tier 1 reactive loop.

    stop_event is set by the signal handler in main.py to trigger graceful
    shutdown — releases all held keys before exiting. (#7)
    """
    capture  = ScreenCapture(monitor_idx=settings.MONITOR_INDEX)
    detector = ObjectDetector(settings.YOLO_MODEL_PATH)
    hud      = HUDReader()
    executor = InputExecutor()
    loop     = asyncio.get_running_loop()

    # Compute pixel ROIs from actual capture resolution
    hud.recalibrate(*capture.resolution)

    try:
        while not stop_event.is_set():
            t0 = time.perf_counter()

            # Offload blocking CPU/GPU work to CV thread — yields event loop
            frame, objects, health, ammo = await loop.run_in_executor(
                _CV_EXECUTOR, _cv_pipeline, capture, detector, hud
            )

            bus.update_frame(frame, objects, health, ammo)

            intent = bus.tactical_intent
            _execute_fsm(FSMState(intent.fsm_state), intent, executor, bus)

            elapsed = time.perf_counter() - t0
            if elapsed > FRAME_BUDGET:
                log.debug("tier1_over_budget", elapsed_ms=elapsed * 1000)
            await asyncio.sleep(max(0.0, FRAME_BUDGET - elapsed))
    finally:
        # Guarantee no keys are left held after shutdown (#7)
        executor.release_movement()
        log.info("tier1_shutdown_clean")
```

---

## 7. Tier 2 — Tactical Layer

### 7.1 State Compressor (`tier2_tactical/state_compressor.py`)

Produces a < 200 token text snapshot — deliberately minimal to minimize Haiku inference cost and keep the 200ms cycle achievable.

```python
class StateCompressor:
    @staticmethod
    def compress(bus: SharedStateBus) -> str:
        enemies = [o for o in bus.detected_objects if o.label == "enemy"]
        items   = [o for o in bus.detected_objects if o.label in ("healthpack","ammo_crate")]
        g = bus.strategic_goal
        return "\n".join([
            f"Health: {bus.player_health_pct:.0f}%  Ammo: {bus.player_ammo}",
            f"Enemies visible: {len(enemies)}",
            f"Items nearby: {', '.join(o.label for o in items) or 'none'}",
            f"Strategic goal: {g.objective} (priority: {g.priority})",
            f"Context: {g.context}",
            "Output TacticalIntent JSON.",
        ])
```

### 7.2 Tactical Agent (`tier2_tactical/tactical_agent.py`)

Uses JSON-mode output — lower token overhead than tool calling, sufficient for the constrained decision space.

```python
TACTICAL_SYSTEM = """
You control a Roblox FPS character. Output ONLY valid TacticalIntent JSON.
Rules (apply in order):
1. health < 30% AND enemies visible → FLEE, movement_vector away from enemies
2. enemies visible AND health >= 30% → ENGAGE, aim_target = "enemy"
3. healthpack nearby AND health < 60% → LOOT
4. otherwise → NAVIGATE toward strategic goal
Schema: {"fsm_state": str, "aim_target": str|null, "movement_vector": [dx,dy],
         "item_to_use": str|null, "sub_goal": str}
"""

class TacticalAgent:
    def __init__(self, llm: LLMProvider):
        self.llm = llm

    async def decide(self, compressed: str) -> TacticalIntent:
        resp = await self.llm.chat(
            system=TACTICAL_SYSTEM, history=[], user_message=compressed,
            tools=[], response_format={"type": "json_object"}
        )
        # model_validate: ignores extra keys, coerces types (list→validated list),
        # raises ValidationError with a clear message on bad LLM output. (#2)
        return TacticalIntent.model_validate(json.loads(resp.raw))
```

### 7.3 Tier 2 Loop (`tier2_tactical/loop.py`)

```python
TACTICAL_INTERVAL_S = 0.2
TACTICAL_TIMEOUT_S  = TACTICAL_INTERVAL_S * 3   # 600ms — fail fast
TACTICAL_MIN_SLEEP  = 0.05                       # never spin faster than 20Hz

_backoff = [1.0, 2.0, 4.0, 8.0]  # exponential backoff on rate-limit errors

async def run(bus: SharedStateBus, agent: TacticalAgent, stop_event: asyncio.Event) -> None:
    compressor = StateCompressor()
    consecutive_errors = 0

    while not stop_event.is_set():
        t0 = time.perf_counter()
        try:
            # Hard timeout prevents a hung API call from parking this loop (#3)
            intent = await asyncio.wait_for(
                agent.decide(compressor.compress(bus)),
                timeout=TACTICAL_TIMEOUT_S,
            )
            bus.update_tactical(intent)
            consecutive_errors = 0
        except asyncio.TimeoutError:
            log.warning("tier2_timeout", timeout_s=TACTICAL_TIMEOUT_S)
            consecutive_errors += 1
        except Exception as e:
            consecutive_errors += 1
            wait = _backoff[min(consecutive_errors - 1, len(_backoff) - 1)]
            log.warning("tier2_error", error=str(e), backoff_s=wait)
            await asyncio.sleep(wait)  # backoff before retry on rate-limit (#11)
            continue

        elapsed = time.perf_counter() - t0
        await asyncio.sleep(max(TACTICAL_MIN_SLEEP, TACTICAL_INTERVAL_S - elapsed))
```

---

## 8. Tier 3 — Strategic Layer

### 8.1 State Builder (`tier3_strategic/state_builder.py`)

```python
class StrategicStateBuilder:
    @staticmethod
    def build(bus: SharedStateBus, skills: list, aux_state: dict | None) -> str:
        lines = [
            "=== STRATEGIC STATE ===",
            f"Health: {bus.player_health_pct:.0f}%  Ammo: {bus.player_ammo}",
            f"Current sub-goal: {bus.tactical_intent.sub_goal}",
            f"Enemies in view: {sum(1 for o in bus.detected_objects if o.label=='enemy')}",
        ]
        if aux_state:
            lines.append(f"Active objectives: {aux_state.get('objectives','none')}")
        if skills:
            lines.append("\n=== RELEVANT SKILLS ===")
            for s in skills:
                lines.append(f"[{s.name}] {s.description} (success rate: {s.success_rate:.0%})")
        lines.append("\nSet the next strategic objective (achievable in ~30s).")
        return "\n".join(lines)
```

### 8.2 Strategic Agent (`tier3_strategic/strategic_agent.py`)

Uses tool calling — Sonnet's structured output is more reliable than JSON-mode for open-ended planning.

```python
STRATEGIC_TOOLS = [{
    "name": "set_strategic_goal",
    "description": "Set the bot's high-level objective.",
    "input_schema": {
        "type": "object",
        "properties": {
            "objective": {"type": "string"},
            "priority":  {"type": "string", "enum": ["survival","objective","explore"]},
            "context":   {"type": "string", "description": "Injected into Tier 2 system prompt"}
        },
        "required": ["objective","priority","context"]
    }
}]

class StrategicAgent:
    def __init__(self, llm: LLMProvider, skills: SkillLibrary):
        self.llm = llm; self.skills = skills
        self.history: list[dict] = []

    async def decide(self, bus: SharedStateBus, aux_state: dict | None, screenshot_b64: str | None) -> StrategicGoal:
        relevant = await self.skills.query(bus)
        context  = StrategicStateBuilder.build(bus, relevant, aux_state)
        response = await self.llm.chat(
            system="You are the strategic brain of a Roblox FPS bot.",
            history=self.history, user_message=context,
            tools=STRATEGIC_TOOLS, image_b64=screenshot_b64
        )
        self.history += [{"role":"user","content":context},{"role":"assistant","content":response.raw}]
        if len(self.history) > 20:
            self.history = self.history[-20:]
        # Use model_validate instead of **kwargs to: ignore extra keys the LLM
        # may return, coerce types, and raise a clear ValidationError on bad
        # output rather than a cryptic TypeError. (#13)
        return StrategicGoal.model_validate(response.tool_input)
```

### 8.3 Tier 3 Loop (`tier3_strategic/loop.py`)

```python
STRATEGIC_INTERVAL_S = 5.0
STRATEGIC_TIMEOUT_S  = 30.0   # Sonnet + vision can take up to 10s; be generous
STRATEGIC_MIN_SLEEP  = 1.0    # never immediately re-fire if Sonnet runs over budget (#11)

async def run(
    bus: SharedStateBus,
    agent: StrategicAgent,
    screenshotter,   # ScreenCapture — capture_b64() must be called in CV thread
    aux_fetcher,     # AuxFetcher — async, fetches Lua datastore state via Open Cloud
    stop_event: asyncio.Event,
) -> None:
    loop = asyncio.get_running_loop()

    while not stop_event.is_set():
        t0 = time.perf_counter()
        try:
            # Screenshot capture is blocking (mss) — offload to thread (#1)
            screenshot_b64 = (
                await loop.run_in_executor(None, screenshotter.capture_b64)
                if settings.VISION_ENABLED else None
            )
            aux_state = await aux_fetcher.fetch()

            goal = await asyncio.wait_for(
                agent.decide(bus, aux_state, screenshot_b64),
                timeout=STRATEGIC_TIMEOUT_S,
            )
            bus.update_strategic(goal)  # StrategicGoal is already Pydantic-validated (#13)
        except asyncio.TimeoutError:
            log.error("tier3_timeout", timeout_s=STRATEGIC_TIMEOUT_S)
        except Exception as e:
            log.error("tier3_error", error=str(e))

        elapsed = time.perf_counter() - t0
        await asyncio.sleep(max(STRATEGIC_MIN_SLEEP, STRATEGIC_INTERVAL_S - elapsed))
```

---

## 9. LLM Provider Interface (`bot/llm/base.py`)

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

@dataclass
class LLMResponse:
    raw: str
    tool_name: Optional[str]
    tool_input: Optional[dict]
    prompt_tokens: int
    completion_tokens: int

class LLMProvider(ABC):
    @abstractmethod
    async def chat(
        self,
        system: str,
        history: list[dict],
        user_message: str,
        tools: list[dict],
        image_b64: Optional[str] = None,
        response_format: Optional[dict] = None,
    ) -> LLMResponse: ...
```

Implementations: `AnthropicProvider`, `OpenAIProvider`, `OllamaProvider`. Tier 2 defaults to Haiku; can switch to Ollama `qwen2-vl:7b` for zero-cost local operation.

---

## 9b. Skill Library (`tier3_strategic/skill_library.py`)

```python
from dataclasses import dataclass
from typing import Optional
import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

@dataclass
class Skill:
    name: str
    description: str
    action_sequence: list[str]   # human-readable steps
    success_rate: float          # rolling average, updated after each use

class SkillLibrary:
    """Persistent ChromaDB-backed skill store.

    Skills are stored as natural-language descriptions. On each Tier 3 cycle,
    the current strategic state is used as a query to retrieve the top-k most
    relevant past skills, which are injected into the Sonnet prompt.
    """
    COLLECTION = "skills"
    TOP_K = 3

    def __init__(self, persist_dir: str):
        self._client = chromadb.PersistentClient(path=persist_dir)
        self._col = self._client.get_or_create_collection(
            self.COLLECTION,
            embedding_function=DefaultEmbeddingFunction(),
        )

    async def query(self, bus: "SharedStateBus") -> list[Skill]:
        """Retrieve top-k skills relevant to the current game state."""
        if self._col.count() == 0:
            return []
        query_text = (
            f"{bus.strategic_goal.objective} "
            f"health={bus.player_health_pct:.0f}% "
            f"ammo={bus.player_ammo}"
        )
        results = self._col.query(query_texts=[query_text], n_results=self.TOP_K)
        skills = []
        for meta in results["metadatas"][0]:
            skills.append(Skill(
                name=meta["name"],
                description=meta["description"],
                action_sequence=meta["action_sequence"].split("|"),
                success_rate=float(meta["success_rate"]),
            ))
        return skills

    def store(self, skill: Skill, skill_id: str) -> None:
        """Upsert a skill after successful execution."""
        self._col.upsert(
            ids=[skill_id],
            documents=[skill.description],
            metadatas=[{
                "name": skill.name,
                "description": skill.description,
                "action_sequence": "|".join(skill.action_sequence),
                "success_rate": str(skill.success_rate),
            }],
        )
```

---

## 10. Entry Point (`bot/main.py`)

```python
import asyncio
import signal
from .bus.state_bus import SharedStateBus
from .tier1_reactive.loop import run as tier1_run
from .tier1_reactive.capture import ScreenCapture
from .tier2_tactical.loop import run as tier2_run
from .tier3_strategic.loop import run as tier3_run
from .tier2_tactical.tactical_agent import TacticalAgent
from .tier3_strategic.strategic_agent import StrategicAgent
from .tier3_strategic.skill_library import SkillLibrary
from .aux.open_cloud import AuxFetcher
from .llm.anthropic_provider import AnthropicProvider
from .config import settings
import structlog

log = structlog.get_logger()

async def main() -> None:
    bus        = SharedStateBus()
    stop_event = asyncio.Event()  # set by signal handler to trigger clean shutdown
    loop       = asyncio.get_running_loop()

    # Register SIGINT/SIGTERM → set stop_event (releases keys, exits loops) (#7)
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: stop_event.set())

    skills       = SkillLibrary(persist_dir=settings.CHROMADB_DIR)
    screenshotter = ScreenCapture(monitor_idx=settings.MONITOR_INDEX)
    aux_fetcher  = AuxFetcher(  # polls Lua datastore via Open Cloud REST
        api_key=settings.ROBLOX_API_KEY,
        universe_id=settings.ROBLOX_UNIVERSE_ID,
    )
    tactical  = TacticalAgent(llm=AnthropicProvider(model=settings.TACTICAL_MODEL))
    strategic = StrategicAgent(
        llm=AnthropicProvider(model=settings.STRATEGIC_MODEL),
        skills=skills,
    )

    log.info("bot_starting",
             tactical_model=settings.TACTICAL_MODEL,
             strategic_model=settings.STRATEGIC_MODEL)

    await asyncio.gather(
        tier1_run(bus, stop_event),
        tier2_run(bus, tactical, stop_event),
        tier3_run(bus, strategic, screenshotter, aux_fetcher, stop_event),
        return_exceptions=True,  # prevent one tier crash from silently killing others
    )
    log.info("bot_stopped")

if __name__ == "__main__":
    asyncio.run(main())
```

---

## 11. Configuration (`.env.example`)

```bash
# LLM models
TACTICAL_MODEL=claude-haiku-3-5           # Tier 2 — fast, cheap
STRATEGIC_MODEL=claude-sonnet-4-5         # Tier 3 — capable + vision
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_TACTICAL_MODEL=qwen2-vl:7b         # local Tier 2 alternative (free)

# Vision (Tier 3 only)
VISION_ENABLED=true

# YOLO
YOLO_MODEL_PATH=models/yolov8_roblox.pt
YOLO_CONFIDENCE=0.5

# Screen capture
MONITOR_INDEX=1
TARGET_FPS=60

# Tier cadences
TACTICAL_INTERVAL_S=0.2
STRATEGIC_INTERVAL_S=5.0

# Roblox Open Cloud (auxiliary only — Tier 3 objective polling + human override)
ROBLOX_API_KEY=your_api_key
ROBLOX_UNIVERSE_ID=1234567890

# Memory
CHROMADB_DIR=./data/skills
```

---

## 12. Sequence Diagram

```
Tier 1 (60fps)        Tier 2 (~5fps)        Tier 3 (~0.2fps)       LLM APIs
     │                      │                      │                    │
     │──capture──────┐      │                      │                    │
     │──YOLO detect──┐      │                      │                    │
     │──HUD reads────┐      │                      │                    │
     │──write bus───────────────────────────▶[Bus]                     │
     │──read intent◀─────────────────────────[Bus]                     │
     │──FSM execute──┐      │                      │                    │
    (16ms, repeating)       │                      │                    │
                            │──read bus snapshot───▶                   │
                            │──compress state───────▶                  │
                            │──────────────────────────── Haiku ───────▶│
                            │◀─────────────── TacticalIntent JSON ─────│
                            │──write bus──────▶[Bus]                   │
                         (200ms, repeating)    │                        │
                                               │──read bus──────────────▶
                                               │──build full context────▶
                                               │──capture screenshot────▶
                                               │──────────── Sonnet ────▶│
                                               │◀──── StrategicGoal ─────│
                                               │──write bus──────▶[Bus] │
                                           (5s, repeating)
```

---

## 13. Error Handling

| Failure | Behavior | Tier 1 Impact |
|---|---|---|
| Tier 2 LLM error / timeout | Retain last `TacticalIntent`, log warning | None — continues at full speed |
| Tier 3 LLM error / timeout | Retain last `StrategicGoal`, log error | None |
| Tier 2 rate limit (429) | Exponential backoff 1→2→4→8s | None |
| YOLO model not found | Hard fail at startup | N/A |
| Screen capture error | Skip frame, log warning | 1 frame lost |
| Tier 1 over frame budget | Log warning, skip sleep delay | Next frame starts immediately |
| Ollama offline | Fall back to API provider | None |

---

## 14. Observability

- **Structured logs (structlog):** JSON per Tier 2 and Tier 3 decision; Tier 1 sampled 1/60 to avoid log flood
- **Prometheus metrics:** `tier1_fps`, `tier2_latency_ms_p50/p95`, `tier3_latency_ms`, `yolo_detections_total`, `fsm_state` (label gauge)
- **Session replay:** Tier 3 history + bus snapshots → `data/sessions/{session_id}.jsonl`
- **Human override:** `POST /override {"objective": "..."}` writes directly to `SharedStateBus.strategic_goal`

---

## 14b. Auxiliary Fetcher (`aux/open_cloud.py`)

```python
import httpx
from typing import Optional

class AuxFetcher:
    """Polls Lua-written datastore objectives via the Roblox Open Cloud REST API.

    Returns None (not raises) when the API is unavailable so Tier 3 can
    proceed with CV-only state. (#12)
    """
    BASE_URL = "https://apis.roblox.com/datastores/v1/universes"

    def __init__(self, api_key: str, universe_id: str):
        self._headers = {"x-api-key": api_key}
        self._universe_id = universe_id

    async def fetch(self) -> Optional[dict]:
        if not self._universe_id or not self._headers["x-api-key"]:
            return None  # Lua aux not configured — skip gracefully
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                r = await client.get(
                    f"{self.BASE_URL}/{self._universe_id}/standard-datastores"
                    "/datastore/entries/entry",
                    params={"datastoreName": "BotObjectives", "entryKey": "current"},
                    headers=self._headers,
                )
                r.raise_for_status()
                return r.json()
        except Exception as e:
            log.warning("aux_fetch_failed", error=str(e))
            return None
```

---

## 15. Security

- All API keys in `.env` only — never committed to VCS
- Open Cloud API key scoped to Messaging Service publish only (least privilege)
- Override HTTP endpoint gated with `BOT_TOKEN` header
- Screenshots not persisted or logged at DEBUG level in production
