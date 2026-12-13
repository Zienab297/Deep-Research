import pytest

from research.ingestion.chunks import Chunk
from research.retrieval.citations import Citation, header_loss_rate, parse_chunk


def test_single_page_without_section():
    chunk = parse_chunk("[source: lease.pdf | page 3]\nThe lease renews on 1 November.")
    assert chunk.citation == Citation("lease.pdf", 3, 3, "")
    assert chunk.text == "The lease renews on 1 November."
    assert chunk.citation.label() == "lease.pdf, page 3"


def test_page_range_with_section():
    chunk = parse_chunk("[source: inv.pdf | pages 1-2 | section: Terms]\nLate fee: 2 percent.")
    assert chunk.citation == Citation("inv.pdf", 1, 2, "Terms")
    assert chunk.citation.label() == "inv.pdf, pages 1-2"


def test_section_with_separators_inside():
    raw = "[source: p.pdf | pages 3-4 | section: Methods > 2.4. A | B]\nBody."
    assert parse_chunk(raw).citation.section == "Methods > 2.4. A | B"


def test_multiline_body_is_kept_whole():
    chunk = parse_chunk("[source: a.pdf | page 1]\nline one\nline two")
    assert chunk.text == "line one\nline two"


@pytest.mark.parametrize("raw", ["no header at all", "[source: a.pdf | chapter 2]\ntext", ""])
def test_unreadable_header_keeps_the_text(raw):
    chunk = parse_chunk(raw)
    assert chunk.citation is None and chunk.text == raw


def test_parses_what_the_chunker_writes():
    written = Chunk("report.pdf", 0, 3, 4, "Methods > Corpus", "Some text.").as_document()
    chunk = parse_chunk(written)
    assert chunk.citation == Citation("report.pdf", 3, 4, "Methods > Corpus")
    assert chunk.text == "Some text."


def test_header_loss_rate():
    chunks = [parse_chunk("[source: a.pdf | page 1]\nx"), parse_chunk("headerless")]
    assert header_loss_rate(chunks) == 0.5
    assert header_loss_rate([]) == 0.0