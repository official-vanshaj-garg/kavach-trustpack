"""Unsigned corpus consistency and isolated FTS5 evaluation, without Cedar or Ollama."""

import sqlite3
from contextlib import closing

import pytest

from backend.app.services.retrieval import retrieve
from scripts import benchmark as bench


def test_only_fictional_checklist_changes():
    one = bench.load("content/winter-public-v1.json")
    two = bench.load("content/winter-public-v2.json")
    assert (one["version"], two["version"]) == (1, 2)
    assert one["collection_id"] == two["collection_id"] == "winter-public"
    assert one["access"] == two["access"] == "public"
    old, new = one["documents"], two["documents"]
    assert len(old) == len(new) == 6
    assert old[:-1] == new[:-1]
    assert len({d["doc_id"] for d in old}) == 6
    for doc in old[:-1]:
        assert doc["source_url"].startswith("https://")
        assert "paraphrase" in doc["source_name"] and doc["source_section"]
    assert old[-1]["doc_id"] == new[-1]["doc_id"] == "checklist"
    assert "battery" not in old[-1]["text"]
    assert "one spare torch battery" in new[-1]["text"]
    assert "Government guidance is unchanged" in new[-1]["text"]
    for doc in (old[-1], new[-1]):
        assert doc["text"].startswith("Fictional") and doc["source_url"] is None


def test_synthetic_reader_reviewer_sets():
    restricted = bench.load("content/reviewer-training-v1.json")
    assert restricted["access"] == "reviewer"
    assert restricted["documents"][0]["source_url"] is None
    with closing(sqlite3.connect(":memory:")) as db:
        reader, reviewer = bench.fixture(db)
        assert not any(bench.CANARY in d.text for d in reader)
        assert retrieve(db, bench.CANARY, reader) == []
        results = retrieve(db, bench.CANARY, reviewer)
        assert len(results) == 1 and bench.CANARY in results[0].excerpt


def test_expected_excerpts_are_present_and_extraneous_citations_fail():
    with closing(sqlite3.connect(":memory:")) as db:
        reader, _ = bench.fixture(db)
        cases = bench.load("expected/winter-public-v2.json")
        assert len({case["id"] for case in cases}) == len(cases) == 12
        for case in cases:
            hits = retrieve(db, case["question"], reader)
            if case["expected"]:
                assert hits and bench.correct(hits[:1], case["expected"])
                if len(hits) > 1:
                    assert not bench.correct(hits, case["expected"])
            else:
                assert case["reason"]
                assert bool(hits) == (case["id"] in {"forecast", "inventory"})


def test_default_benchmark_is_offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Network request during source-only evaluation")

    monkeypatch.setattr(bench.httpx, "Client", forbidden)
    results = bench.evaluate()
    assert results["calls"] == 0
    assert results["retrieved"] == results["supported"] == results["top1"] == 8
    assert all(row["model"] is None for row in results["cases"])
    assert {row["mode"] for row in results["cases"]} == {"sources", "no_evidence"}


def test_context_skip_is_not_counted_as_model_call(monkeypatch):
    original = bench.load

    def oversized(relative):
        data = original(relative)
        if relative.startswith("expected/"):
            return data[:1]
        if relative == "content/winter-public-v2.json":
            for doc in data["documents"][:3]:
                doc["text"] = "cold wave " + "雪" * 800
        return data

    monkeypatch.setattr(bench, "load", oversized)
    monkeypatch.setattr(bench, "_loaded", lambda: False)
    monkeypatch.setattr(bench.httpx, "Client", lambda **kw: pytest.fail("Unexpected HTTP"))
    results = bench.evaluate(live=True)
    assert results["cases"][0]["mode"] == "sources"
    assert results["calls"] == results["fallbacks"] == 0
    assert results["context_skips"] == 1
    assert results["cold_ms"] == []
