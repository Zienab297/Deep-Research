"""Chunk search over the ingested documents (Cognee's CHUNKS search)."""
from research import config
from research.knowledge.store import configure_cognee
from research.retrieval.citations import RetrievedChunk, parse_chunk

import cognee
from cognee import SearchType


def flatten(results: list) -> list:
    """The chunks inside Cognee's search results.

    With access control on (Cognee's default) the results hold one entry per dataset,
    {"dataset_name": ..., "search_result": [chunks]}. With it off they are the chunks.
    """
    hits = []
    for item in results:
        if isinstance(item, dict) and "search_result" in item:
            hits.extend(item["search_result"])
        else:
            hits.append(item)
    return hits


async def retrieve(
    query: str, top_k: int = 5, dataset: str = config.DEFAULT_WORKSPACE
) -> list[RetrievedChunk]:
    """The top_k chunks most similar to the query, each with its citation.

    Raises Cognee's DatasetNotFoundError when nothing has been ingested into the
    dataset yet, so a wrong workspace name fails loudly instead of looking empty.
    """
    configure_cognee()
    results = await cognee.search(
        query_text=query, query_type=SearchType.CHUNKS, datasets=[dataset], top_k=top_k
    )
    return [
        parse_chunk(hit["text"])
        for hit in flatten(results)
        if isinstance(hit, dict) and "text" in hit
    ]