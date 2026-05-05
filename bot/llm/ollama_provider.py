from __future__ import annotations

from typing import Optional

import httpx  # type: ignore[import]

from bot.llm.base import LLMProvider, LLMResponse


class OllamaProvider(LLMProvider):
    """Local Ollama backend for zero-cost Tier 2 operation.

    Recommended model: qwen2-vl:7b (~6GB VRAM, ~200–400ms on GPU).
    Start with: ollama pull qwen2-vl:7b && ollama serve
    """

    def __init__(self, model: str, base_url: str = "http://localhost:11434") -> None:
        self._model = model
        self._base_url = base_url.rstrip("/")

    async def chat(
        self,
        system: str,
        history: list[dict],
        user_message: str,
        tools: list[dict],
        image_b64: Optional[str] = None,
        response_format: Optional[dict] = None,
    ) -> LLMResponse:
        messages = [{"role": "system", "content": system}, *history]

        content: list[dict] | str
        if image_b64:
            content = [
                {"type": "text", "text": user_message},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
            ]
        else:
            content = user_message
        messages.append({"role": "user", "content": content})

        payload: dict = {"model": self._model, "messages": messages, "stream": False}
        if response_format:
            payload["format"] = response_format.get("type", "json")

        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(f"{self._base_url}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()

        raw: str = data["message"]["content"]
        return LLMResponse(
            raw=raw,
            tool_name=None,
            tool_input=None,
            prompt_tokens=data.get("prompt_eval_count", 0),
            completion_tokens=data.get("eval_count", 0),
        )
