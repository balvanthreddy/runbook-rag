"""Grounded answer generation with post-hoc citation validation.

The prompt asks for citations; this module verifies them. An answer is
``grounded`` only if it carries at least one citation that maps to a real
retrieved chunk. Markers pointing at nonexistent sources are stripped
rather than shipped — a wrong citation is worse than none, because it
teaches operators to distrust the tool.
"""

from __future__ import annotations

import re

from runbook_rag.generation.llm import LLMClient
from runbook_rag.generation.prompts import SYSTEM_PROMPT, build_user_prompt
from runbook_rag.logging import get_logger
from runbook_rag.models import Answer, Citation, SearchResult

logger = get_logger(__name__)

_MARKER_RE = re.compile(r"\[(\d+)\]")
NO_ANSWER_TEXT = "I don't know based on the provided documents."


class Answerer:
    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    async def answer(self, question: str, results: list[SearchResult]) -> Answer:
        if not results:
            return Answer(
                text=NO_ANSWER_TEXT,
                citations=(),
                grounded=False,
                results=(),
            )

        raw = await self._llm.complete(SYSTEM_PROMPT, build_user_prompt(question, results))
        text, citations = self._validate_citations(raw, results)
        grounded = bool(citations) and NO_ANSWER_TEXT not in text

        if not grounded:
            logger.info("ungrounded_answer", question=question, retrieved=len(results))

        return Answer(
            text=text,
            citations=tuple(citations),
            grounded=grounded,
            results=tuple(results),
        )

    @staticmethod
    def _validate_citations(
        text: str, results: list[SearchResult]
    ) -> tuple[str, list[Citation]]:
        """Strip invalid markers and build the citation list for valid ones."""
        valid_markers: set[int] = set()

        def _replace(match: re.Match[str]) -> str:
            marker = int(match.group(1))
            if 1 <= marker <= len(results):
                valid_markers.add(marker)
                return match.group(0)
            return ""

        cleaned = _MARKER_RE.sub(_replace, text).strip()

        citations = [
            Citation(
                marker=marker,
                source_path=results[marker - 1].source_path,
                title=results[marker - 1].title,
                heading_path=results[marker - 1].heading_path,
                score=results[marker - 1].score,
            )
            for marker in sorted(valid_markers)
        ]
        return cleaned, citations
