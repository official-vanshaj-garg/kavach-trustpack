import pytest

from backend.app.models import Chunk
from backend.app.services.retrieval import chunk_text


def test_empty_input():
    assert chunk_text("") == []


@pytest.mark.parametrize(
    "text",
    ["a", " \n\t ", "  Demo! \n", "a" * 899, "a" * 600 + "\n\n" + "b" * 298],
)
def test_complete_suffix_including_whitespace_and_delimiters(text):
    assert chunk_text(text) == [
        Chunk(chunk_no=0, text=text, start_offset=0, end_offset=len(text))
    ]


def test_901_characters_preserve_combining_mark_across_hard_cut():
    text = "🙂" * 899 + "e\u0301"
    assert chunk_text(text) == [
        Chunk(chunk_no=0, text="🙂" * 899 + "e", start_offset=0, end_offset=900),
        Chunk(chunk_no=1, text="🙂" * 99 + "e\u0301", start_offset=800, end_offset=901),
    ]


def test_last_paragraph_beats_later_sentence_and_final_suffix_stays_whole():
    first = "a" * 498 + "\n\n" + "b" * 198 + "\n\n"
    tail = "c" * 99 + "! " + "d" * 299 + "\n\n" + "e" * 98
    assert chunk_text(first + tail) == [
        Chunk(chunk_no=0, text=first, start_offset=0, end_offset=700),
        Chunk(chunk_no=1, text="b" * 98 + "\n\n" + tail, start_offset=600, end_offset=1200),
    ]


@pytest.mark.parametrize("punctuation,space", [(".", " "), ("!", "\t"), ("?", "\n"), (".", "\u2003")])
def test_last_sentence_includes_punctuation_only(punctuation, space):
    first = "a" * 499 + ". " + "b" * 198 + punctuation
    tail = space + "c" * 99 + "?no-space" + "d" * 200
    assert chunk_text(first + tail) == [
        Chunk(chunk_no=0, text=first, start_offset=0, end_offset=700),
        Chunk(chunk_no=1, text="b" * 99 + punctuation + tail, start_offset=600, end_offset=1009),
    ]


@pytest.mark.parametrize(
    "delimiter,following",
    [("\n\n", "b"), ("?", " ")],
)
@pytest.mark.parametrize("position,expected", [(450, 900), (451, 451), (899, 899), (900, 900), (901, 900)])
def test_window_uses_inclusive_delimiter_end(delimiter, following, position, expected):
    text = "a" * (position - len(delimiter)) + delimiter + following + "z" * 500
    assert chunk_text(text)[0].end_offset == expected


@pytest.mark.parametrize("delimiter,following", [("\n\n", "b"), (".", " ")])
def test_boundary_at_900_beats_earlier_candidate(delimiter, following):
    prefix = "x" * 499 + "! "
    text = prefix + "a" * (900 - len(prefix) - len(delimiter)) + delimiter + following
    assert chunk_text(text)[0].end_offset == 900


def test_window_is_relative_to_each_overlapping_start():
    text = "a" * 900 + "b" * 349 + "\n\n" + "c" * 600
    assert [(c.start_offset, c.end_offset) for c in chunk_text(text)] == [
        (0, 900),
        (800, 1251),
        (1151, 1851),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "x" * 12_000,
        "\n" * 2_500,
        ("हिम 🙂 e\u0301\t雪!\n" * 300),
        ("p" * 449 + "\n\n") * 25,
        ("s" * 500 + "? ") * 20,
    ],
)
def test_chunk_invariants_and_repeatability(text):
    chunks = chunk_text(text)
    assert chunks == chunk_text(text)
    assert chunks[0].start_offset == 0
    assert chunks[-1].end_offset == len(text)
    for number, chunk in enumerate(chunks):
        assert isinstance(chunk, Chunk)
        assert chunk.chunk_no == number
        assert 0 <= chunk.start_offset < chunk.end_offset <= len(text)
        assert 1 <= len(chunk.text) <= 900
        assert chunk.text == text[chunk.start_offset : chunk.end_offset]
        if number:
            previous = chunks[number - 1]
            assert chunk.start_offset > previous.start_offset
            assert chunk.end_offset > previous.end_offset
            assert previous.end_offset - chunk.start_offset == 100

    assert chunks[0].text + "".join(c.text[100:] for c in chunks[1:]) == text
