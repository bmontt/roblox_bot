# Project Status

**Project:** Roblox LLM Bot  
**Architecture:** 3-Tier Hierarchical Async Agent  
**Last Updated:** 2026-05-05

---

## Overview

A bot that plays Roblox FPS experiences using a three-tier async pipeline:
- **Tier 1** (60fps) — Computer vision (YOLOv8 + OpenCV) drives frame-level reactions. No LLM in this path.
- **Tier 2** (~5fps) — Claude Haiku / local qwen2-vl sets `TacticalIntent` (FSM state, movement, aim target).
- **Tier 3** (~0.2fps) — Claude Sonnet sets `StrategicGoal` (objective, priority, context for Tier 2).

All three tiers run concurrently via `asyncio.gather` and communicate through a thread-safe `SharedStateBus`.

---

## What's Done

### Documentation (`docs/`)
- [x] **ADR-001** — Architecture Decision Record: why 3-tier async was chosen over synchronous approaches; latency problem analysis; compliance notes
- [x] **LLD-001** — Full low-level design: all component specs, Pydantic data models, code skeletons, sequence diagram, error handling table, observability plan
- [x] **TECH-STACK.md** — Library reference by tier, GPU requirements, LLM comparison table, cost estimates (~$6/hr worst case, ~$0.32/hr with Ollama + gpt-4o-mini)
- [x] **IMPLEMENTATION-ROADMAP.md** — 8-week phased plan (P1–P7)

### Code Scaffold (`bot/`)
- [x] **`pyproject.toml`** — Full dependency manifest, dev extras, ruff/mypy config, pytest settings
- [x] **`.env.example`** — All config keys documented with inline notes
- [x] **`bot/config.py`** — Pydantic `Settings` model loaded from `.env`
- [x] **`bot/bus/state_bus.py`** — `SharedStateBus`, `TacticalIntent`, `StrategicGoal`, `BoundingBox` — all Pydantic-validated with per-group `threading.Lock`s
- [x] **`bot/tier1_reactive/capture.py`** — `ScreenCapture`: mss BGRA→RGB, `capture_b64()` for vision LLM
- [x] **`bot/tier1_reactive/detector.py`** — `ObjectDetector`: YOLOv8n wrapper with stub fallback when model file absent
- [x] **`bot/tier1_reactive/cv_readers.py`** — `HUDReader`: resolution-relative ROIs, pytesseract sampled every 10 frames
- [x] **`bot/tier1_reactive/fsm.py`** — `FSMState` enum, `execute_fsm()`, `_nearest()` with 2D Euclidean distance
- [x] **`bot/tier1_reactive/input_executor.py`** — `InputExecutor`: WASD with dead zone, `release_movement()` for key-leak prevention
- [x] **`bot/tier1_reactive/loop.py`** — 60fps loop with `ThreadPoolExecutor` for CV (YOLO offloaded, event loop never blocked), `stop_event` + `finally` key release
- [x] **`bot/tier2_tactical/tactical_agent.py`** — `TacticalAgent` + `StateCompressor`, `model_validate()` deserialization
- [x] **`bot/tier2_tactical/loop.py`** — 200ms loop with `asyncio.wait_for` timeout, exponential backoff (1→2→4→8s), minimum sleep floor
- [x] **`bot/tier3_strategic/strategic_agent.py`** — `StrategicAgent` with tool calling, rolling 20-message history, `model_validate()` on tool output
- [x] **`bot/tier3_strategic/loop.py`** — 5s loop with `asyncio.wait_for`, 1s minimum sleep floor, screenshot offloaded to thread
- [x] **`bot/tier3_strategic/skill_library.py`** — `SkillLibrary`: ChromaDB persistent store, semantic `query()` + `store()`
- [x] **`bot/llm/base.py`** — `LLMProvider` ABC, `LLMResponse` dataclass
- [x] **`bot/llm/anthropic_provider.py`** — `AnthropicProvider`: tool calling + vision support
- [x] **`bot/llm/ollama_provider.py`** — `OllamaProvider`: local zero-cost Tier 2 alternative
- [x] **`bot/aux/open_cloud.py`** — `AuxFetcher`: Roblox Open Cloud datastore polling, graceful `None` on failure
- [x] **`bot/main.py`** — Entry point: `asyncio.gather` of all 3 tiers, `SIGINT`/`SIGTERM` signal handlers, `return_exceptions=True`
- [x] **`bot/tests/test_core.py`** — Tests for Pydantic validation, vector clamping, FSM enum, 2D nearest-enemy logic, bus thread-safety helpers

### Known Issues Fixed in Scaffold
All 17 issues identified in pre-implementation review were addressed:
- asyncio event loop starvation (YOLO in `ThreadPoolExecutor`)
- `movement_vector` tuple/list JSON mismatch (Pydantic `list[float]`)
- Missing LLM call timeouts (`asyncio.wait_for`)
- BGRA→RGB channel order (`[:, :, 2::-1]`)
- Key stuck on shutdown (`finally: release_movement()`)
- pytesseract on every frame (sampled every 10 frames)
- Hardcoded 1920×1080 ROIs (fractional, `recalibrate()` at startup)
- 1D nearest-enemy distance (2D Euclidean)
- Key leak on FSM transition (`release_movement()` in non-move states)
- `screenshotter=...` Ellipsis placeholders (concrete `ScreenCapture` + `AuxFetcher`)
- `StrategicGoal(**kwargs)` unvalidated (`model_validate` + `extra='ignore'`)
- Tier 3 re-fire on overrun (1s minimum sleep floor)
- `Lock` fields breaking serialization (`repr=False, compare=False`)
- `SkillLibrary` undefined (fully implemented)
- `AuxFetcher` undefined (fully implemented)

---

## What's Next

### Phase 2 — YOLO Training (Weeks 2–3)
- [ ] Record 30–60 min of gameplay in target Roblox experience
- [ ] Extract frames at 2fps → ~4,000–7,000 images
- [ ] Label in Roboflow: `enemy`, `healthpack`, `ammo_crate`, `chest`, `flag`, `door`
- [ ] Fine-tune YOLOv8n for 50 epochs, target mAP@0.5 ≥ 0.75
- [ ] Save weights to `models/yolov8_roblox.pt`, update `YOLO_MODEL_PATH` in `.env`
- [ ] Write `bot/tests/test_detector.py` with real inference on `tests/fixtures/sample_frame.png`

### Phase 3 — Input & FSM Live Test (Week 4)
- [ ] Verify `mss` captures the correct monitor with Roblox/Wine running
- [ ] Calibrate `HUDReader` ROI fractions for the target experience
- [ ] Smoke test `InputExecutor` in a safe environment (confirm WASD sends to Wine window)
- [ ] Resolve X11 focus issue: implement `xdotool --window <id>` targeting in `input_executor.py`
- [ ] Write `bot/tests/test_fsm.py` with mocked bus + executor

### Phase 4 — Tier 2 Integration (Week 5)
- [ ] Wire `AnthropicProvider` with real `ANTHROPIC_API_KEY`
- [ ] Run Tier 2 loop standalone against a live game session, log `TacticalIntent` decisions
- [ ] Tune `TACTICAL_SYSTEM` prompt rules against observed game states
- [ ] Optionally: validate `OllamaProvider` with `qwen2-vl:7b` as drop-in replacement
- [ ] Write `bot/tests/test_tactical_agent.py` with mocked LLM responses

### Phase 5 — Tier 3 + ChromaDB (Week 6)
- [ ] Wire `StrategicAgent` with Sonnet, enable `VISION_ENABLED=true`
- [ ] Run full 3-tier stack; observe `StrategicGoal` → `TacticalIntent` propagation
- [ ] Store first successful action sequences as skills in ChromaDB
- [ ] Enable Lua auxiliary if desired: deploy `lua/AuxStateScript.lua` to owned experience
- [ ] Write `bot/tests/test_strategic_agent.py`

### Phase 6 — Hardening & 4-Hour Stress Test (Week 7–8)
- [ ] Add Prometheus metrics endpoint (`/metrics`) with `tier1_fps`, `tier2_latency_p95`, etc.
- [ ] Implement session replay writer (`data/sessions/*.jsonl`)
- [ ] Implement HTTP override API (`POST /override`) with `BOT_TOKEN` auth
- [ ] Run 4-hour continuous session; profile memory, CPU, GPU, and API costs
- [ ] Tune `AMMO_SAMPLE_EVERY`, `YOLO_CONFIDENCE`, `TACTICAL_INTERVAL_S` based on results

---

## Environment Setup

```bash
# 1. Create and activate venv
python3.12 -m venv .venv
source .venv/bin/activate

# 2. Install project + dev dependencies
pip install -e ".[dev]"

# 3. Copy and fill in config
cp .env.example .env

# 4. (Optional) Start local Ollama for zero-cost Tier 2
ollama pull qwen2-vl:7b

# 5. Run tests (stub detector used — no GPU required yet)
pytest

# 6. Run the bot
python -m bot.main
```

### Linux Requirements
- X11 session (not Wayland) for `pyautogui` — set `GDK_BACKEND=x11` on GNOME Wayland
- Roblox via Wine (Lutris recommended)
- `python3-xlib`: `pip install python3-xlib`
- Tesseract OCR: `sudo apt install tesseract-ocr`
- GPU (NVIDIA recommended): 8GB+ VRAM for YOLO + Ollama simultaneously

---

## File Structure

```
roblox_bot/
├── bot/
│   ├── main.py                     ← entry point
│   ├── config.py                   ← pydantic settings
│   ├── bus/state_bus.py            ← SharedStateBus + data models
│   ├── tier1_reactive/             ← capture, YOLO, HUD, FSM, input, loop
│   ├── tier2_tactical/             ← state compressor, tactical agent, loop
│   ├── tier3_strategic/            ← strategic agent, skill library, loop
│   ├── llm/                        ← Anthropic, Ollama providers + ABC
│   ├── aux/                        ← Open Cloud datastore fetcher
│   └── tests/                      ← pytest suite
├── docs/
│   ├── ADR-001-roblox-llm-bot-architecture.md
│   ├── LLD-001-low-level-design.md
│   ├── TECH-STACK.md
│   └── IMPLEMENTATION-ROADMAP.md
├── models/                         ← yolov8_roblox.pt (Git LFS, post Phase 2)
├── data/skills/                    ← ChromaDB persistent storage
├── lua/                            ← auxiliary Lua scripts (optional)
├── pyproject.toml
├── .env.example
└── PROJECT_STATUS.md               ← this file
```
