"""Synthetic P2/P7 fixtures using a real, isolated SQLite FTS5 index."""

import hashlib
import sqlite3

import pytest

from backend.app.models import Evidence, EvidenceIntegrityError, VerifiedDoc
from backend.app.services.retrieval import _match_expression, chunk_text, retrieve


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE packs (
            id INTEGER PRIMARY KEY, publisher_id TEXT, collection_id TEXT, version INTEGER,
            key_id TEXT, title TEXT, access TEXT, issued_at TEXT, expires_at TEXT,
            payload_digest TEXT, envelope BLOB, imported_at TEXT,
            UNIQUE(publisher_id, collection_id, version)
        );
        CREATE TABLE collections (
            publisher_id TEXT, collection_id TEXT, current_pack_id INTEGER REFERENCES packs,
            highest_version INTEGER, PRIMARY KEY(publisher_id, collection_id)
        );
        CREATE TABLE documents (
            id INTEGER PRIMARY KEY, pack_id INTEGER REFERENCES packs, doc_id TEXT, title TEXT,
            source_name TEXT, source_url TEXT, source_section TEXT, text TEXT, sha256 TEXT,
            UNIQUE(pack_id, doc_id)
        );
        CREATE TABLE chunks (
            id INTEGER PRIMARY KEY, document_id INTEGER REFERENCES documents,
            chunk_no INTEGER, text TEXT, start_offset INTEGER, end_offset INTEGER,
            UNIQUE(document_id, chunk_no)
        );
        CREATE VIRTUAL TABLE chunks_fts USING fts5(chunk_id UNINDEXED, title, text);
    """)
    try:
        yield conn
    finally:
        conn.close()


def add(db, number, text, *, title="Demo", pack=10, version=1, collection="public"):
    db.execute(
        """INSERT OR IGNORE INTO packs VALUES
           (?, 'demo', ?, ?, 'key', 'Guide', ?, '2026-01-01T00:00:00Z',
            '2027-01-01T00:00:00Z', 'digest', X'00', '2026-01-02T00:00:00Z')""",
        (pack, collection, version, collection),
    )
    db.execute(
        """INSERT INTO collections VALUES ('demo', ?, ?, ?)
           ON CONFLICT DO UPDATE SET current_pack_id=excluded.current_pack_id,
                                     highest_version=excluded.highest_version""",
        (collection, pack, version),
    )
    doc = VerifiedDoc(
        document_id=number, pack_id=pack, version=version, doc_id=f"doc-{number}",
        title=title, source_name="Fictional", source_url=None, source_section="Kit", text=text,
    )
    db.execute(
        "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (number, pack, doc.doc_id, title, doc.source_name, None, doc.source_section,
         text, hashlib.sha256(text.encode()).hexdigest()),
    )
    for chunk in chunk_text(text):
        key = 100 * number + chunk.chunk_no
        db.execute(
            "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?)",
            (key, number, chunk.chunk_no, chunk.text, chunk.start_offset, chunk.end_offset),
        )
        db.execute(
            "INSERT INTO chunks_fts(rowid, chunk_id, title, text) VALUES (?, ?, ?, ?)",
            (key, key, title, chunk.text),
        )
    return doc


@pytest.mark.parametrize("query", ["", " \n\t\u2003", " " * 500 + "x", "雪" * 501, None])
def test_invalid_original_query(db, query):
    with pytest.raises(ValueError):
        retrieve(db, query, [])


@pytest.mark.parametrize(
    "query,expected",
    [
        ("雪", '"雪"'),
        (" " * 499 + "X", '"x"'),
        ("KIT,\n雪_Été  kit\t42", '"kit" OR "雪" OR "été" OR "42" OR "supplies"'),
        ("supplies cold", '"supplies" OR "cold" OR "kit"'),
        ("Kit supplies kit", '"kit" OR "supplies"'),
        ("a an and are is of THE to in for", '"in" OR "for"'),
        ('"OR" NOT * NEAR(kit) -title:x', '"or" OR "not" OR "near" OR "kit" OR "title" OR "x" OR "supplies"'),
    ],
)
def test_query_contract(query, expected):
    assert _match_expression(query) == expected


def test_original_terms_take_priority_at_cap():
    terms = ["kit", *map(str, range(12))]
    assert _match_expression(" ".join(terms)) == " OR ".join(f'"{t}"' for t in terms[:12])


@pytest.mark.parametrize("query", ["the AND a", "___!🙂", "kit"])
def test_no_terms_or_no_allowed_docs_never_queries_sqlite(db, query):
    doc = add(db, 1, "kit")
    statements = []
    db.set_trace_callback(statements.append)
    assert retrieve(db, query, [] if query == "kit" else [doc]) == []
    assert statements == []


def test_exact_verified_unicode_offsets_and_synonym(db):
    db.row_factory = sqlite3.Row
    doc = add(db, 1, "🙂" * 900 + " Supplies e\u0301\n")
    assert retrieve(db, "kit", [doc]) == [
        Evidence(
            citation_id="C1", pack_id=10, version=1, doc_id="doc-1", title="Demo",
            source_name="Fictional", source_url=None, source_section="Kit",
            excerpt="🙂" * 100 + " Supplies e\u0301\n", start_offset=800, end_offset=913,
        )
    ]
    assert retrieve(db, "missing", [doc]) == []


def test_filter_precedes_limit_and_excludes_restricted_canary(db):
    public = add(db, 1, "winter " + "coat " * 50)
    for n in range(2, 10):
        add(db, n, "winter winter secretcanary", title="HiddenTitle",
            pack=20, collection="reviewer")
    assert retrieve(db, "secretcanary OR HiddenTitle", [public]) == []
    hits = retrieve(db, "winter", [public])
    assert [h.doc_id for h in hits] == ["doc-1"]
    assert "secretcanary" not in repr(hits) and "HiddenTitle" not in repr(hits)


def test_fts_and_sql_syntax_cannot_expand_prefix_or_run_statements(db):
    doc = add(db, 1, "wintercoat")
    for query in ['winter*', 'title:"winter" OR (', "x'); DROP TABLE chunks; --", 'NEAR(^foo)']:
        assert retrieve(db, query, [doc]) == []
    assert retrieve(db, "wintercoat", [doc])[0].excerpt == doc.text


def test_rank_then_chunk_id_with_six_hit_limit(db):
    docs = [add(db, n, "snow coat") for n in range(8, 0, -1)]
    docs.append(add(db, 9, "snow snow"))
    hits = retrieve(db, "snow", docs)
    assert hits == retrieve(db, "snow", list(reversed(docs)))
    assert [h.doc_id for h in hits] == [f"doc-{n}" for n in (9, 1, 2, 3, 4, 5)]
    assert [h.citation_id for h in hits] == [f"C{n}" for n in range(1, 7)]


@pytest.mark.parametrize("fourth,count", [(800, 4), (801, 3)])
def test_budget_stops_before_first_overflow_even_if_later_hit_fits(db, fourth, count):
    # Equal token counts and term frequencies force the chunk ID tie-break.
    sizes = [900, 900, 900, fourth, 50]
    docs = [add(db, n, "snow " + "雪" * (size - 5)) for n, size in enumerate(sizes, 1)]
    hits = retrieve(db, "snow", docs)
    assert [len(h.excerpt) for h in hits] == sizes[:count]


def test_stale_rows_excluded_even_when_supplied(db):
    old = add(db, 1, "winter old")
    current = add(db, 2, "winter new", pack=11, version=2)
    assert retrieve(db, "winter", [old]) == []
    assert [hit.excerpt for hit in retrieve(db, "winter", [old, current])] == ["winter new"]


@pytest.mark.parametrize("mutation", [
    "UPDATE chunks SET text='winter tampered'",
    "UPDATE chunks SET chunk_no=-1",
    "UPDATE chunks SET chunk_no=1",
    "UPDATE chunks SET start_offset=1",
    "UPDATE chunks SET end_offset=42",
    "UPDATE chunks_fts SET text='winter tampered'",
    "UPDATE chunks_fts SET text='removed term'",
    "UPDATE chunks_fts SET title='different'",
    "UPDATE chunks_fts SET chunk_id=101",
    "UPDATE chunks_fts SET rowid=101",
    "DELETE FROM chunks_fts",
    "UPDATE documents SET doc_id='changed'",
    "UPDATE documents SET title='changed'",
    "UPDATE documents SET source_name='changed'",
    "UPDATE documents SET source_url='https://example.org'",
    "UPDATE documents SET source_section='changed'",
    "UPDATE documents SET text='winter changed'",
    "UPDATE packs SET version=2",
    "UPDATE collections SET highest_version=2",
])
def test_corruption_aborts_without_changing_transaction(db, mutation):
    doc = add(db, 1, "winter")
    db.execute(mutation)
    with pytest.raises(EvidenceIntegrityError):
        retrieve(db, "winter", [doc])
    assert db.in_transaction


@pytest.mark.parametrize("change", [
    {"pack_id": 11}, {"document_id": 2}, {"version": 2}, {"text": "winter altered"},
])
def test_wrong_verified_binding(db, change):
    doc = add(db, 1, "winter")
    with pytest.raises(EvidenceIntegrityError):
        retrieve(db, "winter", [doc.model_copy(update=change)])


def test_same_pack_document_filter_and_request_scoped_ids(db):
    first = add(db, 1, "winter")
    second = add(db, 2, "winter")
    for doc in [first, second]:
        hits = retrieve(db, "winter", [doc])
        assert [(hit.doc_id, hit.citation_id) for hit in hits] == [(doc.doc_id, "C1")]


def test_matching_caches_cannot_override_verified_slice(db):
    doc = add(db, 1, "winter coat")
    db.execute("UPDATE chunks SET text='winter boot'")
    db.execute("UPDATE chunks_fts SET text='winter boot'")
    with pytest.raises(EvidenceIntegrityError):
        retrieve(db, "winter", [doc])


@pytest.mark.parametrize("mutation", [
    "DELETE FROM chunks WHERE chunk_no=1",
    "UPDATE chunks SET start_offset=801 WHERE chunk_no=1",
    """UPDATE chunks SET text='removed' WHERE chunk_no=1;
       UPDATE chunks_fts SET text='removed' WHERE rowid=101""",
])
def test_corrupt_nonmatching_chunk_cannot_hide_evidence(db, mutation):
    doc = add(db, 1, "x" * 900 + " winter")
    db.executescript(mutation)
    with pytest.raises(EvidenceIntegrityError):
        retrieve(db, "absent", [doc])
    with pytest.raises(EvidenceIntegrityError):
        retrieve(db, "winter", [doc])


def test_collection_pointer_must_resolve_to_same_identity(db):
    doc = add(db, 1, "winter")
    add(db, 2, "winter", pack=20, collection="reviewer")
    db.execute("UPDATE collections SET current_pack_id=20 WHERE collection_id='public'")
    with pytest.raises(EvidenceIntegrityError):
        retrieve(db, "winter", [doc])


def test_pointer_and_high_water_cannot_ignore_newer_retained_version(db):
    old = add(db, 1, "winter old")
    add(db, 2, "winter new", pack=11, version=2)
    db.execute("UPDATE collections SET current_pack_id=10, highest_version=1")
    with pytest.raises(EvidenceIntegrityError):
        retrieve(db, "winter", [old])


def test_multiple_current_collections_and_title_only_match(db):
    first = add(db, 1, "winter")
    second = add(db, 2, "coat", title="Winter", pack=20, collection="reviewer")
    hits = retrieve(db, "winter", [first, second])
    assert {(hit.pack_id, hit.excerpt) for hit in hits} == {(10, "winter"), (20, "coat")}


def test_corruption_outside_allowed_set_is_not_examined(db):
    doc = add(db, 1, "winter")
    add(db, 2, "winter hidden", pack=20, collection="reviewer")
    db.execute("UPDATE chunks_fts SET title='wrong' WHERE rowid=200")
    assert [h.doc_id for h in retrieve(db, "winter", [doc])] == [doc.doc_id]


def test_read_only_borrowed_connection_and_database_errors(db):
    doc = add(db, 1, "winter")
    db.execute("PRAGMA query_only = ON")
    before = db.total_changes
    assert db.in_transaction
    assert retrieve(db, "winter", [doc, doc])[0].citation_id == "C1"
    assert db.total_changes == before and db.in_transaction
    db.rollback()
    assert db.execute("SELECT count(*) FROM documents").fetchone() == (0,)
    db.close()
    with pytest.raises(sqlite3.ProgrammingError):
        retrieve(db, "winter", [doc])
