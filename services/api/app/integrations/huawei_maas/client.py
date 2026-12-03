"""Huawei Cloud ModelArts Studio (MaaS): OpenAI-compatible chat completions.

From the official MaaS documentation (international site, "OpenAI-compatible API"):
  POST https://api-ap-southeast-1.modelarts-maas.com/openai/v1/chat/completions
  Authorization: Bearer <MaaS API key>   (API keys are region-bound; CN-Hong Kong here)
  Body: {"model", "messages", "max_tokens", "temperature", ...}; response choices[].message.

STATUS: not yet verified against a live MaaS key.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class ChatResult:
    content: str
    model: str
    usage: dict


class MaasClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.api_key = api_key
        self.model = model
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def chat(
        self, messages: list[dict], *, max_tokens: int = 400, temperature: float = 0.3
    ) -> ChatResult:
        resp = self._client.post(
            self.url,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            json={
                "model": self.model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "stream": False,
            },
        )
        resp.raise_for_status()
        body = resp.json()
        content = body["choices"][0]["message"].get("content") or ""
        return ChatResult(
            content=content.strip(),
            model=body.get("model", self.model),
            usage=body.get("usage") or {},
        )
