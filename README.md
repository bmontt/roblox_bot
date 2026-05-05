# Roblox LLM Bot

An LLM-piloted bot for Roblox FPS experiences using a **3-Tier Hierarchical Async Agent** architecture. Computer vision handles frame-level reactions at 60fps while LLMs provide tactical and strategic intent asynchronously — the LLM is never in the critical frame path.

## Architecture at a Glance

```
┌─────────────────────────────────────────────────────────────┐
│                    SharedStateBus                           │
│          (threading.Lock per field group)                   │
└──────────┬──────────────────┬───────────────────┬──────────┘
           │                  │                   │
    ┌──────▼──────┐    ┌──────▼──────┐    ┌───────▼──────┐
    │   TIER 1    │    │   TIER 2    │    │   TIER 3     │
    │  Reactive   │    │  Tactical   │    │  Strategic   │
    │   60 fps    │    │    5 fps    │    │   0.2 fps    │
    │   <16ms     │    │   ~200ms   │    │    ~5s       │
    │             │    │             │    │              │
    │ mss + YOLO  │    │Claude Haiku │    │Claude Sonnet │
    │ OpenCV/OCR  │◀───│ TacticalIntent│◀──│StrategicGoal│
    │ FSM + Input │    │ (JSON mode) │    │(tool calling)│
    └─────────────┘    └─────────────┘    └──────────────┘
           ▲                                      │ (optional)
           │                              ┌───────▼──────┐
    Roblox window                         │  Lua scripts │
    (Wine/Lutris)                         │ (datastore + │
                                          │  override)   │
                                          └──────────────┘
```

## Documentation

| Document | Description |
|---|---|
| [docs/ADR-001](docs/ADR-001-roblox-llm-bot-architecture.md) | Architecture Decision Record — why 3-tier was chosen over synchronous approaches |
| [docs/LLD-001](docs/LLD-001-low-level-design.md) | Low-Level Design — components, data models, code skeletons, sequence diagrams |
| [docs/TECH-STACK.md](docs/TECH-STACK.md) | Tech stack reference — libraries, versions, LLM comparison, cost estimates |
| [docs/IMPLEMENTATION-ROADMAP.md](docs/IMPLEMENTATION-ROADMAP.md) | Phased 8-week implementation plan |

## Quick Start

> **Note:** Implementation has not started yet. See the roadmap for the plan.

```bash
cp .env.example .env
# Fill in ANTHROPIC_API_KEY, OPENAI_API_KEY (optional),
# ROBLOX_API_KEY, ROBLOX_UNIVERSE_ID (for Tier 3 Lua aux)

pip install -e ".[dev]"

# Optional: start local Ollama model for zero-cost Tier 2
ollama pull qwen2-vl:7b

python -m bot.main
```

## Key Design Decisions

- **CV-first, LLM-async** — screen capture + YOLOv8n drive frame-level execution. LLMs only set intent; they never gate a frame.
- **Three independent loops** — `asyncio.gather` runs Tier 1, 2, and 3 concurrently. A slow LLM call never stalls input execution.
- **Provider-agnostic LLM interface** — swap Haiku ↔ qwen2-vl (local) for Tier 2; Sonnet ↔ GPT-4o for Tier 3 via config.
- **Skill library (ChromaDB)** — successful action sequences stored and retrieved by semantic similarity, reducing Tier 3 reasoning load.
- **Lua demoted to auxiliary** — Lua scripts optionally feed quest objectives and receive human override commands via Messaging Service. Primary state comes from CV.

## ⚠️ TOS Warning

Automating a player account in a Roblox experience **you do not own** violates the Roblox Terms of Service and risks account bans. This project is designed for use in **developer-owned private servers** with a dedicated bot account.
