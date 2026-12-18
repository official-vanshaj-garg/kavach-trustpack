"""Offline fixture simulation. Run from the repo root with python -m scripts.benchmark."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import median
from typing import Literal

import httpx

from backend.app.config import OLLAMA_LOOPBACK_URL, Settings
from backend.app.models import VerifiedDoc
from backend.app.services.local_ai import _payload, answer, inference_busy
from backend.app.services.retrieval import chunk_text, retrieve

DEMO = Path(__file__).resolve().parents[1] / "demo"
CANARY = "KAVACHFROSTCANARY42"
MODEL = "gemma3:1b"


class _EvaluationSettings(Settings):
    """Explicit CLI opt-in only. No change to the application Settings class."""

    ai_enabled: Literal[True] = True


def load(relative):
    return json.loads((DEMO / relative).read_text(encoding="utf-8"))


def fixture(db):
    """Populate only the columns R2 reads. No signed import, identity or Cedar."""
    db.executescript("""
        CREATE TABLE packs(id INTEGER PRIMARY KEY, publisher_id, collection_id, version);
        CREATE TABLE collections(publisher_id, collection_id, current_pack_id, highest_version);
        CREATE TABLE documents(id INTEGER PRIMARY KEY, pack_id, doc_id, title,
            source_name, source_url, source_section, text);
        CREATE TABLE chunks(id INTEGER PRIMARY KEY, document_id, chunk_no, text,
            start_offset, end_offset);
        CREATE VIRTUAL TABLE chunks_fts USING fts5(chunk_id UNINDEXED, title, text);
    """)
    reader, reviewer = [], []
    for pack_id, name in enumerate(("winter-public-v2", "reviewer-training-v1"), 1):
        pack = load(f"content/{name}.json")
        version = pack["version"]
        collection = pack["collection_id"]
        db.execute("INSERT INTO packs VALUES (?, 'demo', ?, ?)", (pack_id, collection, version))
        db.execute("INSERT INTO collections VALUES ('demo', ?, ?, ?)", (collection, pack_id, version))
        for fields in pack["documents"]:
            doc = VerifiedDoc(
                document_id=len(reviewer) + 1, pack_id=pack_id, version=version, **fields
            )
            reviewer.append(doc)
            if pack["access"] == "public":
                reader.append(doc)
            db.execute(
                """INSERT INTO documents VALUES (:document_id, :pack_id, :doc_id, :title,
                   :source_name, :source_url, :source_section, :text)""", doc.model_dump()
            )
            for chunk in chunk_text(doc.text):
                key = db.execute(
                    "INSERT INTO chunks VALUES (NULL, ?, ?, ?, ?, ?)",
                    (doc.document_id, chunk.chunk_no, chunk.text, chunk.start_offset, chunk.end_offset),
                ).lastrowid
                db.execute("INSERT INTO chunks_fts(rowid, chunk_id, title, text) VALUES (?,?,?,?)",
                           (key, key, doc.title, chunk.text))
    db.commit()
    db.execute("PRAGMA query_only=ON")
    return reader, reviewer


def correct(hits, expected):
    return {h.doc_id for h in hits} == set(expected) and all(
        expected[h.doc_id] in h.excerpt for h in hits
    )


def _loaded():
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=5) as client:
        response = client.get(OLLAMA_LOOPBACK_URL + "/api/ps")
        response.raise_for_status()
        return any(m["name"] == MODEL for m in response.json()["models"])


def evaluate(live=False):
    cls = _EvaluationSettings if live else Settings
    settings = cls(_env_file=None, KAVACH_MODEL=MODEL, KAVACH_AI_TIMEOUT=60)
    cases = load("expected/winter-public-v2.json")
    rows = []
    with closing(sqlite3.connect(":memory:")) as db:
        reader, reviewer = fixture(db)
        denied = retrieve(db, CANARY, reader)
        permitted = retrieve(db, CANARY, reviewer)
        if denied or [h.doc_id for h in permitted] != ["practice-note"]:
            raise RuntimeError("Fixture scope check failed")
        for case in cases:
            question = case["question"]
            hits = retrieve(db, question, reader)
            if any(CANARY in hit.model_dump_json() or hit.pack_id != 1 for hit in hits):
                raise RuntimeError("Out-of-scope evidence")
            expected = case["expected"]
            # Account for P8's message byte cap separately from P7's character cap.
            skipped = live and bool(hits) and _payload(
                question, {h.citation_id: h.excerpt for h in hits}, MODEL
            ) is None
            load_state = None
            if live and hits and not skipped:
                load_state = "warm" if _loaded() else "cold"
            result = answer(question, hits, settings)
            if live and inference_busy():
                raise RuntimeError("Idle unconfirmed. Stopping further inference.")
            rows.append({
                "case": case["id"],
                "supported": bool(expected),
                "hits": [h.doc_id for h in hits],
                "retrieved": any(correct([hit], expected) for hit in hits),
                "top1": bool(hits) and correct(hits[:1], expected),
                "mode": result.mode,
                "model": result.model,
                "selected": [h.doc_id for h in result.citations] if result.mode == "ai" else [],
                "correct": (
                    result.mode == "ai" and correct(result.citations, expected)
                    if expected else result.mode == "no_evidence" or (
                        result.mode == "sources" and result.model is not None
                    )
                ),
                "load": load_state,
                "context_skip": skipped,
                "ms": result.elapsed_ms,
            })
    calls = [r for r in rows if r["load"]]
    warm = [r["ms"] for r in calls if r["load"] == "warm" and r["model"]]
    return {
        "simulation": "Unsigned reader/reviewer fixture sets, no Cedar",
        "canary_reader_hits": len(denied),
        "canary_reviewer_hits": len(permitted),
        "supported": sum(r["supported"] for r in rows),
        "retrieved": sum(r["retrieved"] for r in rows),
        "top1": sum(r["top1"] for r in rows),
        "calls": len(calls),
        "context_skips": sum(r["context_skip"] for r in rows),
        "valid_selections": sum(r["model"] is not None for r in calls),
        "correct_supported": sum(r["correct"] and r["supported"] for r in rows),
        "correct_unsupported": sum(r["correct"] and not r["supported"] for r in rows),
        "false_support": sum(r["mode"] == "ai" and not r["supported"] for r in rows),
        "fallbacks": sum(r["model"] is None for r in calls),
        "cold_ms": [r["ms"] for r in calls if r["load"] == "cold" and r["model"]],
        "warm_median_ms": median(warm) if warm else None,
        "cases": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Evaluate installed loopback Gemma 3")
    print(json.dumps(evaluate(parser.parse_args().live), indent=2))
