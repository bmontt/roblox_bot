# Tech Stack Reference

**Project:** Roblox LLM Bot  
**Last Updated:** 2026-05-05  
**Architecture:** 3-Tier Hierarchical Async Agent

---

## Python Dependencies

### Tier 1 — Reactive (CV Pipeline)
| Package | Version | Purpose |
|---|---|---|
| `mss` | `^9.0` | Fast cross-platform screen capture (~5ms/frame) |
| `ultralytics` | `^8.3` | YOLOv8 inference (enemy/item detection, ~8–12ms GPU) |
| `opencv-python` | `^4.10` | HUD element reads (health bar, ammo via color/OCR) |
| `pytesseract` | `^0.3` | OCR for ammo counter text |
| `pyautogui` | `^0.9` | Keyboard/mouse input simulation (X11 required on Linux) |
| `numpy` | `^2.0` | Frame array manipulation |
| `Pillow` | `^11.0` | Image encoding for vision LLM calls |

### Tier 2 — Tactical (Fast LLM)
| Package | Version | Purpose |
|---|---|---|
| `anthropic` | `^0.40` | Claude Haiku — primary tactical model |
| `ollama` | `^0.4` | Local qwen2-vl:7b — zero-cost alternative |

### Tier 3 — Strategic (Full LLM)
| Package | Version | Purpose |
|---|---|---|
| `anthropic` | `^0.40` | Claude Sonnet — strategic reasoning + vision |
| `openai` | `^1.60` | GPT-4o — alternative provider |
| `chromadb` | `^0.6` | Local vector DB for skill library |

### Infrastructure
| Package | Version | Purpose |
|---|---|---|
| `fastapi` | `^0.115` | Human override + metrics HTTP endpoints |
| `uvicorn[standard]` | `^0.34` | ASGI server |
| `httpx` | `^0.27` | Async HTTP client for Roblox Open Cloud API |
| `pydantic` | `^2.0` | Data models and settings validation |
| `python-dotenv` | `^1.0` | Load `.env` configuration |
| `structlog` | `^24.0` | Structured JSON logging |

### Development & Testing
| Package | Version | Purpose |
|---|---|---|
| `pytest` | `^8.0` | Test runner |
| `pytest-asyncio` | `^0.23` | Async test support |
| `ruff` | `^0.9` | Linter + formatter |
| `mypy` | `^1.13` | Type checking |

---

## Python Version

**Minimum:** Python 3.11  
**Recommended:** Python 3.12+

---

## Lua / Roblox APIs (Auxiliary — Tier 3 only)

| API | Used For |
|---|---|
| `HttpService:PostAsync` | POST datastore objectives to Python `/aux-state` endpoint |
| `MessagingService:SubscribeAsync` | Receive human override commands |
| `DataStoreService` | Read quest/objective state |

---

## External Services

| Service | Auth | Purpose |
|---|---|---|
| Roblox Open Cloud API | API Key (`x-api-key`) | Publish human override commands to live game |
| Anthropic API | `ANTHROPIC_API_KEY` | Haiku (Tier 2) + Sonnet (Tier 3) |
| OpenAI API | `OPENAI_API_KEY` | GPT-4o alternative for Tier 3 |
| Ollama (local) | None (localhost) | qwen2-vl:7b for zero-cost Tier 2 |

---

## Development Environment

### GPU Requirements
| Use | Minimum VRAM |
|---|---|
| YOLOv8n inference (Tier 1) | 2 GB |
| Ollama qwen2-vl:7b (Tier 2) | 6 GB |
| Both simultaneously | 8 GB |

Without a GPU, YOLOv8n falls back to CPU (~80–150ms) — Tier 1 drops from 60fps to ~7fps. A discrete GPU is effectively required for FPS-capable operation.

### OS Note (Linux)
- Screen capture (`mss`) works on X11 and Wayland (via XWayland)
- `pyautogui` requires X11: `pip install python3-xlib`; set `GDK_BACKEND=x11` on GNOME Wayland
- Roblox on Linux runs via Wine (Lutris) — confirm input simulation targets the Wine window correctly using `xdotool`

### Local Model Setup (Ollama)
```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2-vl:7b    # ~5GB, best for UI/game tasks
ollama pull llava:13b       # ~8GB, alternative
```

### YOLO Training Setup
```bash
pip install ultralytics roboflow
# Roboflow CLI for dataset export
pip install roboflow
```

---

## LLM Provider Comparison

| Model | Tier | Vision | JSON-mode | Latency | Cost/1M in+out tokens |
|---|---|---|---|---|---|
| `claude-haiku-3-5` | 2 (Tactical) | ✅ | ✅ | ~200–500ms | ~$1.50 |
| `claude-sonnet-4-5` | 3 (Strategic) | ✅ | ✅ | ~1,000–3,000ms | ~$18 |
| `gpt-4o` | 3 (Strategic) | ✅ | ✅ | ~800–2,000ms | ~$20 |
| `gpt-4o-mini` | 2 or 3 | ✅ | ✅ | ~300–700ms | ~$0.75 |
| `qwen2-vl:7b` (local) | 2 (Tactical) | ✅ | Limited | ~200–400ms (GPU) | Free |

---

## Cost Estimation (3-Tier Architecture)

### Tier 2 (Claude Haiku, ~5fps = 18,000 calls/hour)
- Input: ~200 tokens/call × 18,000 = 3.6M tokens/hr → ~$0.90/hr
- Output: ~100 tokens/call × 18,000 = 1.8M tokens/hr → ~$0.45/hr
- **Tier 2 total: ~$1.35/hr**

### Tier 3 (Claude Sonnet, ~0.2fps = 720 calls/hour)
- Input: ~1,000 tokens/call × 720 = 720K tokens/hr → ~$2.16/hr
- Output: ~200 tokens/call × 720 = 144K tokens/hr → ~$2.16/hr
- Vision (50% of calls): ~$0.50/hr
- **Tier 3 total: ~$4.82/hr**

### **Total estimated: ~$6.17/hr**

### Cost reduction options
| Option | Savings |
|---|---|
| Use Ollama for Tier 2 | Save ~$1.35/hr (Tier 2 free) |
| Use `gpt-4o-mini` for Tier 3 | Save ~$4.40/hr vs Sonnet |
| Disable vision | Save ~$0.50/hr |
| **Ollama Tier 2 + gpt-4o-mini Tier 3** | **~$0.32/hr total** |

---

## Python Dependencies

### Core Bot Server
| Package | Version | Purpose |
|---|---|---|
| `fastapi` | `^0.115` | REST API server receiving state from Lua |
| `uvicorn[standard]` | `^0.34` | ASGI server for FastAPI |
| `pydantic` | `^2.0` | Data validation for GameState / BotAction models |
| `httpx` | `^0.27` | Async HTTP client for Open Cloud API calls |
| `python-dotenv` | `^1.0` | Load `.env` configuration |
| `structlog` | `^24.0` | Structured JSON logging |

### LLM Providers
| Package | Version | Purpose |
|---|---|---|
| `anthropic` | `^0.40` | Claude claude-sonnet-4-5 / Haiku — primary provider |
| `openai` | `^1.60` | GPT-4o — alternative provider |
| `ollama` | `^0.4` | Local model inference (llava, qwen2-vl) — offline/low-cost |

### Vision (Optional)
| Package | Version | Purpose |
|---|---|---|
| `mss` | `^9.0` | Fast cross-platform screen capture |
| `Pillow` | `^11.0` | Image manipulation and base64 encoding |
| `opencv-python` | `^4.10` | Template matching, health-bar detection |

### Memory / Skill Library
| Package | Version | Purpose |
|---|---|---|
| `chromadb` | `^0.6` | Local vector DB for skill storage and retrieval |

### Development
| Package | Version | Purpose |
|---|---|---|
| `pytest` | `^8.0` | Testing |
| `pytest-asyncio` | `^0.23` | Async test support |
| `ruff` | `^0.9` | Linter + formatter |
| `mypy` | `^1.13` | Type checking |

---

## Python Version

**Minimum:** Python 3.11  
**Recommended:** Python 3.12+

Reason: `asyncio.TaskGroup`, improved `tomllib`, faster startup.

---

## Lua / Roblox APIs

| API | Used For |
|---|---|
| `HttpService:RequestAsync` | POST game state to Python bot server |
| `HttpService:JSONEncode` / `JSONDecode` | Serialize/deserialize state and actions |
| `MessagingService:SubscribeAsync` | Receive action commands from Open Cloud |
| `Players:GetPlayers` | Enumerate connected players |
| `Workspace:FindPartsInRegion3` | Detect nearby objects |
| `Humanoid:MoveTo` | Execute move actions |
| `Humanoid.Jump` | Execute jump actions |
| `ProximityPrompt` | Trigger interactions |
| `task.wait` | Non-blocking delays in Lua |

---

## External Services

| Service | Auth Method | Purpose |
|---|---|---|
| Roblox Open Cloud API | API Key (`x-api-key` header) | Publish action messages to live game servers |
| Anthropic API | `ANTHROPIC_API_KEY` | Claude LLM inference |
| OpenAI API | `OPENAI_API_KEY` | GPT-4o inference (alternative) |
| Ollama (local) | None (localhost) | Local model inference — no cost, privacy |

---

## Development Environment

### OS Note (Linux)
- Roblox does not officially support Linux. For testing the screen-capture path, the game must run via **Wine / Lutris**.
- Screen capture with `mss` requires an **X11** session (not Wayland). Use `XWayland` or set `GDK_BACKEND=x11` if on GNOME/Wayland.
- Input simulation via `pyautogui` on Linux requires `python3-xlib`: `pip install python3-xlib`

### Recommended Local Model Setup (Ollama)
```bash
# Install Ollama
curl -fsSL https://ollama.com/install.sh | sh

# Pull vision-capable models
ollama pull qwen2-vl:7b       # Best for UI tasks, ~5GB
ollama pull llava:13b          # Alternative, ~8GB
```

### ngrok for Development (Lua → Python server)
Roblox's `HttpService` requires HTTPS. During development, use ngrok to expose your local FastAPI server:
```bash
ngrok http 8000
# Copy the https:// URL into LuaAgentScript.lua as BOT_SERVER_URL
```

---

## LLM Provider Comparison

| Model | Vision | Tool Use | Speed | Cost/1M tokens | Notes |
|---|---|---|---|---|---|
| `claude-sonnet-4-5` | ✅ | ✅ | Medium | ~$3 in / $15 out | Best reasoning + vision |
| `claude-haiku-3-5` | ✅ | ✅ | Fast | ~$0.25 in / $1.25 out | Good for rapid cycles |
| `gpt-4o` | ✅ | ✅ | Medium | ~$5 in / $15 out | Strong alternative |
| `gpt-4o-mini` | ✅ | ✅ | Fast | ~$0.15 in / $0.60 out | Budget option |
| `qwen2-vl:7b` (local) | ✅ | Limited | Fast | Free | Weaker reasoning |
| `llava:13b` (local) | ✅ | ❌ | Slow | Free | No tool use, parse manually |

**Recommendation:** Use `claude-haiku-3-5` for routine game loop decisions (cheap, fast), escalate to `claude-sonnet-4-5` for complex planning or vision analysis.

---

## Cost Estimation

Assuming a 2-second poll interval and using `claude-haiku-3-5`:

| Item | Estimate |
|---|---|
| State text per decision | ~500 tokens |
| Action response per decision | ~100 tokens |
| Decisions per hour | 1800 |
| Input tokens/hour | 900,000 |
| Output tokens/hour | 180,000 |
| Cost/hour (Haiku) | ~$0.23 + $0.23 = **~$0.46/hr** |
| Vision calls (10% of decisions) | +~$0.05/hr |
| **Total estimated cost** | **~$0.50–$1.00/hr** |

Switch to Ollama for cost-free operation with locally hosted models.
