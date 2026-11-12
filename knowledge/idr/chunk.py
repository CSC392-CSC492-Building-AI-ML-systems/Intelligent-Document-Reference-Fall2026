"""Splits document text into chunks small enough to embed (KAN-86).

Markdown is split at headings first, so each chunk knows the section it came
from. Other files have no headings: a # line in code or config is a comment. Long
sections are then packed paragraph by paragraph into chunks of at
most MAX_CHARS (about 300 tokens, well under bge-small's 512), and each chunk
repeats the end of the previous one so a sentence on the boundary isn't lost.
"""
import re
from typing import NamedTuple, Optional

MAX_CHARS = 1200
OVERLAP_CHARS = 150
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


class Chunk(NamedTuple):
    index: int
    heading: Optional[str]
    text: str


def sections(text: str) -> list[tuple[Optional[str], str]]:
    """(heading, body) pairs, split at Markdown headings. Text before the first heading has no heading."""
    out, heading, lines = [], None, []
    for line in text.splitlines():
        match = HEADING.match(line)
        if match:
            if "".join(lines).strip():
                out.append((heading, "\n".join(lines)))
            heading, lines = match.group(2), [line]
        else:
            lines.append(line)
    if "".join(lines).strip():
        out.append((heading, "\n".join(lines)))
    return out


def _pieces(body: str) -> list[str]:
    """Paragraphs, with any paragraph longer than MAX_CHARS cut into MAX_CHARS slices."""
    pieces = []
    for para in re.split(r"\n\s*\n", body):
        para = para.strip()
        while len(para) > MAX_CHARS:
            pieces.append(para[:MAX_CHARS])
            para = para[MAX_CHARS - OVERLAP_CHARS:]
        if para:
            pieces.append(para)
    return pieces


def chunk(text: str, markdown: bool = True) -> list[Chunk]:
    chunks: list[Chunk] = []
    for heading, body in sections(text) if markdown else [(None, text)]:
        current = ""
        for piece in _pieces(body):
            if current and len(current) + len(piece) + 2 > MAX_CHARS:
                chunks.append(Chunk(len(chunks), heading, current))
                current = current[-OVERLAP_CHARS:] + "\n\n" + piece
            else:
                current = f"{current}\n\n{piece}" if current else piece
        if current.strip():
            chunks.append(Chunk(len(chunks), heading, current))
    return chunks
