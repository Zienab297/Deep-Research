"""Read-only check: search the ingested chunks and print what comes back.

  python scripts/search_chunks.py "total due"
  python scripts/search_chunks.py "what accuracy did the bigram tagger get" --top 5

Shows each hit's citation header and the start of its text. Changes nothing, so it is
safe to run any time after ingestion. Use it to see what the answer step will receive.
"""
import argparse
import asyncio

from research import config  # loads .env, must come before cognee
from research.knowledge import store  # noqa: F401  (points Cognee at COGNEE_ROOT)

import cognee  # noqa: E402

try:
    from cognee import SearchType  # noqa: E402
except ImportError:
    from cognee.api.v1.search import SearchType  # noqa: E402


async def main(query: str, top: int, dataset: str) -> None:
    hits = await cognee.search(
        query_text=query, query_type=SearchType.CHUNKS, datasets=[dataset], top_k=top
    )
    print(f"{len(hits)} hit(s) for: {query!r}\n")
    for i, h in enumerate(hits, 1):
        text = h.get("text", "") if isinstance(h, dict) else repr(h)
        header, _, body = text.partition("\n")
        print(f"{i}. {header}")
        print(f"   {body[:200].replace(chr(10), ' ')}\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--top", type=int, default=3)
    ap.add_argument("--dataset", default=config.DEFAULT_WORKSPACE)
    a = ap.parse_args()
    asyncio.run(main(a.query, a.top, a.dataset))