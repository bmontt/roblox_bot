# ADR-001: Roblox LLM-Piloted Bot Architecture

**Status:** Revised (supersedes initial proposal 2026-05-05)  
**Date:** 2026-05-05  
**Revision Date:** 2026-05-05  
**Deciders:** @bmontt  
**Tags:** roblox, llm, agent, bot, architecture, fps, computer-vision

---

## Context

We want to build a bot that can play a Roblox experience (including fast-paced FPS games) where high-level decision-making is delegated to a Large Language Model (LLM). The bot must:

1. Observe the current game state at frame rate
2. React to immediate threats (enemies, hazards) in < 16ms
3. Make tactical decisions (positioning, weapon choice) in ~200ms
4. Set strategic goals (objectives, routing) in ~2–5s via LLM
5. Execute actions via keyboard/mouse input simulation

### The Core Latency Problem

The initial design used a synchronous Lua → Python server → LLM → Roblox loop. Measured end-to-end latency per decision cycle:

| Model | Total round-trip |
|---|---|
| Claude Haiku | 600–1,600 ms |
| Claude Sonnet | 1,100–3,100 ms |
| Sonnet + vision | 2,000–5,000 ms |

An FPS game requires **< 16ms** frame-level reactions and **< 100ms** aim response. A synchronous LLM loop is 40–300× too slow. The LLM **cannot be in the critical path of every frame**.

### Roblox API Surfaces

| Surface | What it controls |
|---|---|
| Roblox Web / Open Cloud API | Platform metadata: users, assets, groups, datastores, messaging |
| Roblox Game Client | In-game world state, character movement, UI interactions |

There is no public game-play API equivalent to Minecraft's Mineflayer. Game-play automation requires either in-Lua scripting (developer access) or screen capture + input simulation. For FPS-speed reactions, structured Lua polling (minimum ~100ms round-trip) is too coarse — **frame-level state requires screen capture (CV pipeline)**.

---

## Decision Drivers

- **FPS-capable reaction time:** Frame-level reactions must be < 16ms. No LLM call can block this path.
- **LLM as strategic brain, not reflex:** LLMs provide high-quality reasoning for goals and tactics; CV/FSM provides speed for frame-level execution.
- **Async decoupling:** Each decision tier runs at its own cadence in a separate async loop — tiers never block each other.
- **Extensibility:** LLM provider (Claude, GPT-4o, Ollama) must be swappable via config with no code changes.
- **TOS compliance scope:** Designed for developer-owned private servers or bot accounts on experiences the developer controls.
- **Linux compatibility:** Development environment is Linux (X11 required for input simulation).
- **Cost-efficiency:** LLM is invoked only at the strategic tier (~0.2fps), not every frame.

---

## Considered Options

### Option A (Rejected): Synchronous Lua + Open Cloud Messaging

Lua polls state every 2s, POSTs to Python, awaits LLM, returns action. Fully synchronous.

**Rejected because:** 600–3000ms latency per action. Fundamentally incompatible with FPS games. Yields < 2 actions/second at best.

---

### Option B (Rejected): Screen Capture + Synchronous LLM Per Frame

Feed every screenshot to a vision LLM, await response, execute action.

**Rejected because:** Vision LLM adds 500–1500ms on top of base inference. Unachievable at 60fps. Calling LLM at 60fps would cost thousands of dollars per hour.

---

### Option C (Rejected): Hybrid Structured State + Vision Fallback

Lua structured state as primary, screenshot only for complex decisions. Still synchronous per-tick.

**Rejected because:** While cheaper than Option B, still LLM-blocked per tick. Does not solve the FPS reaction-time problem at any model tier.

---

### Option D ✅ (Selected): 3-Tier Hierarchical Async Agent

Three independent async loops running in parallel, each at a different cadence:

- **Tier 1 — Reactive (CV + FSM, ~60fps):** Pure computer vision. No LLM. Executes the current tactical intent from Tier 2.
- **Tier 2 — Tactical (Fast LLM, ~5fps / 200ms):** Small fast model (Haiku or local qwen2-vl) reads compressed state, updates `TacticalIntent`.
- **Tier 3 — Strategic (Full LLM, ~0.2fps / 5s):** Claude Sonnet with full context + optional screenshot. Sets high-level goals consumed by Tier 2.

Tiers communicate via a **shared in-memory state bus** — no tier ever blocks another.

---

## Decision

**We adopt Option D: 3-Tier Hierarchical Async Agent.**

The LLM is permanently removed from the critical path of frame-level execution. A CV/FSM layer handles all real-time reactions at game speed; the LLM operates as a background strategic and tactical planner, updating its guidance asynchronously.

---

## Architecture Overview

```
╔═══════════════════════════════════════════════════════════════════════════╗
║  TIER 3 — STRATEGIC LAYER                          cadence: ~5s          ║
║  Claude Sonnet / GPT-4o                                                   ║
║  Input:  full GameState + skill library + optional screenshot             ║
║  Output: StrategicGoal { objective, priority, context }                   ║
║  Runs in: asyncio background task                                         ║
╚═══════════════════════════════════╦═══════════════════════════════════════╝
                                    ║ writes StrategicGoal
╔═══════════════════════════════════╩═══════════════════════════════════════╗
║  TIER 2 — TACTICAL LAYER                           cadence: ~200ms       ║
║  Claude Haiku / qwen2-vl:7b (local)                                      ║
║  Input:  CompressedState (health, ammo, enemy count, pos) +              ║
║          StrategicGoal                                                    ║
║  Output: TacticalIntent { fsm_state, aim_target, movement_vector,        ║
║                           item_to_use, sub_goal }                        ║
║  Runs in: asyncio background task                                         ║
╚═══════════════════════════════════╦═══════════════════════════════════════╝
                                    ║ writes TacticalIntent
╔═══════════════════════════════════╩═══════════════════════════════════════╗
║  SHARED STATE BUS (thread-safe in-memory)                                 ║
║  ├── screen_frame: np.ndarray          (written by Tier 1, 60fps)        ║
║  ├── detected_enemies: list[BBox]      (written by Tier 1, 60fps)        ║
║  ├── player_health_pct: float          (written by Tier 1, 60fps)        ║
║  ├── tactical_intent: TacticalIntent   (written by Tier 2, ~5fps)        ║
║  └── strategic_goal: StrategicGoal     (written by Tier 3, ~0.2fps)      ║
╚═══════════════════════════════════╦═══════════════════════════════════════╝
                                    ║ reads TacticalIntent
╔═══════════════════════════════════╩═══════════════════════════════════════╗
║  TIER 1 — REACTIVE LAYER                           cadence: ~16ms (60fps)║
║  OpenCV + YOLOv8 + rule-based FSM                                        ║
║  ├── mss screen capture (~5ms)                                            ║
║  ├── YOLO enemy/object detection (~8–12ms on GPU)                        ║
║  ├── Health/ammo bar CV reads (~1ms, color histogram)                    ║
║  ├── FSM states: ENGAGE / FLEE / NAVIGATE / LOOT / WAIT                 ║
║  └── Input execution via pyautogui / xdotool                            ║
╚═══════════════════════════════════════════════════════════════════════════╝
```

---

## Latency Budget

| Tier | Cadence | Latency Source | Effective Reaction Time |
|---|---|---|---|
| Tier 1 (Reactive) | 60fps | CV pipeline (GPU) | **< 16ms** |
| Tier 2 (Tactical) | ~5fps | Claude Haiku API | **~200–600ms** |
| Tier 2 (Tactical, local) | ~5fps | qwen2-vl:7b GPU | **~200–400ms** |
| Tier 3 (Strategic) | ~0.2fps | Claude Sonnet API | **~1,000–3,000ms** |

Tier 1 is **never blocked by Tier 2 or Tier 3**. If Tier 2 hasn't updated, Tier 1 continues executing the last known `TacticalIntent`. The system degrades gracefully under LLM latency spikes or API outages.

---

## State Source

For FPS-speed operation, the primary state source shifts from Lua polling to screen capture:

| Tier | State Source |
|---|---|
| Tier 1 | `mss` screen capture + OpenCV/YOLO (< 5ms per frame) |
| Tier 2 | Compressed summary derived from Tier 1 CV outputs |
| Tier 3 | Tier 1 CV outputs + optional Lua structured state + optional screenshot |

Lua / Open Cloud is **demoted to an auxiliary channel** used only by Tier 3 for:
- Reading datastore objectives or quest state
- Publishing in-game chat
- Receiving human override commands via Messaging Service

---

## Consequences

### Positive
- Frame-level reactions are CV-speed (< 16ms) — fully compatible with FPS games.
- LLM cost drops dramatically: Tier 3 fires ~720×/hour vs. ~1,800×/hour in the synchronous design.
- Each tier is independently testable: Tier 1 with recorded video, Tier 2 with mocked state JSON, Tier 3 offline.
- Tier 2 can run entirely on local Ollama (zero cost, ~200ms on GPU) with no API dependency.
- Human override is trivial: write directly to `SharedStateBus.strategic_goal` via CLI or HTTP endpoint.

### Negative
- Significantly more complex than a synchronous design: three async loops, shared state synchronization, YOLO training required.
- YOLOv8 must be fine-tuned on Roblox-specific assets — requires collecting labeled training screenshots.
- Screen capture as primary state source is fragile to UI changes and resolution changes.
- Linux requires X11 for `pyautogui`; Roblox via Wine adds setup complexity.

### Neutral
- Skill library (ChromaDB) is retained at Tier 3 — same as initial design.
- LLM provider interface is unchanged; Claude Sonnet for Tier 3, Haiku/Ollama for Tier 2.
- Lua scripts are retained in a reduced scope (auxiliary data + override).

---

## Compliance Notes

| Item | Status |
|---|---|
| Screen capture of own game session | ✅ Acceptable — no API abuse |
| Input simulation on bot account in developer-owned private server | ✅ Acceptable |
| Open Cloud API (auxiliary, API key) | ✅ Allowed — official use |
| Memory reading / DLL injection | ❌ Prohibited — Byfron anti-cheat |
| Automating accounts on public servers you don't own | ❌ TOS §5 violation |
| `.ROBLOSECURITY` cookie scraping | ❌ Avoid — use API keys |

---

## References

- [Roblox Open Cloud API Docs](https://create.roblox.com/docs/cloud/open-cloud)
- [Roblox Messaging Service (Lua)](https://create.roblox.com/docs/reference/engine/classes/MessagingService)
- [YOLOv8 — Ultralytics](https://docs.ultralytics.com/)
- [mss — fast screen capture](https://python-mss.readthedocs.io/)
- [Voyager: LLM-powered Minecraft Agent](https://arxiv.org/abs/2305.16291)
- [Microsoft UFO — Windows GUI Agent](https://github.com/microsoft/UFO)
- [ReAct: Reasoning + Acting in LLMs](https://arxiv.org/abs/2210.03629)
- [Hierarchical RL Survey](https://arxiv.org/abs/2301.09341) — conceptual basis for tier separation
