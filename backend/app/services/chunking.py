"""Split pages into clause-sized chunks, never across page boundaries (citations stay exact)."""

import re
from dataclasses import dataclass

_HEADING = re.compile(
    r"^\s*(§\s*\d+[a-z]?\b.*|(?:Section|Clause|Article)\s+\d+.*|\d{1,2}\.\s+[A-ZÄÖÜ].{2,80})$"
)


@dataclass
class TextChunk:
    page_number: int
    section: str | None
    text: str


def chunk_pages(pages: list[tuple[int, str]], max_chars: int = 1200) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    for page_no, text in pages:
        section: str | None = None
        buf: list[str] = []
        for line in text.splitlines():
            is_heading = bool(_HEADING.match(line))
            if (is_heading and buf) or sum(len(x) for x in buf) > max_chars:
                chunks.append(TextChunk(page_no, section, "\n".join(buf).strip()))
                buf = []
            if is_heading:
                section = line.strip()[:200]
            buf.append(line)
        if "\n".join(buf).strip():
            chunks.append(TextChunk(page_no, section, "\n".join(buf).strip()))
    return [c for c in chunks if c.text]
