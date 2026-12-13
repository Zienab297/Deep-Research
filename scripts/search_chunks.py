"""Read-only check: search the ingested chunks and print what comes back.

  python scripts/search_chunks.py "total due"
  python scripts/search_chunks.py "what accuracy did the bigram tagger get" --top 5

Shows each hit's citation and the start of its text. Changes nothing, so it is safe to
run any time after ingestion. This is exactly what the answer step receives.
"""
import argparse
import asyncio

from research import config  # loads .env, must come before cognee
from research.retrieval.citations import RetrievedChunk, header_loss_rate
from research.retrieval.search import retrieve

PREVIEW_CHARS = 200


def format_hit(rank: int, chunk: RetrievedChunk) -> str:
    """One hit: rank and citation, then a one-line text preview."""
    if chunk.citation is None:
        title = "(header could not be read)"
    else:
        title = chunk.citation.label()
        if chunk.citation.section:
            title += f"  [{chunk.citation.section}]"
    preview = chunk.text[:PREVIEW_CHARS].replace("\n", " ")
    return f"{rank}. {title}\n   {preview}\n"


async def main(query: str, top: int, dataset: str) -> None:
    chunks = await retrieve(query, top_k=top, dataset=dataset)
    print(f"{len(chunks)} hit(s) for: {query!r}\n")
    for rank, chunk in enumerate(chunks, start=1):
        print(format_hit(rank, chunk))
    if chunks:
        print(f"headers lost: {header_loss_rate(chunks):.0%}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("query")
    parser.add_argument("--top", type=int, default=3)
    parser.add_argument("--dataset", default=config.DEFAULT_WORKSPACE)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    asyncio.run(main(args.query, args.top, args.dataset))