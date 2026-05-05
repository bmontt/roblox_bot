from __future__ import annotations

from typing import Optional

import anthropic  # type: ignore[import]

from bot.llm.base import LLMProvider, LLMResponse


class AnthropicProvider(LLMProvider):
    """Claude via the Anthropic API (Haiku for Tier 2, Sonnet for Tier 3)."""

    def __init__(self, model: str) -> None:
        self._model = model
        self._client = anthropic.AsyncAnthropic()

    async def chat(
        self,
        system: str,
        history: list[dict],
        user_message: str,
        tools: list[dict],
        image_b64: Optional[str] = None,
        response_format: Optional[dict] = None,
    ) -> LLMResponse:
        messages = list(history)

        # Build user content block (text + optional image)
        user_content: list[dict] = [{"type": "text", "text": user_message}]
        if image_b64:
            user_content.insert(0, {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": image_b64,
                },
            })
        messages.append({"role": "user", "content": user_content})

        kwargs: dict = {
            "model": self._model,
            "max_tokens": 512,
            "system": system,
            "messages": messages,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = {"type": "auto"}

        response = await self._client.messages.create(**kwargs)

        # Extract tool call if present
        tool_name: Optional[str] = None
        tool_input: Optional[dict] = None
        raw = ""
        for block in response.content:
            if block.type == "tool_use":
                tool_name = block.name
                tool_input = block.input
            elif block.type == "text":
                raw += block.text

        return LLMResponse(
            raw=raw,
            tool_name=tool_name,
            tool_input=tool_input,
            prompt_tokens=response.usage.input_tokens,
            completion_tokens=response.usage.output_tokens,
        )
