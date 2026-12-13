"""Citations of stored chunks.

Every chunk is stored with a header line, written by Chunk.as_document():

    [source: report.pdf | pages 3-4 | section: Methods > Corpus]
    ...chunk text...

parse_chunk() splits a stored chunk into that citation and its text. The answer step
cites with Citation.label(), for example "report.pdf, pages 3-4".
"""
import re
from dataclasses import dataclass

HEADER = re.compile(
    r"^\[source: (?P<file>.+?) \| pages? (?P<first>\d+)(?:-(?P<last>\d+))?"
    r"(?: \| section: (?P<section>.*))?\]\n"
)


@dataclass(frozen=True)
class Citation:
    file: str
    first_page: int
    last_page: int
    section: str

    def label(self) -> str:
        """How an answer cites this chunk: 'file.pdf, page 2' or 'file.pdf, pages 2-3'."""
        if self.first_page == self.last_page:
            return f"{self.file}, page {self.first_page}"
        return f"{self.file}, pages {self.first_page}-{self.last_page}"


@dataclass(frozen=True)
class RetrievedChunk:
    text: str  # the chunk without its header line
    citation: Citation | None  # None when the header could not be read
    raw: str  # the chunk exactly as stored


def parse_chunk(raw: str) -> RetrievedChunk:
    """Split a stored chunk into its citation and its text."""
    match = HEADER.match(raw)
    if not match:
        return RetrievedChunk(text=raw, citation=None, raw=raw)

    first = int(match["first"])
    citation = Citation(
        file=match["file"],
        first_page=first,
        last_page=int(match["last"] or first),
        section=match["section"] or "",
    )
    return RetrievedChunk(text=raw[match.end():], citation=citation, raw=raw)


def header_loss_rate(chunks: list[RetrievedChunk]) -> float:
    """Share of chunks whose citation could not be read (0.0 when there are none)."""
    if not chunks:
        return 0.0
    return sum(chunk.citation is None for chunk in chunks) / len(chunks)