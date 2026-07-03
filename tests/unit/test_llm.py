from __future__ import annotations

import httpx
import pytest

from runbook_rag.config import LLMProvider, Settings
from runbook_rag.generation.llm import FakeLLM, LLMError, OpenAICompatibleLLM, build_llm


def _mock_llm(handler: httpx.MockTransport) -> OpenAICompatibleLLM:
    llm = OpenAICompatibleLLM(
        base_url="https://llm.test/v1",
        api_key="test-key",
        model="test-model",
        max_tokens=256,
        temperature=0.0,
        timeout=5.0,
    )
    llm._client = httpx.AsyncClient(base_url="https://llm.test/v1", transport=handler)
    return llm


class TestOpenAICompatibleLLM:
    async def test_happy_path_sends_messages_and_params(self) -> None:
        captured: dict[str, object] = {}

        def respond(request: httpx.Request) -> httpx.Response:
            import json

            captured.update(json.loads(request.content))
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "the answer [1]"}}]}
            )

        llm = _mock_llm(httpx.MockTransport(respond))
        result = await llm.complete("system prompt", "user prompt")

        assert result == "the answer [1]"
        assert captured["model"] == "test-model"
        assert captured["max_tokens"] == 256
        assert captured["messages"] == [
            {"role": "system", "content": "system prompt"},
            {"role": "user", "content": "user prompt"},
        ]

    async def test_http_error_wrapped(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, text="upstream exploded")

        llm = _mock_llm(httpx.MockTransport(respond))
        with pytest.raises(LLMError, match="500"):
            await llm.complete("s", "u")

    async def test_malformed_response_wrapped(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"unexpected": "shape"})

        llm = _mock_llm(httpx.MockTransport(respond))
        with pytest.raises(LLMError, match="Unexpected LLM response shape"):
            await llm.complete("s", "u")

    async def test_network_error_wrapped(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        llm = _mock_llm(httpx.MockTransport(respond))
        with pytest.raises(LLMError, match="unreachable"):
            await llm.complete("s", "u")


class TestFakeLLM:
    async def test_cites_first_block_when_context_present(self) -> None:
        response = await FakeLLM().complete(
            "sys", "[1] Doc (a.md)\ncontent\n=== END REFERENCE DOCUMENTS ===\n\nQuestion: q"
        )
        assert "[1]" in response

    async def test_cites_most_relevant_block_not_just_the_first(self) -> None:
        user = (
            "Reference documents:\n"
            "=== BEGIN REFERENCE DOCUMENTS ===\n"
            "[1] Unrelated (a.md)\nRotate the TLS certificate before expiry.\n"
            "\n---\n\n"
            "[2] Failover (b.md)\nForce a failover with reboot-db-instance --force-failover.\n"
            "=== END REFERENCE DOCUMENTS ===\n\n"
            "Question: how do I force a failover of the database instance?"
        )
        response = await FakeLLM().complete("sys", user)
        assert "[2]" in response
        assert "[1]" not in response

    async def test_refuses_without_context(self) -> None:
        response = await FakeLLM().complete("sys", "Question: q")
        assert "don't know" in response

    async def test_records_calls(self) -> None:
        llm = FakeLLM(canned="ok")
        await llm.complete("s1", "u1")
        assert llm.calls == [("s1", "u1")]


def test_build_llm_selects_provider() -> None:
    fake = build_llm(Settings(_env_file=None, llm_provider=LLMProvider.FAKE))
    assert isinstance(fake, FakeLLM)
    openai = build_llm(Settings(_env_file=None, llm_provider=LLMProvider.OPENAI_COMPATIBLE))
    assert isinstance(openai, OpenAICompatibleLLM)
