from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class LLMResponse:
    raw: str                        # raw text / JSON string from the model
    tool_name: Optional[str]        # set when model invoked a tool
    tool_input: Optional[dict]      # parsed tool arguments
    prompt_tokens: int
    completion_tokens: int


class LLMProvider(ABC):
    """Abstract interface for all LLM backends.

    Implementations: AnthropicProvider, OpenAIProvider, OllamaProvider.
    Swap Tier 2 (Haiku ↔ qwen2-vl) or Tier 3 (Sonnet ↔ GPT-4o) via config
    with no changes to agent code.
    """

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
