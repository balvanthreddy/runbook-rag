from __future__ import annotations

import pytest

from runbook_rag.ingestion.chunker import chunk_document

DOC = """\
# Postgres Failover

Intro paragraph about failover.

## Preconditions

Check replication lag before doing anything.

## Execute

Run the failover command.

```bash
aws rds reboot-db-instance --force-failover
```

## Verification

Confirm the new primary is healthy.
"""


def test_heading_paths_are_tracked() -> None:
    chunks = chunk_document(DOC)
    paths = {c.heading_path for c in chunks}
    assert "Postgres Failover" in paths
    assert "Postgres Failover > Preconditions" in paths
    assert "Postgres Failover > Verification" in paths


def test_chunk_indexes_are_sequential() -> None:
    chunks = chunk_document(DOC)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_code_fence_is_never_split() -> None:
    fence = "```bash\n" + "\n".join(f"command --step {i}" for i in range(30)) + "\n```"
    doc = f"# Runbook\n\nIntro.\n\n{fence}\n\nOutro."
    chunks = chunk_document(doc, max_chars=400, overlap_chars=50)
    fenced = [c for c in chunks if "```bash" in c.content]
    assert fenced, "fence should be present in some chunk"
    for chunk in fenced:
        # A fence that was split at a paragraph boundary would open without closing.
        assert chunk.content.count("```") % 2 == 0


def test_headings_inside_fences_are_not_sections() -> None:
    doc = "# Real\n\n```text\n# not a heading\n```\n\nBody."
    chunks = chunk_document(doc)
    assert all("not a heading" not in c.heading_path for c in chunks)


def test_long_sections_split_with_overlap() -> None:
    paragraphs = "\n\n".join(f"Paragraph {i} " + "x" * 120 for i in range(20))
    doc = f"# Big Section\n\n{paragraphs}"
    chunks = chunk_document(doc, max_chars=500, overlap_chars=100)
    assert len(chunks) > 1
    assert all(len(c.content) <= 500 for c in chunks)
    assert all(c.heading_path == "Big Section" for c in chunks)


def test_oversized_single_paragraph_is_hard_split() -> None:
    doc = "# Logs\n\n" + "y" * 5000
    chunks = chunk_document(doc, max_chars=1000, overlap_chars=100)
    assert all(len(c.content) <= 1000 for c in chunks)
    # Overlap means the pieces must jointly cover the whole paragraph.
    assert sum(len(c.content) for c in chunks) >= 5000


def test_invalid_config_rejected() -> None:
    with pytest.raises(ValueError, match="max_chars"):
        chunk_document("# X\n\nbody", max_chars=100, overlap_chars=100)


def test_empty_document_yields_no_chunks() -> None:
    assert chunk_document("") == []
