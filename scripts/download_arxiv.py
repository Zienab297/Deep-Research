"""Manage the evaluation corpus: a small, fixed set of arXiv papers.

The corpus is defined by eval/corpus.json, which is committed. The PDFs live in
data/pdfs, which is not. Anyone can rebuild the same corpus from the manifest, and
the SHA-256 hashes prove the files are identical. The manifest also records page
and chunk counts, so you can see what a full ingestion will cost before running it.

  python scripts/download_arxiv.py search --category cs.CL --query "retrieval augmented generation" --n 60 --max-pages 12
  python scripts/download_arxiv.py add 2609.36550v1 2609.37171v1
  python scripts/download_arxiv.py remove 2609.34179v1
  python scripts/download_arxiv.py fetch     # download missing PDFs, then pin or verify them
  python scripts/download_arxiv.py status    # check the files against the manifest, no network

Cost scales with the number of chunks, not pages: a dense 19-page paper can make 68
chunks while a 13-page one makes 18. So 'search' only hints at length (from the page
count authors put in their arXiv comment), and 'fetch' enforces the real limit,
MAX_PAPER_CHUNKS. Papers over it are flagged TOO BIG: remove them and add another.

Papers are identified by arXiv ID with an explicit version (2609.36550v1), so a
newer revision never replaces the one the golden questions were written for.
arXiv API etiquette: one request at a time, at least 3 seconds apart.
"""
import argparse
import hashlib
import json
import re
import sys
import time
import xml.etree.ElementTree as ET

import pymupdf
import requests

from research import config
from research.ingestion.chunks import chunk_pages
from research.ingestion.pages import extract

API_URL = "https://export.arxiv.org/api/query"
ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
HEADERS = {"User-Agent": "doc-research-platform/0.1 (contact: you@example.com)"}
REQUEST_DELAY_SECONDS = 3.5

CORPUS_FILE = config.REPO_ROOT / "eval" / "corpus.json"
MAX_PAPERS = 5
MAX_PAPER_CHUNKS = 30  # about 60 LLM calls in full mode
PAGES_IN_COMMENT = re.compile(r"(\d+)\s*pages?", re.IGNORECASE)
ID_PATTERN = re.compile(r"\d{4}\.\d{4,5}v\d+")
LLM_CALLS_PER_CHUNK = 2  # full mode: one graph extraction and one summary per chunk
PROBLEM_ADVICE = {
    "MISMATCH": "the file differs from the pinned one: use --repin only if you accept it "
                "(then redo its golden questions)",
    "NO TEXT": "no chunks can be built from it: remove it and add another paper",
    "TOO BIG": f"over {MAX_PAPER_CHUNKS} chunks: remove it and add another paper, "
               "or raise MAX_PAPER_CHUNKS if you accept the cost",
}


# --- arXiv API -----------------------------------------------------------------
class ArxivClient:
    """GET requests spaced at least REQUEST_DELAY_SECONDS apart, as arXiv asks."""

    def __init__(self) -> None:
        self._last_request = float("-inf")

    def get(self, url: str, timeout: int = 30, **params) -> requests.Response:
        wait = self._last_request + REQUEST_DELAY_SECONDS - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        response = requests.get(url, params=params or None, headers=HEADERS, timeout=timeout)
        self._last_request = time.monotonic()
        response.raise_for_status()
        return response


def pages_hint(comment: str) -> int | None:
    """Page count from an author's arXiv comment such as '12 pages, 3 figures', if any."""
    match = PAGES_IN_COMMENT.search(comment)
    return int(match.group(1)) if match else None


def parse_entries(atom_xml: str) -> list[dict]:
    """Papers from an arXiv Atom response. Error entries are dropped."""
    entries = []
    for entry in ET.fromstring(atom_xml).findall("a:entry", ATOM):
        abs_url = entry.find("a:id", ATOM).text.strip()
        arxiv_id = abs_url.rsplit("/abs/", 1)[-1]
        if not ID_PATTERN.fullmatch(arxiv_id):
            continue
        pdf_url = next(
            (link.get("href") for link in entry.findall("a:link", ATOM) if link.get("title") == "pdf"),
            abs_url.replace("/abs/", "/pdf/"),
        )
        comment = entry.findtext("arxiv:comment", default="", namespaces=ATOM)
        entries.append({
            "id": arxiv_id,
            "title": " ".join(entry.find("a:title", ATOM).text.split()),
            "published": entry.find("a:published", ATOM).text,
            "pdf_url": pdf_url,
            "pages_hint": pages_hint(comment),
        })
    return entries


def search_arxiv(client: ArxivClient, category: str, query: str, count: int) -> list[dict]:
    search_query = f"cat:{category}"
    if query:
        search_query += f' AND all:"{query}"'
    response = client.get(
        API_URL,
        search_query=search_query,
        start=0,
        max_results=count,
        sortBy="submittedDate",
        sortOrder="descending",
    )
    return parse_entries(response.text)


def lookup(client: ArxivClient, arxiv_ids: list[str]) -> dict[str, dict]:
    """Title and PDF link for each ID, in one request. Unknown IDs are missing from the result."""
    response = client.get(API_URL, id_list=",".join(arxiv_ids), max_results=len(arxiv_ids))
    return {entry["id"]: entry for entry in parse_entries(response.text)}


def download(client: ArxivClient, pdf_url: str, destination) -> None:
    content = client.get(pdf_url, timeout=120).content
    if not content.startswith(b"%PDF"):
        raise ValueError(f"{pdf_url} did not return a PDF")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)


# --- Manifest ------------------------------------------------------------------
def load_corpus() -> list[dict]:
    if not CORPUS_FILE.exists():
        return []
    return json.loads(CORPUS_FILE.read_text(encoding="utf-8"))["papers"]


def save_corpus(papers: list[dict]) -> None:
    CORPUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    CORPUS_FILE.write_text(json.dumps({"papers": papers}, indent=2) + "\n", encoding="utf-8")


def new_entry(arxiv_id: str, title: str | None = None) -> dict:
    return {
        "id": arxiv_id,
        "file": f"arxiv_{arxiv_id}.pdf",
        "title": title,
        "sha256": None,
        "pages": None,
        "chunks": None,
    }


def normalize_id(raw: str) -> str:
    """The versioned arXiv ID inside 'arXiv:2609.36550v1' or a full arxiv.org URL."""
    match = ID_PATTERN.search(raw)
    if not match:
        sys.exit(f"Cannot read an arXiv ID with a version from {raw!r}. Example: 2609.36550v1")
    return match.group()


def pdf_path(paper: dict):
    return config.PDF_DIR / paper["file"]


# --- Files ---------------------------------------------------------------------
def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as pdf:
        for block in iter(lambda: pdf.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def describe(path) -> dict:
    """Page count of the PDF and the number of chunks ingestion builds from it."""
    with pymupdf.open(path) as pdf:
        pages = pdf.page_count
    kept_pages, _figures = extract(path)
    return {"pages": pages, "chunks": len(chunk_pages(kept_pages))}


def file_state(paper: dict) -> str:
    """missing, unpinned (no hash yet), MISMATCH (file differs from the manifest),
    NO TEXT (no chunks can be built, e.g. a scan), TOO BIG (over MAX_PAPER_CHUNKS) or ok."""
    path = pdf_path(paper)
    if not path.exists():
        return "missing"
    if not paper.get("sha256"):
        return "unpinned"
    if sha256_of(path) != paper["sha256"]:
        return "MISMATCH"
    chunks = paper.get("chunks")
    if chunks == 0:
        return "NO TEXT"
    return "TOO BIG" if chunks is not None and chunks > MAX_PAPER_CHUNKS else "ok"


def pin(paper: dict) -> None:
    """Record the hash, page count and chunk count of the file on disk."""
    path = pdf_path(paper)
    paper.update(sha256=sha256_of(path), **describe(path))


# --- Report --------------------------------------------------------------------
def format_row(state: str, paper: dict) -> str:
    pages = paper.get("pages")
    chunks = paper.get("chunks")
    counts = f"{pages:>3} pages {chunks:>4} chunks" if pages is not None else f"{'?':>3} pages {'?':>4} chunks"
    return f"{state:<9} {paper['id']:<14} {counts}  {(paper.get('title') or '')[:55]}"


def print_totals(papers: list[dict]) -> None:
    chunks = sum(paper.get("chunks") or 0 for paper in papers)
    print(f"\n{len(papers)} paper(s), {chunks} chunks in total.")
    print(f"A full ingestion makes about {chunks * LLM_CALLS_PER_CHUNK} LLM calls "
          f"({LLM_CALLS_PER_CHUNK} per chunk), plus any retries.")


# --- Commands ------------------------------------------------------------------
def cmd_search(args: argparse.Namespace) -> None:
    in_corpus = {paper["id"] for paper in load_corpus()}
    candidates = search_arxiv(ArxivClient(), args.category, args.query, args.n)
    shown = 0
    for entry in candidates:
        hint = entry["pages_hint"]
        if args.max_pages and (hint is None or hint > args.max_pages):
            continue  # unknown length is skipped too: the hint is all we have before downloading
        shown += 1
        pages = f"{hint:>3} pages" if hint else "  ? pages"
        mark = "(in corpus)" if entry["id"] in in_corpus else ""
        print(f"{entry['id']:<14} {entry['published'][:10]} {pages}  {entry['title'][:60]} {mark}")
    print(f"\n{shown} of {len(candidates)} candidates shown. Page counts are the authors' own claims.")
    print("Pick papers, then: python scripts/download_arxiv.py add <id> ...  and  fetch")


def cmd_add(args: argparse.Namespace) -> None:
    papers = load_corpus()
    known = {paper["id"] for paper in papers}
    new_ids = [i for i in dict.fromkeys(normalize_id(raw) for raw in args.ids) if i not in known]
    if len(papers) + len(new_ids) > MAX_PAPERS:
        sys.exit(f"The corpus is capped at {MAX_PAPERS} papers ({len(papers)} now). Remove one first.")

    found = lookup(ArxivClient(), new_ids) if new_ids else {}
    for arxiv_id in new_ids:
        if arxiv_id not in found:
            sys.exit(f"{arxiv_id} was not found on arXiv. Nothing was added.")
        papers.append(new_entry(arxiv_id, found[arxiv_id]["title"]))
        print(f"added {arxiv_id}  {found[arxiv_id]['title'][:70]}")
    save_corpus(papers)
    print("Next: python scripts/download_arxiv.py fetch")


def cmd_remove(args: argparse.Namespace) -> None:
    drop = {normalize_id(raw) for raw in args.ids}
    papers = load_corpus()
    kept = [paper for paper in papers if paper["id"] not in drop]
    for paper in papers:
        if paper["id"] in drop:
            print(f"removed {paper['id']} (the PDF stays in {config.PDF_DIR}, delete it by hand if unwanted)")
    save_corpus(kept)


def cmd_fetch(args: argparse.Namespace) -> None:
    papers = load_corpus()
    if not papers:
        sys.exit("The corpus is empty. Use 'add' first.")

    client = ArxivClient()
    needs_lookup = [p["id"] for p in papers if not pdf_path(p).exists() or not p.get("title")]
    found = lookup(client, needs_lookup) if needs_lookup else {}

    problem_states = []
    for paper in papers:
        info = found.get(paper["id"], {})
        paper["title"] = paper.get("title") or info.get("title")
        if not pdf_path(paper).exists():
            if not info:
                print(f"{'NOT FOUND':<9} {paper['id']}")
                problem_states.append("NOT FOUND")
                continue
            download(client, info["pdf_url"], pdf_path(paper))

        state = file_state(paper)
        if state == "unpinned" or (state == "MISMATCH" and args.repin):
            pin(paper)
            state = file_state(paper)
            state = "pinned" if state == "ok" else state
        if state in PROBLEM_ADVICE:
            problem_states.append(state)
        print(format_row(state, paper))
        save_corpus(papers)  # after each paper, so an interruption loses nothing

    print_totals(papers)
    if problem_states:
        advice = "\n".join(
            f"  {state}: {PROBLEM_ADVICE.get(state, 'the ID does not exist on arXiv, remove it')}"
            for state in dict.fromkeys(problem_states)
        )
        sys.exit(f"{len(problem_states)} problem(s):\n{advice}")


def cmd_status(args: argparse.Namespace) -> None:
    papers = load_corpus()
    states = [file_state(paper) for paper in papers]
    for state, paper in zip(states, papers):
        print(format_row(state, paper))
    print_totals(papers)
    if any(state != "ok" for state in states):
        sys.exit("Some papers are not ok. Run 'fetch' to download and pin them.")


# --- Entry point ---------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    search = commands.add_parser("search", help="list recent arXiv papers to choose from")
    search.add_argument("--category", default="cs.CL")
    search.add_argument("--query", default="")
    search.add_argument("--n", type=int, default=10, help="candidates to request from arXiv")
    search.add_argument("--max-pages", type=int, default=None,
                        help="only show papers whose arXiv comment says at most this many pages")
    search.set_defaults(handler=cmd_search)

    add = commands.add_parser("add", help=f"add papers to the corpus (at most {MAX_PAPERS})")
    add.add_argument("ids", nargs="+", help="versioned arXiv IDs, e.g. 2609.36550v1")
    add.set_defaults(handler=cmd_add)

    remove = commands.add_parser("remove", help="remove papers from the corpus")
    remove.add_argument("ids", nargs="+")
    remove.set_defaults(handler=cmd_remove)

    fetch = commands.add_parser("fetch", help="download missing PDFs, then pin or verify them")
    fetch.add_argument("--repin", action="store_true", help="accept files that differ from the manifest")
    fetch.set_defaults(handler=cmd_fetch)

    status = commands.add_parser("status", help="check the files against the manifest, no network")
    status.set_defaults(handler=cmd_status)

    return parser.parse_args()


def main() -> None:
    args = parse_args()
    try:
        args.handler(args)
    except requests.RequestException as error:
        sys.exit(f"arXiv request failed: {error}")


if __name__ == "__main__":
    main()