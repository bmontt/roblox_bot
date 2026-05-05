from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # LLM models
    tactical_model: str = "claude-haiku-3-5"
    strategic_model: str = "claude-sonnet-4-5"
    anthropic_api_key: str = ""
    openai_api_key: str = ""

    # Ollama
    ollama_base_url: str = "http://localhost:11434"
    ollama_tactical_model: str = "qwen2-vl:7b"

    # Vision
    vision_enabled: bool = True

    # YOLO
    yolo_model_path: str = "models/yolov8_roblox.pt"
    yolo_confidence: float = 0.5

    # Screen capture
    monitor_index: int = 1
    target_fps: int = 60

    # Tier cadences
    tactical_interval_s: float = 0.2
    strategic_interval_s: float = 5.0

    # Roblox Open Cloud (optional)
    roblox_api_key: str = ""
    roblox_universe_id: str = ""

    # Memory
    chromadb_dir: str = "./data/skills"

    # Override HTTP API
    bot_token: str = "change-me"
    override_port: int = 8080


settings = Settings()
