"""Structure-aware markdown chunking.

Naive fixed-window chunking splits mid-procedure and loses the section
context that makes a runbook step meaningful. This chunker instead:

1. splits the document at heading boundaries, tracking the full heading
   path (``"Postgres Failover > Verification"``) for every section;
2. packs sibling content into chunks up to ``max_chars``;
3. splits oversized sections at paragraph boundaries with a sliding
   overlap so a step and its precondition stay retrievable together;
4. never splits inside a fenced code block — a half command is worse
   than no command.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from runbook_rag.models import Chunk

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^(```|~~~)")


@dataclass
class _Section:
    heading_path: str
    lines: list[str]

    @property
    def text(self) -> str:
        return "\n".join(self.lines).strip()


def _split_sections(text: str) -> list[_Section]:
    """Split markdown into sections keyed by their heading path."""
    sections: list[_Section] = [_Section(heading_path="", lines=[])]
    stack: list[tuple[int, str]] = []  # (level, title)
    in_fence = False

    for line in text.splitlines():
        if _FENCE_RE.match(line.strip()):
            in_fence = not in_fence
        heading = None if in_fence else _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            path = " > ".join(t for _, t in stack)
            sections.append(_Section(heading_path=path, lines=[line]))
        else:
            sections[-1].lines.append(line)

    return [s for s in sections if s.text]


def _split_paragraphs(text: str) -> list[str]:
    """Split on blank lines, keeping fenced code blocks intact."""
    paragraphs: list[str] = []
    current: list[str] = []
    in_fence = False

    for line in text.splitlines():
        if _FENCE_RE.match(line.strip()):
            in_fence = not in_fence
        if not line.strip() and not in_fence:
            if current:
                paragraphs.append("\n".join(current))
                current = []
        else:
            current.append(line)
    if current:
        paragraphs.append("\n".join(current))
    return paragraphs


def _pack(paragraphs: list[str], max_chars: int, overlap_chars: int) -> list[str]:
    """Greedily pack paragraphs into windows of at most ``max_chars``.

    When a window closes, the tail of the previous window is carried into
    the next one as overlap so retrieval doesn't miss content that straddles
    a boundary. A single paragraph larger than ``max_chars`` (huge log dump,
    long table) is hard-split as a last resort.
    """
    windows: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        if current.strip():
            windows.append(current.strip())
        current = ""

    for para in paragraphs:
        if len(para) > max_chars:
            flush()
            if _FENCE_RE.match(para.lstrip()):
                # A fenced block larger than the window is emitted whole:
                # exceeding max_chars is a lesser evil than a truncated command.
                windows.append(para)
            else:
                for start in range(0, len(para), max_chars - overlap_chars):
                    windows.append(para[start : start + max_chars])
            continue
        if current and len(current) + len(para) + 2 > max_chars:
            tail = current[-overlap_chars:] if overlap_chars else ""
            flush()
            current = tail + "\n\n" if tail else ""
        current += para + "\n\n"
    flush()
    return windows


def chunk_document(text: str, max_chars: int = 1600, overlap_chars: int = 200) -> list[Chunk]:
    """Chunk a markdown document into retrieval units with heading context."""
    if max_chars <= overlap_chars:
        raise ValueError("max_chars must be greater than overlap_chars")

    chunks: list[Chunk] = []
    for section in _split_sections(text):
        for window in _pack(_split_paragraphs(section.text), max_chars, overlap_chars):
            chunks.append(
                Chunk(
                    content=window,
                    chunk_index=len(chunks),
                    heading_path=section.heading_path,
                )
            )
    return chunks
