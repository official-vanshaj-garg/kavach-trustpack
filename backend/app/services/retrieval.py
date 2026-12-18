"""Deterministic chunking and read-only retrieval over verified document text."""

import re
import sqlite3

from backend.app.models import Chunk, Evidence, EvidenceIntegrityError, VerifiedDoc


def chunk_text(text: str) -> list[Chunk]:
    """Return exact P7 slices, or an empty list for empty input."""
    chunks: list[Chunk] = []
    start = 0
    while start < len(text):
        end = min(start + 900, len(text))
        if end < len(text):
            # Candidate lengths 451..900 include the delimiter's last character.
            paragraph = text.rfind("\n\n", start + 449, end)
            if paragraph != -1:
                end = paragraph + 2
            else:
                for boundary in range(end, start + 450, -1):
                    # Whitespace is lookahead only, even just beyond the window.
                    if text[boundary - 1] in ".!?" and text[boundary].isspace():
                        end = boundary
                        break

        chunks.append(
            Chunk(
                chunk_no=len(chunks),
                text=text[start:end],
                start_offset=start,
                end_offset=end,
            )
        )
        if end == len(text):
            break
        start = end - 100

    return chunks


_STOPWORDS = frozenset("a an and are is of the to".split())
_SYNONYMS = {"kit": "supplies", "supplies": "kit"}


def _match_expression(query: str) -> str:
    if not isinstance(query, str) or not 1 <= len(query) <= 500 or query.isspace():
        raise ValueError("Expected a nonblank query of 1–500 characters")

    words = re.findall(r"[^\W_]+", " ".join(query.split()).lower())
    terms = dict.fromkeys(word for word in words if word not in _STOPWORDS)
    for word in list(terms):
        if word in _SYNONYMS:
            terms[_SYNONYMS[word]] = None

    return " OR ".join('"' + term.replace('"', '""') + '"' for term in list(terms)[:12])


# Check bindings separately so a broken join cannot masquerade as an empty search.
_DOCUMENT = """
    SELECT p.version, d.doc_id, d.title, d.source_name, d.source_url,
           d.source_section, d.text, col.current_pack_id, col.highest_version
    FROM documents AS d
    JOIN packs AS p ON p.id = d.pack_id
    JOIN collections AS col ON col.publisher_id = p.publisher_id
                           AND col.collection_id = p.collection_id
    JOIN packs AS active ON active.id = col.current_pack_id
                        AND active.publisher_id = col.publisher_id
                        AND active.collection_id = col.collection_id
                        AND active.version = col.highest_version
    WHERE d.id = ? AND d.pack_id = ?
      AND NOT EXISTS (
          SELECT 1 FROM packs AS newer
          WHERE newer.publisher_id = p.publisher_id AND newer.collection_id = p.collection_id
            AND newer.version > col.highest_version
      )
"""

# MATCH alone cannot detect deleted chunks or a term erased from both caches.
_INDEX_ROWS = """
    SELECT c.id, c.chunk_no, c.start_offset, c.end_offset, c.text,
           f.chunk_id, f.title, f.text
    FROM chunks AS c
    LEFT JOIN chunks_fts AS f ON f.rowid = c.id
    WHERE c.document_id = ?
    ORDER BY c.chunk_no
"""

_SEARCH = """
    WITH allowed(document_id, pack_id, version) AS (VALUES {bindings})
    SELECT c.document_id, c.id
    FROM chunks_fts
    JOIN chunks AS c ON c.id = chunks_fts.rowid
    JOIN documents AS d ON d.id = c.document_id
    JOIN packs AS p ON p.id = d.pack_id
    JOIN allowed AS a ON a.document_id = d.id AND a.pack_id = p.id AND a.version = p.version
    JOIN collections AS col ON col.publisher_id = p.publisher_id
                           AND col.collection_id = p.collection_id
                           AND col.current_pack_id = p.id
                           AND col.highest_version = p.version
    WHERE chunks_fts MATCH ?
    ORDER BY bm25(chunks_fts), c.id
    LIMIT 6
"""


def _verified_chunks(conn: sqlite3.Connection, doc: VerifiedDoc) -> dict[int, Chunk]:
    expected = chunk_text(doc.text)
    rows = conn.execute(_INDEX_ROWS, (doc.document_id,)).fetchmany(len(expected) + 1)
    if len(rows) != len(expected):
        raise EvidenceIntegrityError("Unexpected chunk count")
    verified = {}
    for row, chunk in zip(rows, expected):
        key, number, start, end, cached, indexed_id, title, indexed = row
        if (
            indexed_id != key
            or title != doc.title
            or number != chunk.chunk_no
            or (start, end) != (chunk.start_offset, chunk.end_offset)
            or cached != chunk.text
            or indexed != chunk.text
        ):
            raise EvidenceIntegrityError("Indexed evidence mismatch")
        verified[key] = chunk
    return verified


def _current_documents(
    conn: sqlite3.Connection, allowed_documents: list[VerifiedDoc]
) -> dict[int, VerifiedDoc]:
    current: dict[int, VerifiedDoc] = {}
    for doc in allowed_documents:
        row = conn.execute(_DOCUMENT, (doc.document_id, doc.pack_id)).fetchone()
        if row is None:
            raise EvidenceIntegrityError("Missing document binding")
        *metadata, current_pack_id, highest_version = row
        if metadata != [
            doc.version, doc.doc_id, doc.title, doc.source_name,
            doc.source_url, doc.source_section, doc.text,
        ]:
            raise EvidenceIntegrityError("Document binding mismatch")
        if current_pack_id != doc.pack_id:
            continue  # Superseded even if stale FTS rows remain.
        if highest_version != doc.version:
            raise EvidenceIntegrityError("Current version mismatch")
        current[doc.document_id] = doc
    return current


def retrieve(
    conn: sqlite3.Connection,
    query: str,
    allowed_documents: list[VerifiedDoc],
) -> list[Evidence]:
    """Search only the caller's verified, authorized set in its existing snapshot."""
    expression = _match_expression(query)
    if not expression or not allowed_documents:
        return []

    current = _current_documents(conn, allowed_documents)
    if not current:
        return []

    # Check and rank in the same caller-owned snapshot. Use only signed slices
    # from this map when materializing the ranked IDs.
    verified = {key: _verified_chunks(conn, doc) for key, doc in current.items()}
    # Only fixed placeholder groups enter the SQL text. All values are bound.
    bindings = ", ".join(["(?, ?, ?)"] * len(current))
    values = [v for d in current.values() for v in (d.document_id, d.pack_id, d.version)]
    rows = conn.execute(_SEARCH.format(bindings=bindings), [*values, expression])
    hits: list[Evidence] = []
    remaining = 3500
    for document_id, chunk_id in rows:
        try:
            doc = current[document_id]
            chunk = verified[document_id][chunk_id]
        except KeyError as exc:
            raise EvidenceIntegrityError("Unexpected ranked chunk") from exc

        if len(chunk.text) > remaining:
            break
        remaining -= len(chunk.text)
        hits.append(
            Evidence(
                citation_id=f"C{len(hits) + 1}",
                pack_id=doc.pack_id,
                version=doc.version,
                doc_id=doc.doc_id,
                title=doc.title,
                source_name=doc.source_name,
                source_url=doc.source_url,
                source_section=doc.source_section,
                excerpt=chunk.text,
                start_offset=chunk.start_offset,
                end_offset=chunk.end_offset,
            )
        )
    return hits
