"""Shared internal records between the trust/storage layer (B) and retrieval/AI (A).

Field names and types follow docs/contracts.md §6 (P6, pending joint approval).
Offsets are zero-based, end-exclusive Python ``str`` indices into the original
signed document text, never UTF-8 byte or UTF-16 unit offsets.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
CitationId = Annotated[str, StringConstraints(pattern=r"^C[1-9][0-9]*$")]
DbId = Annotated[int, Field(gt=0)]
PackVersion = Annotated[int, Field(ge=1, le=1_000_000)]
Offset = Annotated[int, Field(ge=0)]

MAX_SELECTED_CITATIONS = 3


class EvidenceIntegrityError(Exception):
    """Inconsistent joins, offsets or indexed data. Must block release (never a fallback)."""


class _Record(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")


def _check_slice(text: str, start: int, end: int) -> None:
    if end <= start:
        raise ValueError("end_offset must be greater than start_offset")
    if len(text) != end - start:
        raise ValueError("text length must equal end_offset - start_offset")


class Chunk(_Record):
    """Pure chunking output for one signed document. No DB ID until B persists it."""

    chunk_no: Offset
    text: Annotated[str, StringConstraints(min_length=1)]
    start_offset: Offset
    end_offset: Offset

    @model_validator(mode="after")
    def _slice(self) -> Chunk:
        _check_slice(self.text, self.start_offset, self.end_offset)
        return self


class VerifiedDoc(_Record):
    """A current, trust-verified, Cedar-authorized document supplied by B to retrieval."""

    document_id: DbId
    pack_id: DbId
    version: PackVersion
    doc_id: Identifier
    title: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    source_name: Annotated[str, StringConstraints(max_length=200)]
    source_url: Annotated[str, StringConstraints(max_length=500)] | None
    source_section: Annotated[str, StringConstraints(max_length=200)]
    text: Annotated[str, StringConstraints(min_length=1, max_length=12_000)]


class Evidence(_Record):
    """An exact, request-scoped excerpt of a VerifiedDoc, cited as C1..Cn."""

    citation_id: CitationId
    pack_id: DbId
    version: PackVersion
    doc_id: Identifier
    title: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    source_name: Annotated[str, StringConstraints(max_length=200)]
    source_url: Annotated[str, StringConstraints(max_length=500)] | None
    source_section: Annotated[str, StringConstraints(max_length=200)]
    excerpt: Annotated[str, StringConstraints(min_length=1)]
    start_offset: Offset
    end_offset: Offset

    @model_validator(mode="after")
    def _slice(self) -> Evidence:
        _check_slice(self.excerpt, self.start_offset, self.end_offset)
        return self


class AskResult(_Record):
    """Result of ``answer()``; mode rules follow docs/contracts.md §8."""

    mode: Literal["ai", "sources", "no_evidence"]
    answer: str
    citations: list[Evidence]
    model: str | None
    elapsed_ms: Offset

    @model_validator(mode="after")
    def _mode_rules(self) -> AskResult:
        ids = [c.citation_id for c in self.citations]
        if len(ids) != len(set(ids)):
            raise ValueError("citation_id values must be unique")
        if self.mode == "no_evidence":
            if self.answer or self.citations or self.model is not None:
                raise ValueError("no_evidence requires empty answer, no citations and null model")
        elif self.mode == "sources":
            if self.answer or not self.citations:
                raise ValueError("sources requires empty answer and at least one citation")
        else:
            if self.model is None:
                raise ValueError("ai mode requires the actual local model tag")
            if not 1 <= len(self.citations) <= MAX_SELECTED_CITATIONS:
                raise ValueError("ai mode requires 1-3 selected citations")
            if self.answer != "\n\n".join(c.excerpt for c in self.citations):
                raise ValueError("ai answer must be the selected excerpts joined by two LFs")
        return self
