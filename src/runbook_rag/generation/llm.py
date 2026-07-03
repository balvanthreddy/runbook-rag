"""LLM provider abstraction.

Same pattern as embeddings: the answerer depends on the :class:`LLMClient`
protocol. ``openai_compatible`` covers hosted APIs and self-hosted vLLM;
``bedrock`` uses the AWS credential chain (no API keys in env — the right
default for AWS-native deployments); ``fake`` makes the whole service
runnable offline and deterministic under test.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, Protocol

import httpx

from runbook_rag.config import LLMProvider, Settings
from runbook_rag.logging import get_logger

logger = get_logger(__name__)


class LLMError(RuntimeError):
    """Raised when the LLM backend fails."""


class LLMClient(Protocol):
    async def complete(self, system: str, user: str) -> str:
        """Return the model's text response for a system + user prompt."""
        ...

    async def aclose(self) -> None: ...


class OpenAICompatibleLLM:
    """Client for any /v1/chat/completions-compatible endpoint."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        max_tokens: int,
        temperature: float,
        timeout: float,
    ) -> None:
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout
        )

    async def complete(self, system: str, user: str) -> str:
        body = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "temperature": self._temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        try:
            response = await self._client.post("/chat/completions", json=body)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise LLMError(
                f"LLM backend returned {exc.response.status_code}: {exc.response.text[:500]}"
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM backend unreachable: {exc}") from exc

        payload = response.json()
        try:
            return str(payload["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected LLM response shape: {payload}") from exc

    async def aclose(self) -> None:
        await self._client.aclose()


class BedrockLLM:
    """Amazon Bedrock client via the Converse API.

    boto3 is synchronous, so calls run in a worker thread to keep the event
    loop unblocked. Credentials come from the standard AWS chain (IRSA,
    instance profile, SSO) — never from application configuration.
    """

    def __init__(self, model: str, max_tokens: int, temperature: float) -> None:
        try:
            import boto3
        except ImportError as exc:  # pragma: no cover
            raise LLMError(
                "Bedrock provider requires `pip install runbook-rag[bedrock]`"
            ) from exc
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._client: Any = boto3.client("bedrock-runtime")

    async def complete(self, system: str, user: str) -> str:
        def _invoke() -> str:
            response = self._client.converse(
                modelId=self._model,
                system=[{"text": system}],
                messages=[{"role": "user", "content": [{"text": user}]}],
                inferenceConfig={
                    "maxTokens": self._max_tokens,
                    "temperature": self._temperature,
                },
            )
            parts = response["output"]["message"]["content"]
            return "".join(part.get("text", "") for part in parts)

        try:
            return await asyncio.to_thread(_invoke)
        except Exception as exc:  # boto3 raises many client error types
            raise LLMError(f"Bedrock invocation failed: {exc}") from exc

    async def aclose(self) -> None:  # pragma: no cover - boto3 has no async close
        return None


class FakeLLM:
    """Deterministic stand-in used by tests and offline demos.

    Echoes a short grounded-looking answer that cites the first context
    block, so the citation pipeline is exercised end to end.
    """

    def __init__(self, canned: str | None = None) -> None:
        self._canned = canned
        self.calls: list[tuple[str, str]] = []

    async def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        if self._canned is not None:
            return self._canned
        block_count = len(re.findall(r"^\[(\d+)\]", user, flags=re.MULTILINE))
        if block_count == 0:
            return "I don't know based on the provided documents."
        return "Based on the runbook, follow the documented procedure [1]."

    async def aclose(self) -> None:
        return None


def build_llm(settings: Settings) -> LLMClient:
    if settings.llm_provider is LLMProvider.FAKE:
        return FakeLLM()
    if settings.llm_provider is LLMProvider.BEDROCK:
        return BedrockLLM(
            model=settings.llm_model,
            max_tokens=settings.llm_max_tokens,
            temperature=settings.llm_temperature,
        )
    return OpenAICompatibleLLM(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
        max_tokens=settings.llm_max_tokens,
        temperature=settings.llm_temperature,
        timeout=settings.llm_timeout_seconds,
    )
