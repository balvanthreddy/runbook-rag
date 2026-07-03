from __future__ import annotations

from runbook_rag.generation.answerer import NO_ANSWER_TEXT, Answerer
from runbook_rag.generation.llm import FakeLLM
from runbook_rag.models import SearchResult


def _result(chunk_id: str, source: str) -> SearchResult:
    return SearchResult(
        chunk_id=chunk_id,
        document_id=f"doc-{chunk_id}",
        source_path=source,
        title=source.rsplit("/", 1)[-1],
        heading_path="Section",
        content="Some runbook content.",
        chunk_index=0,
        score=0.5,
    )


RESULTS = [_result("c1", "k8s/pods.md"), _result("c2", "db/failover.md")]


async def test_no_results_refuses_without_calling_llm() -> None:
    llm = FakeLLM()
    answer = await Answerer(llm).answer("anything?", [])
    assert answer.text == NO_ANSWER_TEXT
    assert not answer.grounded
    assert llm.calls == []


async def test_valid_citations_are_mapped_to_sources() -> None:
    llm = FakeLLM(canned="Restart the pod [1], then verify replication [2].")
    answer = await Answerer(llm).answer("what do I do?", RESULTS)
    assert answer.grounded
    assert [c.marker for c in answer.citations] == [1, 2]
    assert answer.citations[0].source_path == "k8s/pods.md"
    assert answer.citations[1].source_path == "db/failover.md"


async def test_invalid_markers_are_stripped() -> None:
    llm = FakeLLM(canned="Do the thing [1]. Also see [9].")
    answer = await Answerer(llm).answer("question?", RESULTS)
    assert "[9]" not in answer.text
    assert "[1]" in answer.text
    assert [c.marker for c in answer.citations] == [1]


async def test_answer_without_citations_is_ungrounded() -> None:
    llm = FakeLLM(canned="Just restart everything, it'll be fine.")
    answer = await Answerer(llm).answer("question?", RESULTS)
    assert not answer.grounded
    assert answer.citations == ()


async def test_refusal_with_stray_citation_is_ungrounded() -> None:
    llm = FakeLLM(canned=f"{NO_ANSWER_TEXT} [1]")
    answer = await Answerer(llm).answer("question?", RESULTS)
    assert not answer.grounded


async def test_duplicate_markers_yield_one_citation() -> None:
    llm = FakeLLM(canned="Step one [1]. Step two [1]. Step three [1].")
    answer = await Answerer(llm).answer("question?", RESULTS)
    assert [c.marker for c in answer.citations] == [1]
