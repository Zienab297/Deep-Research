"""Run the golden questions and print how the system did.

  python eval/run_eval.py                          # every question, full answers
  python eval/run_eval.py --ids s01 s03 s11        # a few questions
  python eval/run_eval.py --types table no_answer
  python eval/run_eval.py --retrieval-only         # no LLM call, checks the sources only

Each run is saved to data/eval_runs/. Copy the runs you want to keep into eval/runs/.
Answers cost a few hundred tokens each, and SESSION_TOKEN_BUDGET stops a run that overspends.
"""
import argparse
import asyncio
from pathlib import Path

from research import config  # loads .env, must come before cognee
from research import metrics
from research.evaluation.runner import build_run_record, format_report, run_all, save_run
from research.evaluation.scoring import GoldenQuestion, load_golden

GOLDEN_FILE = config.REPO_ROOT / "eval" / "golden" / "golden.jsonl"
RUNS_DIR = config.DATA_DIR / "eval_runs"


def select(questions: list[GoldenQuestion], ids: list[str] | None, types: list[str] | None):
    if ids:
        questions = [question for question in questions if question.id in ids]
    if types:
        questions = [question for question in questions if question.type in types]
    return questions


async def main(args: argparse.Namespace) -> None:
    questions = select(load_golden(args.golden), args.ids, args.types)
    if not questions:
        raise SystemExit("No question matches the filters.")

    async with metrics.ameasure("eval", retrieval_only=args.retrieval_only) as measurement:
        results, stopped_reason = await run_all(
            questions, args.top, args.dataset, args.retrieval_only
        )
        measurement.set(questions=len(results), correct=sum(r.verdict.passed for r in results))

    record = build_run_record(
        results, stopped_reason, measurement.result, args.top, args.dataset, args.retrieval_only
    )
    print(format_report(record))
    print(f"\nsaved: {save_run(record, args.out)}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--golden", type=Path, default=GOLDEN_FILE)
    parser.add_argument("--ids", nargs="+", help="only these question ids")
    parser.add_argument("--types", nargs="+", help="only these types, e.g. table no_answer")
    parser.add_argument("--top", type=int, default=5, help="chunks to retrieve per question")
    parser.add_argument("--retrieval-only", action="store_true", help="skip the LLM, check sources only")
    parser.add_argument("--dataset", default=config.DEFAULT_WORKSPACE)
    parser.add_argument("--out", type=Path, default=RUNS_DIR)
    return parser.parse_args()


if __name__ == "__main__":
    asyncio.run(main(parse_args()))