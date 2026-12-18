import pytest
from pydantic import ValidationError

from backend.app.models import AskResult, Chunk, Evidence, VerifiedDoc

SIGNED_TEXT = "Fictional demo: pack a spare battery."


def evidence(cid="C1", start=0, end=len(SIGNED_TEXT), **overrides):
    data = dict(
        citation_id=cid,
        pack_id=7,
        version=2,
        doc_id="kit-01",
        title="Spare battery",
        source_name="Fictional demo",
        source_url=None,
        source_section="Kit",
        excerpt=SIGNED_TEXT[start:end],
        start_offset=start,
        end_offset=end,
    )
    data.update(overrides)
    return Evidence(**data)


def test_contract_wire_example_round_trips():
    # Exact Evidence example from docs/contracts.md §5 search response.
    wire = (
        '{"citation_id":"C1","pack_id":7,"version":2,"doc_id":"kit-01","title":"Spare battery",'
        '"source_name":"Fictional demo","source_url":null,"source_section":"Kit",'
        '"excerpt":"Fictional demo: pack a spare battery.","start_offset":0,"end_offset":37}'
    )
    ev = Evidence.model_validate_json(wire)
    assert ev.excerpt == SIGNED_TEXT[ev.start_offset : ev.end_offset]
    assert Evidence.model_validate_json(ev.model_dump_json()) == ev


def test_offsets_are_python_code_points_not_bytes():
    text = "❄️ layer up"
    chunk = Chunk(chunk_no=0, text=text[0:5], start_offset=0, end_offset=5)
    assert chunk.text == text[chunk.start_offset : chunk.end_offset]
    with pytest.raises(ValidationError):
        Chunk(chunk_no=0, text=text[0:5], start_offset=0, end_offset=len(text[0:5].encode()))


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(chunk_no=0, text="", start_offset=0, end_offset=0),
        dict(chunk_no=-1, text="ab", start_offset=0, end_offset=2),
        dict(chunk_no=0, text="ab", start_offset=2, end_offset=2),
        dict(chunk_no="0", text="ab", start_offset=0, end_offset=2),
        dict(chunk_no=0, text="ab", start_offset=0, end_offset=2, extra=1),
    ],
)
def test_chunk_rejects_invalid(kwargs):
    with pytest.raises(ValidationError):
        Chunk(**kwargs)


def test_records_are_frozen():
    with pytest.raises(ValidationError):
        evidence().excerpt = "changed"


@pytest.mark.parametrize(
    "overrides",
    [
        dict(document_id=0),
        dict(version=True),
        dict(version=1_000_001),
        dict(doc_id="Kit-01"),
        dict(text=""),
    ],
)
def test_verified_doc_rejects_invalid(overrides):
    data = dict(
        document_id=1,
        pack_id=7,
        version=2,
        doc_id="kit-01",
        title="Spare battery",
        source_name="Fictional demo",
        source_url=None,
        source_section="Kit",
        text=SIGNED_TEXT,
    )
    data.update(overrides)
    with pytest.raises(ValidationError):
        VerifiedDoc(**data)


@pytest.mark.parametrize("cid", ["C0", "c1", "1", "C01", "chunk-5"])
def test_evidence_rejects_non_request_scoped_citation_ids(cid):
    with pytest.raises(ValidationError):
        evidence(cid=cid)


def test_ask_result_modes_follow_contract():
    e1, e2 = evidence("C1", 0, 15), evidence("C2", 16, 37)
    AskResult(mode="no_evidence", answer="", citations=[], model=None, elapsed_ms=8)
    AskResult(mode="sources", answer="", citations=[e1, e2], model=None, elapsed_ms=120)
    AskResult(mode="sources", answer="", citations=[e1], model="gemma4:e2b", elapsed_ms=1)
    ok = AskResult(
        mode="ai",
        answer=f"{e2.excerpt}\n\n{e1.excerpt}",
        citations=[e2, e1],
        model="gemma4:e2b",
        elapsed_ms=830,
    )
    assert [c.citation_id for c in ok.citations] == ["C2", "C1"]


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(mode="no_evidence", answer="", citations="E1", model=None),
        dict(mode="no_evidence", answer="", citations=[], model="gemma4:e2b"),
        dict(mode="sources", answer="", citations=[], model=None),
        dict(mode="sources", answer="invented", citations="E1", model=None),
        dict(mode="ai", answer="E1", citations="E1", model=None),
        dict(mode="ai", answer="model prose", citations="E1", model="gemma4:e2b"),
        dict(mode="ai", answer="", citations=[], model="gemma4:e2b"),
        dict(mode="ai", answer="x\n\nx\n\nx\n\nx", citations="4", model="gemma4:e2b"),
        dict(mode="sources", answer="", citations="DUP", model=None),
    ],
)
def test_ask_result_rejects_mode_violations(kwargs):
    e1 = evidence("C1")
    if kwargs["citations"] == "E1":
        kwargs["citations"] = [e1]
    elif kwargs["citations"] == "DUP":
        kwargs["citations"] = [e1, e1]
    elif kwargs["citations"] == "4":
        kwargs["citations"] = [evidence(f"C{i}", 0, 1) for i in range(1, 5)]
    if kwargs["answer"] == "E1":
        kwargs["answer"] = e1.excerpt
    with pytest.raises(ValidationError):
        AskResult(elapsed_ms=0, **kwargs)
