"""Run the golden questions through the system and report the run."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from research import config
from research.evaluation.scoring import (
    ERROR,
    GoldenQuestion,
    Result,
    Verdict,
    count_by_type,
    judge,
    judge_retrieval,
)
from research.generation.answer import ask
from research.generation.budget import SessionBudgetExceeded, TokenBudget
from research.retrieval.search import retrieve


async def run_question(
    question: GoldenQuestion,
    top_k: int,
    dataset: str,
    budget: TokenBudget,
    retrieval_only: bool,
) -> Result | None:
    """Ask one question. None for a no-answer question in a retrieval-only run."""
    tokens_before = budget.used
    started = time.perf_counter()

    if retrieval_only:
        chunks = await retrieve(question.question, top_k=top_k, dataset=dataset)
        answer_text = None
    else:
        answer = await ask(question.question, top_k=top_k, dataset=dataset, budget=budget)
        chunks, answer_text = answer.chunks, answer.text

    retrieved_files = [chunk.citation.file for chunk in chunks if chunk.citation]
    verdict = (
        judge_retrieval(question, retrieved_files)
        if retrieval_only
        else judge(question, answer_text, retrieved_files)
    )
    if verdict is None:
        return None
    return Result(
        question=question,
        answer=answer_text,
        retrieved_files=retrieved_files,
        verdict=verdict,
        tokens=budget.used - tokens_before,
        seconds=round(time.perf_counter() - started, 2),
    )


async def run_all(
    questions: list[GoldenQuestion], top_k: int, dataset: str, retrieval_only: bool
) -> tuple[list[Result], str | None]:
    """Run every question. Returns the results and why the run stopped early, if it did."""
    budget = TokenBudget(config.SESSION_TOKEN_BUDGET)
    results: list[Result] = []
    for question in questions:
        try:
            result = await run_question(question, top_k, dataset, budget, retrieval_only)
        except SessionBudgetExceeded as error:
            return results, str(error)
        except Exception as error:  # keep going, the failure is part of the result
            result = Result(question, repr(error), [], Verdict(False, ERROR), 0, 0.0)
        if result is not None:
            results.append(result)
    return results, None


def per_correct(value: float | None, correct: int) -> float | None:
    """value divided by the number of correct answers, None when either is missing."""
    if value is None or not correct:
        return None
    return round(value / correct, 6)


def build_run_record(
    results: list[Result],
    stopped_reason: str | None,
    measured: dict,
    top_k: int,
    dataset: str,
    retrieval_only: bool,
) -> dict:
    """Everything worth keeping about a run, ready to be saved as JSON."""
    correct = sum(result.verdict.passed for result in results)
    local_wh = None if measured.get("local_kwh") is None else measured["local_kwh"] * 1000
    return {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git": measured.get("git"),
        "git_dirty": measured.get("git_dirty"),
        "generation_model": None if retrieval_only else config.GENERATION_MODEL,
        "retrieval_only": retrieval_only,
        "top_k": top_k,
        "dataset": dataset,
        "stopped_reason": stopped_reason,
        "questions": len(results),
        "correct": correct,
        "accuracy": round(correct / len(results), 3) if results else None,
        "by_type": {kind: list(counts) for kind, counts in count_by_type(results).items()},
        "tokens": sum(result.tokens for result in results),
        "wall_s": measured.get("wall_s"),
        "local_wh": None if local_wh is None else round(local_wh, 4),
        "local_wh_per_correct": per_correct(local_wh, correct),
        "est_llm_wh": measured.get("est_llm_wh"),
        "est_llm_wh_per_correct": per_correct(measured.get("est_llm_wh"), correct),
        "results": [
            {
                "id": result.question.id,
                "type": result.question.type,
                "question": result.question.question,
                "expected": result.question.must_include,
                "answer": result.answer,
                "retrieved_files": result.retrieved_files,
                "passed": result.verdict.passed,
                "cause": result.verdict.cause,
                "tokens": result.tokens,
                "seconds": result.seconds,
            }
            for result in results
        ],
    }


def format_report(record: dict) -> str:
    """The run as text: pass counts per type, the failures with causes, and the cost."""
    kind = "retrieval only" if record["retrieval_only"] else record["generation_model"]
    lines = [f"=== Eval run: {record['questions']} questions, top_k {record['top_k']}, {kind} ==="]
    for question_type, (passed, total) in record["by_type"].items():
        lines.append(f"  {question_type:<10} {passed}/{total}")
    accuracy = record["accuracy"]
    shown = "n/a" if accuracy is None else f"{accuracy:.0%}"
    lines.append(f"  {'overall':<10} {record['correct']}/{record['questions']}  ({shown})")

    failures = [item for item in record["results"] if not item["passed"]]
    if failures:
        lines.append("\nFailures:")
        lines += [f"  {item['id']:<5} [{item['cause']}] {item['question'][:70]}" for item in failures]
    if record["stopped_reason"]:
        lines.append(f"\nStopped early: {record['stopped_reason']}")

    lines.append(f"\ntokens: {record['tokens']}   time: {record['wall_s']} s")
    lines.append(f"local energy: {record['local_wh']} Wh measured, "
                 f"{record['local_wh_per_correct']} Wh per correct answer")
    if record["est_llm_wh"] is not None:
        lines.append(f"hosted LLM energy: {record['est_llm_wh']} Wh estimated, "
                     f"{record['est_llm_wh_per_correct']} per correct answer")
    return "\n".join(lines)


def save_run(record: dict, directory: Path) -> Path:
    """Write the run to <directory>/<timestamp>.json and return the path."""
    directory.mkdir(parents=True, exist_ok=True)
    stamp = record["ts"].replace(":", "").replace("-", "")
    path = directory / f"run_{stamp}.json"
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return path