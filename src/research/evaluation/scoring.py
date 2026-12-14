"""Judging answers against golden.jsonl.

An answerable question passes when the reply is not the not-found sentence and contains
every must_include text, compared after normalising case, markup and thousands commas.
A no-answer question passes only when the reply is exactly the not-found sentence.
A failure gets a cause, so the next fix goes to the right place.
"""
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from research.generation.prompt import is_not_found

THOUSANDS_COMMA = re.compile(r"(?<=\d),(?=\d)")
MARKUP = re.compile(r"[*_`]")

RETRIEVAL_MISS = "retrieval_miss"  # an expected source file was not among the retrieved chunks
WRONG_REFUSAL = "wrong_refusal"  # the sources were retrieved, the model said not found
WRONG_ANSWER = "wrong_answer"  # the sources were retrieved, the answer lacks the facts
SHOULD_REFUSE = "should_refuse"  # a no-answer question that got an answer
ERROR = "error"  # the question could not be run


@dataclass(frozen=True)
class GoldenQuestion:
    id: str
    type: str
    question: str
    answer: str
    must_include: list[str]
    answerable: bool
    sources: list[str]


@dataclass(frozen=True)
class Verdict:
    passed: bool
    cause: str | None  # None when passed


@dataclass(frozen=True)
class Result:
    question: GoldenQuestion
    answer: str | None  # None in retrieval-only runs
    retrieved_files: list[str]
    verdict: Verdict
    tokens: int
    seconds: float


def load_golden(path: Path) -> list[GoldenQuestion]:
    """The questions in a golden.jsonl file, in file order."""
    with Path(path).open(encoding="utf-8") as golden:
        rows = [json.loads(line) for line in golden if line.strip()]
    return [
        GoldenQuestion(
            id=row["id"],
            type=row["type"],
            question=row["question"],
            answer=row["answer"],
            must_include=row["must_include"],
            answerable=row["answerable"],
            sources=row["sources"],
        )
        for row in rows
    ]


def normalize(text: str) -> str:
    """Lower case, no markdown marks, no thousands commas, single spaces."""
    text = MARKUP.sub("", text.lower())
    return " ".join(THOUSANDS_COMMA.sub("", text).split())


def contains_all(text: str, needles: list[str]) -> bool:
    haystack = normalize(text)
    return all(normalize(needle) in haystack for needle in needles)


def sources_retrieved(question: GoldenQuestion, retrieved_files: list[str]) -> bool:
    """True when every file the answer needs was among the retrieved chunks."""
    return all(source in retrieved_files for source in question.sources)


def judge(question: GoldenQuestion, answer: str, retrieved_files: list[str]) -> Verdict:
    """Pass or fail one answer, with the cause of a failure."""
    refused = is_not_found(answer)
    if not question.answerable:
        return Verdict(refused, None if refused else SHOULD_REFUSE)

    if not refused and contains_all(answer, question.must_include):
        return Verdict(True, None)
    if not sources_retrieved(question, retrieved_files):
        return Verdict(False, RETRIEVAL_MISS)
    return Verdict(False, WRONG_REFUSAL if refused else WRONG_ANSWER)


def judge_retrieval(question: GoldenQuestion, retrieved_files: list[str]) -> Verdict | None:
    """Pass or fail the retrieval alone. None for no-answer questions, which have no source."""
    if not question.answerable:
        return None
    if sources_retrieved(question, retrieved_files):
        return Verdict(True, None)
    return Verdict(False, RETRIEVAL_MISS)


def count_by_type(results: list[Result]) -> dict[str, tuple[int, int]]:
    """For each question type, (passed, total), in order of first appearance."""
    totals: Counter = Counter()
    passed: Counter = Counter()
    for result in results:
        totals[result.question.type] += 1
        passed[result.question.type] += result.verdict.passed
    return {kind: (passed[kind], totals[kind]) for kind in totals}