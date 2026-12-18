"""Deterministic chunking of verified document text."""

from backend.app.models import Chunk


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
