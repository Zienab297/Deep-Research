"""Thin wrapper around Cognee (version pinned in pyproject.toml).

Two ingestion modes:

  full    (default) Cognee's complete cognify: knowledge graph extraction and a
          summary per chunk (two LLM calls per chunk). Slow with a local model.
  chunks  classify, chunk, embed, store. No LLM call, so it is fast and cheap and
          CHUNKS search works, but there is no knowledge graph and no summaries.
          Use it for quick retrieval tests, not as the project's index.

Switching modes on data that is already ingested needs a reset().
"""
import asyncio
import time
from pathlib import Path

from research import config  # must come first: loads .env before cognee is imported
from research.ingestion.chunks import chunk_pages
from research.ingestion.pages import extract
from research.knowledge import figures

import cognee
from cognee.infrastructure.llm import resolve_chunk_size
from cognee.modules.chunking.TextChunker import TextChunker
from cognee.modules.pipelines.tasks.task import Task
from cognee.tasks.documents import classify_documents, extract_chunks_from_documents
from cognee.tasks.storage import add_data_points

# --- Modes ---------------------------------------------------------------------
INGEST_MODES = ("chunks", "full")
DEFAULT_MODE = "full"

# --- "chunks" mode -------------------------------------------------------------
# Not "cognify_pipeline", so a later full cognify on the same dataset is not
# skipped as already processed.
CHUNKS_PIPELINE_NAME = "custom_pipeline"
CHUNKS_ITEMS_PER_BATCH = 20  # dataset items processed in parallel
CHUNKS_STORE_BATCH_SIZE = 100  # data points written to the stores per batch

# --- "full" mode ---------------------------------------------------------------
# Items cognified at once. 1 keeps request bursts small, which matters under a
# per-minute token limit. Raise it when your provider limits allow.
COGNIFY_DATA_PER_BATCH = 1

# Markers, in lower case, for "the provider will refuse every call until something
# changes": a daily token limit, or no credits left (HTTP 402). Best effort: add the
# text of any new error you meet.
_BUDGET_MARKERS = (
    "per day",
    "(tpd)",
    "(rpd)",
    "paymentrequired",
    "requires payment",
    "budget is exhausted",
    "in_flight_budget",
)


class BudgetExhausted(RuntimeError):
    """The provider's daily limit or the account's credits are used up, so more calls
    would only fail until the limit resets or credits are added."""


# --- Setup ---------------------------------------------------------------------
def configure_cognee() -> None:
    """Point Cognee's databases and file storage at config.COGNEE_ROOT."""
    cognee.config.system_root_directory((config.COGNEE_ROOT / "system").as_posix())
    cognee.config.data_root_directory((config.COGNEE_ROOT / "data").as_posix())


configure_cognee()


async def reset() -> None:
    """Wipe all Cognee data and all saved figures. Use before a clean eval run.

    Also required after changing the chunking or the mode: Cognee dedupes by
    content, so items from an older run would otherwise stay next to the new ones.
    """
    await cognee.prune.prune_data()
    await cognee.prune.prune_system(metadata=True)
    figures.clear()


# --- Helpers -------------------------------------------------------------------
def _check_mode(mode: str) -> None:
    if mode not in INGEST_MODES:
        raise ValueError(f"mode must be one of {INGEST_MODES}, got {mode!r}")


def _budget_exhausted(obj) -> bool:
    text = str(obj).lower()
    return any(marker in text for marker in _BUDGET_MARKERS)


# --- Pipelines -----------------------------------------------------------------
async def _chunks_only_tasks() -> list[Task]:
    """Cognee's cognify task list without graph extraction and summaries.

    The same classify, chunk and store tasks that cognify() uses (see
    get_default_tasks and get_dlt_tasks in cognee/api/v1/cognify/cognify.py).
    needs_llm=False tells Cognee not to probe the LLM connection.
    """
    return [
        Task(classify_documents, needs_llm=False),
        Task(
            extract_chunks_from_documents,
            max_chunk_size=await resolve_chunk_size(None),
            chunker=TextChunker,
            needs_llm=False,
        ),
        Task(
            add_data_points,
            task_config={"batch_size": CHUNKS_STORE_BATCH_SIZE},
            needs_llm=False,
        ),
    ]


async def index_chunks_only(dataset: str = config.DEFAULT_WORKSPACE):
    """Embed and index every not-yet-processed item of the dataset, no LLM.

    Each item added by ingest_document is already one chunk, so Cognee's own
    chunking leaves it whole. incremental_loading makes repeated runs process
    only new items.
    """
    return await cognee.run_custom_pipeline(
        tasks=await _chunks_only_tasks(),
        dataset=dataset,
        data_per_batch=CHUNKS_ITEMS_PER_BATCH,
        incremental_loading=True,
        pipeline_name=CHUNKS_PIPELINE_NAME,
    )


async def _run_pipeline(mode: str, dataset: str):
    """Process the dataset's new items in the given mode.

    Raises BudgetExhausted when the provider's daily limit or credits are used up.
    """
    try:
        if mode == "chunks":
            result = await index_chunks_only(dataset)
        else:
            result = await cognee.cognify(
                datasets=[dataset], data_per_batch=COGNIFY_DATA_PER_BATCH
            )
    except Exception as error:
        if _budget_exhausted(error):
            raise BudgetExhausted(str(error)[:300]) from error
        raise

    if _budget_exhausted(result):
        raise BudgetExhausted(str(result)[:300])
    return result


# --- Ingestion -----------------------------------------------------------------
async def ingest_document(
    pdf_path, dataset: str = config.DEFAULT_WORKSPACE, mode: str = DEFAULT_MODE
) -> dict:
    """Extract pages and figures, chunk the text, add one Cognee item per chunk,
    then process the dataset in the chosen mode.

    Figures (images, captions, in-picture text) go to the local figure catalog,
    not through Cognee, so they cost no LLM tokens.

    status in the returned dict:
      ok       the pipeline returned and its result shows no error text
      check    the pipeline returned but the result mentions an error: read
               cognify_result
      skipped  no chunk could be built (no page reached MIN_PAGE_CHARS)

    Raises BudgetExhausted when the provider's daily limit or credits are used up.
    """
    _check_mode(mode)
    pdf_path = Path(pdf_path)

    started = time.perf_counter()
    pages, figs = await asyncio.to_thread(extract, pdf_path)
    figures.save(pdf_path.name, figs)  # idempotent per file, safe to rerun
    chunks = chunk_pages(pages)
    extract_seconds = time.perf_counter() - started

    report = {
        "file": pdf_path.name,
        "dataset": dataset,
        "mode": mode,
        "pages": len(pages),
        "chunks": len(chunks),
        "figures": len(figs),
    }
    if not chunks:
        return {
            **report,
            "status": "skipped",
            "skipped": "no chunk could be built (no page reached MIN_PAGE_CHARS)",
        }

    started = time.perf_counter()
    await cognee.add([chunk.as_document() for chunk in chunks], dataset_name=dataset)
    result = await _run_pipeline(mode, dataset)
    cognee_seconds = time.perf_counter() - started

    result_text = str(result)
    return {
        **report,
        "chars": sum(len(chunk.text) for chunk in chunks),
        "extract_s": round(extract_seconds, 1),
        "cognee_s": round(cognee_seconds, 1),
        "status": "check" if "error" in result_text.lower() else "ok",
        "cognify_result": result_text[:300],
    }