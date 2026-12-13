"""Ingest PDFs into Cognee. Resumable: files already ingested are skipped.

Run from the repo root.

  # first run, wipes all Cognee data and the saved progress:
  python scripts/ingest_all.py --reset --limit 1 data/pdfs/<one>.pdf

  # later: continue where you stopped (no paths = everything in data/pdfs)
  python scripts/ingest_all.py --limit 2

  # re-ingest a file that is already marked ok:
  python scripts/ingest_all.py --force data/pdfs/<one>.pdf

  # modes: "full" (default) builds the knowledge graph and summaries. "chunks"
  # only embeds the chunks, no LLM call, for quick retrieval tests.
  # Switching modes on already ingested data needs --reset.
  python scripts/ingest_all.py --reset --mode chunks --limit 1 data/pdfs/<one>.pdf

--limit N ingests at most N files this run, so you can spend a daily token
budget in pieces. Progress is saved to data/ingest_state.json after each file.
"""
import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path

from research import config  # keep before anything that imports cognee
from research import metrics
from research.knowledge import store

STATE_FILE = config.DATA_DIR / "ingest_state.json"

# Fields copied from the metrics record into the saved progress.
METRIC_FIELDS = (
    "input_tokens",
    "output_tokens",
    "llm_calls",
    "llm_failures",
    "local_kwh",
    "est_llm_wh",
)


# --- Saved progress ------------------------------------------------------------
def load_state() -> dict:
    return json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2))


async def start_state(reset: bool) -> dict:
    """Return the saved progress, or wipe everything first when reset is set."""
    if not reset:
        return load_state()
    print("Resetting Cognee data and saved progress...")
    await store.reset()
    save_state({})
    return {}


# --- Ingestion -----------------------------------------------------------------
async def ingest_one(path: Path, mode: str) -> dict:
    """Ingest one file and attach its measured tokens, retries and energy."""
    async with metrics.ameasure("ingest", file=path.name, mode=mode) as measurement:
        stats = await store.ingest_document(path, mode=mode)
        measurement.set(
            pages=stats.get("pages"),
            chunks=stats.get("chunks"),
            status=stats.get("status"),
        )
    stats["metrics"] = {field: measurement.result.get(field) for field in METRIC_FIELDS}
    return stats


def already_ingested(state: dict, path: Path) -> bool:
    return state.get(path.name, {}).get("status") == "ok"


# --- Report --------------------------------------------------------------------
def print_summary(state: dict, stopped_by_limit: bool) -> None:
    statuses = Counter(entry.get("status", "?") for entry in state.values())
    retries = sum((entry.get("metrics") or {}).get("llm_failures") or 0 for entry in state.values())

    print("\n=== Summary (all files in saved progress) ===")
    print(dict(statuses))
    print("pages:", sum(entry.get("pages", 0) for entry in state.values()))
    print("cognee seconds:", round(sum(entry.get("cognee_s", 0) for entry in state.values()), 1))
    print("llm failures (retries):", retries)
    print("metrics log:", metrics.RUNS_FILE)
    if stopped_by_limit:
        print("Stopped early by the daily limit.")
    print("progress file:", STATE_FILE)


# --- Main ----------------------------------------------------------------------
async def main(
    files: list[Path], reset: bool, force: bool, limit: int | None, mode: str
) -> None:
    state = await start_state(reset)
    attempted = 0
    stopped_by_limit = False

    for path in files:
        if not force and already_ingested(state, path):
            print(f"skip (already ingested): {path.name}")
            continue
        if limit is not None and attempted >= limit:
            print(f"--limit {limit} reached, stopping.")
            break
        attempted += 1

        print(f"\n>>> {path.name}")
        try:
            stats = await ingest_one(path, mode)
        except store.DailyLimitReached as error:
            print("\nProvider daily limit reached. Progress is saved, rerun later to resume.")
            print(error)
            stopped_by_limit = True
            break
        except Exception as error:  # keep going, record the failure
            stats = {"file": path.name, "status": "error", "error": repr(error)}

        print(stats)
        state[path.name] = stats
        save_state(state)

    print_summary(state, stopped_by_limit)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument("--reset", action="store_true", help="wipe all Cognee data first")
    parser.add_argument("--force", action="store_true", help="re-ingest files marked ok")
    parser.add_argument("--limit", type=int, default=None, help="max files to ingest this run")
    parser.add_argument(
        "--mode",
        choices=store.INGEST_MODES,
        default=store.DEFAULT_MODE,
        help="full: knowledge graph and summaries (default). chunks: embed only, no LLM",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    pdfs = args.paths or sorted(config.PDF_DIR.glob("*.pdf"))
    asyncio.run(main(pdfs, args.reset, args.force, args.limit, args.mode))