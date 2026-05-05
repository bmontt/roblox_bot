# Implementation Roadmap

**Project:** Roblox LLM Bot  
**Last Updated:** 2026-05-05  
**Status:** Planning  
**Architecture:** 3-Tier Hierarchical Async Agent (see [ADR-001](./ADR-001-roblox-llm-bot-architecture.md))

---

## Phase 1 — Project Scaffold & Screen Capture (Week 1)

**Goal:** Capture the game screen, confirm the capture pipeline works at 60fps on the dev machine, and stand up the shared state bus.

### Tasks

- [ ] **P1-1** Set up Python project with `pyproject.toml`: `mss`, `Pillow`, `opencv-python`, `ultralytics`, `structlog`, `pydantic`, `asyncio`
- [ ] **P1-2** Implement `SharedStateBus` with per-field `threading.Lock`s
- [ ] **P1-3** Implement `ScreenCapture` (mss) — measure frame grab latency, target < 5ms
- [ ] **P1-4** Implement stub `HUDReader` — hardcode health=100, ammo=30 for now
- [ ] **P1-5** Implement stub `ObjectDetector` — return empty list for now
- [ ] **P1-6** Implement stub `InputExecutor` — log actions instead of executing them
- [ ] **P1-7** Implement Tier 1 loop with frame budget tracking — confirm 60fps achievable
- [ ] **P1-8** Log frame times to confirm < 16ms total Tier 1 budget with stubs

**Success Criteria:** Tier 1 loop runs at ≥ 55fps with all stubs. Frame budget logged.

---

## Phase 2 — YOLO Training & Detection (Week 2–3)

**Goal:** Fine-tune YOLOv8n on the target Roblox experience. Replace stub detector with real detections.

### Tasks

- [ ] **P2-1** Record 30–60 min of gameplay footage in the target experience
- [ ] **P2-2** Extract frames at 2fps using OpenCV (produces ~4,000–7,000 images)
- [ ] **P2-3** Upload to Roboflow, label classes: `enemy`, `healthpack`, `ammo_crate`, `chest`, `flag`, `door`
- [ ] **P2-4** Apply augmentations (brightness jitter, horizontal flip, motion blur)
- [ ] **P2-5** Export YOLOv8 format dataset; fine-tune YOLOv8n for 50 epochs
- [ ] **P2-6** Evaluate: target mAP@0.5 ≥ 0.75 before proceeding
- [ ] **P2-7** Replace stub `ObjectDetector` with real YOLO model
- [ ] **P2-8** Calibrate `HUDReader` ROIs for target game's health/ammo bar positions
- [ ] **P2-9** Re-measure frame budget with real YOLO — confirm still ≥ 55fps

**Success Criteria:** Bot detects enemies and items live in the game with mAP ≥ 0.75. Full Tier 1 still runs at ≥ 55fps.

---

## Phase 3 — Input Execution & FSM (Week 4)

**Goal:** Wire FSM to real `pyautogui` input. Confirm the bot can physically move the character.

### Tasks

- [ ] **P3-1** Implement real `InputExecutor` with `pyautogui` (X11 required; confirm on dev machine)
- [ ] **P3-2** Implement FSM with all 5 states: `ENGAGE`, `FLEE`, `NAVIGATE`, `LOOT`, `WAIT`
- [ ] **P3-3** Hard-code `TacticalIntent` to `NAVIGATE` with a fixed `movement_vector` — confirm character moves
- [ ] **P3-4** Hard-code `TacticalIntent` to `ENGAGE` — confirm aim and shoot works against a dummy target
- [ ] **P3-5** Integration test: Tier 1 loop with real CV + real input runs at ≥ 55fps and moves character correctly

**Success Criteria:** Bot can physically move and aim in the game under hardcoded intent. No LLM yet.

---

## Phase 4 — Tier 2: Tactical LLM (Week 5)

**Goal:** Replace hardcoded `TacticalIntent` with live LLM decisions from Claude Haiku.

### Tasks

- [ ] **P4-1** Implement `LLMProvider` abstract base + `AnthropicProvider` (JSON-mode)
- [ ] **P4-2** Implement `StateCompressor` — produce < 200 token compressed state
- [ ] **P4-3** Implement `TacticalAgent` — call Haiku, parse `TacticalIntent` JSON
- [ ] **P4-4** Implement Tier 2 loop (200ms cadence, background asyncio task)
- [ ] **P4-5** Wire `main.py` to launch Tier 1 + Tier 2 concurrently via `asyncio.gather`
- [ ] **P4-6** Verify Tier 1 FPS is unaffected by Tier 2 LLM calls
- [ ] **P4-7** Integration test: bot correctly switches to `FLEE` when health < 30% and enemy is visible

**Success Criteria:** LLM makes tactical decisions at ~5fps. Tier 1 remains at ≥ 55fps throughout.

---

## Phase 5 — Tier 3: Strategic LLM + Skill Library (Week 6)

**Goal:** Add the strategic planning tier with Claude Sonnet, ChromaDB skill library, and Lua auxiliary state.

### Tasks

- [ ] **P5-1** Implement `StrategicStateBuilder` — full context with skills and aux state
- [ ] **P5-2** Implement `StrategicAgent` — Sonnet with tool calling, `set_strategic_goal`
- [ ] **P5-3** Implement Tier 3 loop (5s cadence, background asyncio task)
- [ ] **P5-4** Implement `SkillLibrary` with ChromaDB — add, query, record outcome
- [ ] **P5-5** Write `AuxStateScript.lua` — read datastore objectives and POST to `/aux-state` FastAPI endpoint
- [ ] **P5-6** Wire all three tiers in `main.py` via `asyncio.gather`
- [ ] **P5-7** Test: Tier 3 correctly elevates priority to "objective" when health > 60% and enemies are cleared

**Success Criteria:** All three tiers run concurrently. Strategic goals propagate to Tier 2 context within 5s.

---

## Phase 6 — Vision Fallback & Multi-Provider (Week 7)

**Goal:** Add optional screenshot to Tier 3 for spatial reasoning. Add Ollama as a zero-cost Tier 2 alternative.

### Tasks

- [ ] **P6-1** Implement `Screenshotter.capture_b64()` — mss capture → resize to 1024px → base64 PNG
- [ ] **P6-2** Wire screenshot into `tier3_strategic/loop.py` when `VISION_ENABLED=true`
- [ ] **P6-3** Implement `OllamaProvider` for Tier 2 (qwen2-vl:7b) — manual JSON parse fallback for models without JSON-mode
- [ ] **P6-4** Implement `OpenAIProvider` as alternative Tier 3 provider
- [ ] **P6-5** Add provider routing in config: `TACTICAL_PROVIDER` and `STRATEGIC_PROVIDER` env vars
- [ ] **P6-6** Benchmark Ollama Tier 2: confirm < 400ms inference on GPU; fall back to Haiku if > 400ms

**Success Criteria:** Bot runs 1 hour on Ollama Tier 2 with zero API cost. Vision Tier 3 triggers and improves decisions in complex spatial scenarios.

---

## Phase 7 — Human Override & Hardening (Week 8)

**Goal:** Production reliability, monitoring, human-in-the-loop override capability.

### Tasks

- [ ] **P7-1** Add FastAPI server alongside bot loop (separate asyncio task): `POST /override`, `GET /status`, `GET /metrics`
- [ ] **P7-2** `POST /override` writes directly to `SharedStateBus.strategic_goal` — authenticated with `BOT_TOKEN`
- [ ] **P7-3** Add Prometheus metrics: `tier1_fps`, `tier2_latency_ms`, `tier3_latency_ms`, `yolo_detections_total`, `fsm_state`
- [ ] **P7-4** Implement circuit breaker: if Tier 2 fails 5× in a row, escalate Tier 1 to safe `WAIT` state
- [ ] **P7-5** Implement session replay writer: Tier 3 history + bus snapshots → `data/sessions/{id}.jsonl`
- [ ] **P7-6** Write `docker-compose.yml` for local deployment (bot + Prometheus + Grafana)
- [ ] **P7-7** 4-hour stress test: log analysis, failure modes, FPS consistency report

**Success Criteria:** Bot runs 4 hours without crashes. All failures handled gracefully. Tier 1 FPS never drops below 45. Human override works within 1 decision cycle.

---

## Milestones Summary

| Milestone | Phase | Target Week | Deliverable |
|---|---|---|---|
| M1: CV Pipeline Live | Phase 1–2 | Week 3 | 60fps screen capture + YOLO detection |
| M2: Bot Moves | Phase 3 | Week 4 | Real input execution, FSM operational |
| M3: Tactical LLM Live | Phase 4 | Week 5 | Tier 2 Haiku driving FSM decisions |
| M4: Full 3-Tier | Phase 5 | Week 6 | All tiers running, skill library active |
| M5: Multi-Provider | Phase 6 | Week 7 | Ollama Tier 2, vision Tier 3 |
| M6: Production | Phase 7 | Week 8 | Hardened, monitored, 4hr stress test passed |

---

## Deferred / Stretch Goals

- **Automatic Curriculum (Tier 4):** A meta-agent above Tier 3 that proposes novel challenges and tracks long-term progression — Voyager-style.
- **Multi-agent coordination:** Multiple bots in the same private server sharing a Redis state bus and coordinating via Tier 3 goals.
- **Fine-tuned Tier 2 model:** Collect Tier 2 decision logs (input + output) and fine-tune Qwen-7B — match Haiku quality at zero API cost.
- **Roboflow Active Learning:** Feed low-confidence YOLO detections back to Roboflow for continuous model improvement.
- **Demo-conditioned bootstrap:** Record human playthrough via OpenAdapt and use it to seed the skill library with high-quality initial skills.
- **Web dashboard:** Live view of SharedStateBus state, tier latencies, skill library, and cost tracker.

---

## Phase 1 — Foundation (Week 1–2)

**Goal:** Python server accepts game state JSON and returns a hardcoded or rule-based action. No LLM yet. Validate the Lua ↔ Python communication pipeline.

### Tasks

- [ ] **P1-1** Set up Python project with `pyproject.toml`, `fastapi`, `uvicorn`, `pydantic`
- [ ] **P1-2** Define all Pydantic models: `GameState`, `PlayerState`, `WorldState`, `BotAction`
- [ ] **P1-3** Implement `POST /state` FastAPI endpoint with `BOT_TOKEN` auth
- [ ] **P1-4** Write `LuaAgentScript.lua` — state collection and HTTP POST to Python server
- [ ] **P1-5** Write `ActionHandler` in Lua — receive and execute `BotAction` JSON
- [ ] **P1-6** Set up ngrok tunnel for HTTPS during development
- [ ] **P1-7** Enable `HttpService` in Roblox Studio and whitelist ngrok domain
- [ ] **P1-8** Integration test: bot server receives live state, returns `wait` action, Lua executes it
- [ ] **P1-9** Write unit tests for Pydantic models (valid + invalid payloads)

**Success Criteria:** Lua → Python round-trip works end-to-end with a hardcoded response. State JSON is complete and matches schema.

---

## Phase 2 — LLM Integration (Week 3–4)

**Goal:** Replace hardcoded action with a real LLM decision using Anthropic Claude. Implement ReAct loop and tool calling.

### Tasks

- [ ] **P2-1** Implement `LLMProvider` abstract base class and `AnthropicProvider`
- [ ] **P2-2** Define all tool schemas in `tools.py` (move, jump, interact, use_item, equip, attack, wait, chat)
- [ ] **P2-3** Implement `StateBuilder.build()` — structured text context from `GameState`
- [ ] **P2-4** Implement `Agent.decide()` — call LLM with state + tools, parse tool call response
- [ ] **P2-5** Write system prompt and test against mock game states
- [ ] **P2-6** Wire agent into FastAPI endpoint — replace hardcoded action
- [ ] **P2-7** Add conversation history management (`max_turns` trimming)
- [ ] **P2-8** Integration test: LLM correctly selects `use_item(HealthPotion)` when health is low
- [ ] **P2-9** Add structured logging (structlog): log each decision with tick, action, latency, tokens

**Success Criteria:** LLM controls the character in a simple scenario (e.g., navigate to a chest). Decisions are logged with full context.

---

## Phase 3 — Memory & Skills (Week 5)

**Goal:** Add ChromaDB skill library. Bot learns from successful action sequences and reuses them.

### Tasks

- [ ] **P3-1** Set up ChromaDB with persistent storage
- [ ] **P3-2** Implement `SkillLibrary`: `add_skill`, `query`, `record_outcome`
- [ ] **P3-3** Implement `StateBuilder.summarize_for_skill_query()` — compact state for embedding
- [ ] **P3-4** Wire skill retrieval into `Agent.decide()` — prepend relevant skills to context
- [ ] **P3-5** Add skill recording — after each `last_action_result`, record success/failure
- [ ] **P3-6** Seed library with 5–10 hand-authored skills for common scenarios
- [ ] **P3-7** Test: verify skill retrieval improves decision quality in repeated scenarios

**Success Criteria:** Bot reuses a "collect health pack" skill reliably. Skill success rate is tracked in ChromaDB.

---

## Phase 4 — Vision Fallback (Week 6)

**Goal:** Add optional screenshot capture. Trigger vision analysis when structured state is insufficient (low health + unknown terrain, complex navigation, etc.).

### Tasks

- [ ] **P4-1** Implement `Screenshotter` using `mss` — capture, resize, base64 encode
- [ ] **P4-2** Add `screenshot_b64` field to `GameState` (optional, only populated when triggered)
- [ ] **P4-3** Implement vision fallback trigger logic in `Agent.decide()`:
  - Trigger when `player.health < VISION_FALLBACK_HEALTH_THRESHOLD`
  - Trigger when LLM confidence < 0.5 (if model reports it)
  - Trigger on explicit `needs_vision` flag from Lua
- [ ] **P4-4** Update `AnthropicProvider.chat()` to include image content blocks when `image_b64` is set
- [ ] **P4-5** Implement Set-of-Mark overlay: use OpenCV to draw numbered boxes on interactables detected via template matching
- [ ] **P4-6** Test vision mode: bot correctly identifies and navigates to a health pack not in structured sensor range

**Success Criteria:** Vision fallback triggers correctly, adds minimal overhead (~2s), and improves decisions in complex spatial scenarios.

---

## Phase 5 — Multi-Provider & Cost Optimization (Week 7)

**Goal:** Add OpenAI and Ollama providers. Implement tiered decision-making (cheap model for routine, expensive for complex).

### Tasks

- [ ] **P5-1** Implement `OpenAIProvider`
- [ ] **P5-2** Implement `OllamaProvider` (with vision support for qwen2-vl, manual JSON parse for llava)
- [ ] **P5-3** Implement tiered routing in `Agent`:
  - Routine decisions (health > 50%, no hostiles) → Haiku or Ollama
  - Combat / complex navigation → Sonnet or GPT-4o
  - Vision required → Sonnet or GPT-4o (Ollama vision models insufficient)
- [ ] **P5-4** Add token usage tracking and cost estimation to logs
- [ ] **P5-5** Benchmark: compare decision quality across providers on a fixed set of game state scenarios

**Success Criteria:** Can run 1+ hour session on Ollama with zero API cost. Claude escalation triggers correctly in combat.

---

## Phase 6 — Observability & Hardening (Week 8)

**Goal:** Production-ready reliability, monitoring, and human override.

### Tasks

- [ ] **P6-1** Add Prometheus metrics endpoint (`/metrics`): decisions/s, LLM latency p50/p95, action type distribution, vision call rate
- [ ] **P6-2** Implement session replay: write full `conversation_history` + game states to JSONL per session
- [ ] **P6-3** Add human override endpoint: `POST /override` — inject a specific action into the next cycle
- [ ] **P6-4** Add circuit breaker: if LLM fails 3× in a row, emit `wait` actions until recovered
- [ ] **P6-5** Rate limit the `/state` endpoint to prevent Lua bug loops from hammering the server
- [ ] **P6-6** Write `docker-compose.yml` for easy local deployment
- [ ] **P6-7** Full end-to-end stress test: 4-hour session, log analysis, identify failure modes

**Success Criteria:** Bot runs for 4 hours without crashes. All failures are handled gracefully. Session logs are complete and replayable.

---

## Milestones Summary

| Milestone | Phase | Target Week | Deliverable |
|---|---|---|---|
| M1: Pipeline Live | Phase 1 | Week 2 | Lua ↔ Python working, hardcoded actions |
| M2: LLM Driving | Phase 2 | Week 4 | LLM makes real game decisions |
| M3: Learning Bot | Phase 3 | Week 5 | Skill library operational |
| M4: Full Vision | Phase 4 | Week 6 | Vision fallback integrated |
| M5: Multi-Model | Phase 5 | Week 7 | Tiered provider routing |
| M6: Production | Phase 6 | Week 8 | Hardened, monitored, deployable |

---

## Deferred / Stretch Goals

- **Automatic Curriculum:** Like Voyager, have the LLM propose its own next goal rather than receiving a fixed objective. Requires a "planner" agent above the "actor" agent.
- **Multi-agent:** Multiple bots in the same experience, coordinating via a shared Redis state bus.
- **Fine-tuning:** Collect session JSONL data and fine-tune a small model (Qwen-7B) on good decisions — reduce cost while matching GPT-4o quality.
- **Demo-conditioned bootstrap:** Record a human playthrough and use it (OpenAdapt-style) to bootstrap the first set of skills.
- **Web UI:** Simple dashboard showing current bot state, active objectives, skill library, and live token costs.
