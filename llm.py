from __future__ import annotations

import json
from typing import AsyncIterator

import httpx


class LLMError(RuntimeError):
    """Ошибка бэкенда: сеть, HTTP-статус или некорректный ответ."""


class LLMClient:
    """Клиент любого OpenAI-совместимого сервера.

    Проверено на формате /v1/chat/completions: Ollama, llama.cpp server,
    LM Studio, vLLM и большинство прокси. Стриминг — SSE.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        timeout: float = 600.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._endpoint = base_url.rstrip("/") + "/chat/completions"
        self._api_key = api_key
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=15.0)
        )

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key and self._api_key.lower() not in {"-", "none", "no-auth"}:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    @staticmethod
    def _payload(
        messages: list[dict[str, str]],
        model: str,
        temperature: float,
        top_p: float,
        max_tokens: int,
        stream: bool,
    ) -> dict:
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "top_p": top_p,
            "stream": stream,
        }
        if max_tokens > 0:
            payload["max_tokens"] = max_tokens
        return payload

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        temperature: float,
        top_p: float,
        max_tokens: int,
    ) -> AsyncIterator[str]:
        payload = self._payload(messages, model, temperature, top_p, max_tokens, True)
        try:
            async with self._client.stream(
                "POST", self._endpoint, json=payload, headers=self._headers()
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", "replace")
                    raise LLMError(
                        f"HTTP {response.status_code} от {self._endpoint}: {body[:300]}"
                    )
                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line or line.startswith(":") or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    choices = obj.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content")
                    if content:
                        yield content
        except httpx.HTTPError as exc:
            raise LLMError(
                f"Нет связи с LLM-бэкендом {self._endpoint}: {exc}"
            ) from exc

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        temperature: float,
        top_p: float,
        max_tokens: int,
    ) -> str:
        payload = self._payload(messages, model, temperature, top_p, max_tokens, False)
        try:
            response = await self._client.post(
                self._endpoint, json=payload, headers=self._headers()
            )
            if response.status_code >= 400:
                raise LLMError(
                    f"HTTP {response.status_code} от {self._endpoint}: {response.text[:300]}"
                )
            data = response.json()
        except httpx.HTTPError as exc:
            raise LLMError(
                f"Нет связи с LLM-бэкендом {self._endpoint}: {exc}"
            ) from exc
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Некорректный ответ бэкенда: {str(data)[:300]}") from exc

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
