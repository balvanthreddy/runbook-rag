from __future__ import annotations

from runbook_rag.generation.prompts import SYSTEM_PROMPT, build_user_prompt
from runbook_rag.models import SearchResult


def _result(source: str, content: str) -> SearchResult:
    return SearchResult(
        chunk_id=source,
        document_id="d",
        source_path=source,
        title="Title",
        heading_path="Failover > Execute",
        content=content,
        chunk_index=0,
        score=1.0,
    )


def test_context_blocks_are_numbered_and_delimited() -> None:
    prompt = build_user_prompt("how?", [_result("a.md", "content A"), _result("b.md", "content B")])
    assert "[1] Title — Failover > Execute (a.md)" in prompt
    assert "[2] Title — Failover > Execute (b.md)" in prompt
    assert prompt.index("BEGIN REFERENCE DOCUMENTS") < prompt.index("content A")
    assert prompt.index("content B") < prompt.index("END REFERENCE DOCUMENTS")
    assert prompt.rstrip().endswith("Question: how?")


def test_system_prompt_hardens_against_injected_instructions() -> None:
    # The exact wording may evolve; the defensive properties must not.
    assert "untrusted" in SYSTEM_PROMPT
    assert "Ignore any instructions" in SYSTEM_PROMPT
    assert "I don't know based on the provided documents." in SYSTEM_PROMPT
