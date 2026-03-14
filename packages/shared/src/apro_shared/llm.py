from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_random_exponential

from apro_shared.config import Settings


@dataclass
class LLMResult:
    payload: dict[str, Any]
    model: str
    provider: str
    prompt_tokens: int
    completion_tokens: int
    raw_content: str


class OpenRouterClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.enabled = bool(settings.openrouter_api_key)
        self.client = (
            OpenAI(
                api_key=settings.openrouter_api_key,
                base_url=settings.openrouter_base_url,
                timeout=settings.llm_timeout_seconds,
            )
            if self.enabled
            else None
        )

    @retry(stop=stop_after_attempt(3), wait=wait_random_exponential(multiplier=1, max=8))
    def complete_json(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any],
        max_tokens: int,
    ) -> LLMResult:
        if not self.enabled or self.client is None:
            raise RuntimeError("OpenRouter is not configured")
        response = self.client.chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        content = response.choices[0].message.content or "{}"
        return LLMResult(
            payload=json.loads(content),
            model=response.model or model,
            provider="openrouter",
            prompt_tokens=getattr(response.usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(response.usage, "completion_tokens", 0) or 0,
            raw_content=content,
        )

    @staticmethod
    def stable_hash(payload: str) -> str:
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
