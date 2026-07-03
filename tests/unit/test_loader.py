from __future__ import annotations

from pathlib import Path

import pytest

from runbook_rag.ingestion.loader import discover_documents, load_document


def _write(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_front_matter_parsed_and_stripped(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "runbook.md",
        "---\ntitle: RDS Failover\nowner: data-platform\n---\n# Heading\n\nBody text.\n",
    )
    doc = load_document(path, tmp_path)
    assert doc.title == "RDS Failover"
    assert doc.metadata["owner"] == "data-platform"
    assert not doc.content.startswith("---")


def test_title_falls_back_to_h1_then_filename(tmp_path: Path) -> None:
    h1 = load_document(_write(tmp_path, "a.md", "# From Heading\n\nText."), tmp_path)
    assert h1.title == "From Heading"

    plain = load_document(_write(tmp_path, "disk-pressure-guide.md", "Just text."), tmp_path)
    assert plain.title == "Disk Pressure Guide"


def test_source_path_is_relative_to_root(tmp_path: Path) -> None:
    path = _write(tmp_path, "kubernetes/pods.md", "# Pods\n\nText.")
    doc = load_document(path, tmp_path)
    assert doc.source_path == "kubernetes/pods.md"


def test_checksum_changes_with_content(tmp_path: Path) -> None:
    doc_a = load_document(_write(tmp_path, "a.md", "# T\n\nversion one"), tmp_path)
    doc_b = load_document(_write(tmp_path, "b.md", "# T\n\nversion two"), tmp_path)
    assert doc_a.checksum != doc_b.checksum


def test_empty_document_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, "empty.md", "---\ntitle: X\n---\n   \n")
    with pytest.raises(ValueError, match="empty"):
        load_document(path, tmp_path)


def test_discovery_skips_unsupported_and_broken_files(tmp_path: Path) -> None:
    _write(tmp_path, "good.md", "# Good\n\nContent.")
    _write(tmp_path, "ignored.png", "binary-ish")
    _write(tmp_path, "empty.md", "")
    docs = list(discover_documents(tmp_path))
    assert [d.source_path for d in docs] == ["good.md"]


def test_discovery_missing_root_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        list(discover_documents(tmp_path / "nope"))
