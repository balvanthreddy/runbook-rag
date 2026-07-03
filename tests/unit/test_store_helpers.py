from __future__ import annotations

from runbook_rag.retrieval.store import build_or_query


def test_terms_are_ored_and_deduped() -> None:
    query = build_or_query("how do I drain a node, drain it safely?")
    assert query == "how OR do OR drain OR node OR it OR safely"


def test_operational_tokens_survive() -> None:
    # Hyphenated flags, dotted names, and case are preserved for tsquery.
    query = build_or_query("run reboot-db-instance --force-failover on prod-app-db")
    assert "reboot-db-instance" in query
    assert "force-failover" in query
    assert "prod-app-db" in query


def test_punctuation_only_input_yields_empty() -> None:
    assert build_or_query("???!!!") == ""
    assert build_or_query("") == ""


def test_no_tsquery_operators_leak_through() -> None:
    # Characters with meaning in websearch syntax must not survive as
    # operators; only word-ish tokens remain.
    query = build_or_query('pods & "nodes" | (etcd) <-> !cluster')
    for forbidden in ["&", '"', "|", "(", ")", "<->", "!"]:
        assert forbidden not in query
