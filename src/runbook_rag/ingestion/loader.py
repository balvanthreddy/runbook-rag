"""Document discovery and loading.

Markdown and plain text are first-class because that is what runbooks
actually are. PDF support is optional (``pip install .[pdf]``) since PDF
parsing pulls in a heavier dependency that most deployments don't need.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from pathlib import Path

from runbook_rag.logging import get_logger
from runbook_rag.models import SourceDocument

logger = get_logger(__name__)

SUPPORTED_SUFFIXES = {".md", ".markdown", ".txt", ".pdf"}

_FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_H1_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)


def _checksum(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Extract simple ``key: value`` YAML front matter without a YAML dependency.

    Runbook front matter in practice is flat (title, owner, service, tags);
    nested structures are intentionally unsupported and left in the body.
    """
    match = _FRONT_MATTER_RE.match(text)
    if not match:
        return {}, text
    metadata: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            key, value = key.strip(), value.strip().strip("'\"")
            if key and value:
                metadata[key] = value
    return metadata, text[match.end() :]


def _derive_title(metadata: dict[str, str], body: str, path: Path) -> str:
    if "title" in metadata:
        return metadata["title"]
    h1 = _H1_RE.search(body)
    if h1:
        return h1.group(1).strip()
    return path.stem.replace("-", " ").replace("_", " ").title()


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - exercised only without extra
        raise RuntimeError(
            f"Cannot ingest {path}: PDF support requires `pip install runbook-rag[pdf]`"
        ) from exc
    reader = PdfReader(str(path))
    return "\n\n".join(page.extract_text() or "" for page in reader.pages)


def load_document(path: Path, root: Path) -> SourceDocument:
    """Load a single file into a :class:`SourceDocument`."""
    if path.suffix.lower() == ".pdf":
        body = _read_pdf(path)
        metadata: dict[str, str] = {}
    else:
        raw = path.read_text(encoding="utf-8")
        metadata, body = _parse_front_matter(raw)

    body = body.strip()
    if not body:
        raise ValueError(f"{path} is empty after parsing")

    source_path = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    return SourceDocument(
        source_path=source_path,
        title=_derive_title(metadata, body, path),
        content=body,
        checksum=_checksum(body),
        metadata=metadata,
    )


def discover_documents(root: Path) -> Iterator[SourceDocument]:
    """Walk ``root`` and yield every supported document, skipping failures.

    A single unreadable file must not abort a whole ingestion run; failures
    are logged and counted by the pipeline instead.
    """
    if not root.exists():
        raise FileNotFoundError(f"Document root does not exist: {root}")

    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        try:
            yield load_document(path, root)
        except (ValueError, RuntimeError, UnicodeDecodeError) as exc:
            logger.warning("document_load_failed", path=str(path), error=str(exc))
