import json

import pytest

from research.evaluation import scoring
from research.evaluation.scoring import (
    ERROR,
    RETRIEVAL_MISS,
    SHOULD_REFUSE,
    WRONG_ANSWER,
    WRONG_REFUSAL,
    GoldenQuestion,
    Result,
    Verdict,
    contains_all,
    count_by_type,
    judge,
    judge_retrieval,
    load_golden,
    normalize,
)
from research.generation.prompt import NOT_FOUND


def question(**overrides) -> GoldenQuestion:
    fields = dict(
        id="s03", type="table", question="Total due?", answer="2,517.12",
        must_include=["2517.12"], answerable=True, sources=["inv.pdf"],
    )
    return GoldenQuestion(**{**fields, **overrides})


NO_ANSWER = question(id="s11", type="no_answer", answerable=False, must_include=[], sources=[])


def test_normalize_drops_case_markup_and_thousands_commas():
    assert normalize("**Total:** 2,517.12 USD") == "total: 2517.12 usd"
    assert normalize("A,  b") == "a, b"  # a comma between words is kept


def test_contains_all_needs_every_text():
    assert contains_all("Delta Cold Storage Co.", ["delta cold storage"])
    assert not contains_all("Delta only", ["delta", "storage"])


def test_a_correct_answer_passes_whatever_the_formatting():
    verdict = judge(question(), "The total due is **2,517.12** USD [inv.pdf, page 1].", ["inv.pdf"])
    assert verdict == Verdict(True, None)


def test_wrong_answer_when_the_source_was_retrieved():
    assert judge(question(), "It is 100 USD.", ["inv.pdf"]).cause == WRONG_ANSWER


def test_wrong_refusal_when_the_source_was_retrieved():
    assert judge(question(), NOT_FOUND, ["inv.pdf"]).cause == WRONG_REFUSAL


def test_retrieval_miss_when_the_source_was_not_retrieved():
    assert judge(question(), NOT_FOUND, ["other.pdf"]).cause == RETRIEVAL_MISS
    assert judge(question(), "It is 100 USD.", []).cause == RETRIEVAL_MISS


def test_cross_document_questions_need_every_source():
    cross = question(sources=["inv.pdf", "report.pdf"], must_include=["delta"])
    assert judge(cross, "wrong", ["inv.pdf"]).cause == RETRIEVAL_MISS
    assert judge(cross, "wrong", ["inv.pdf", "report.pdf"]).cause == WRONG_ANSWER


def test_no_answer_question_passes_only_on_the_exact_sentence():
    assert judge(NO_ANSWER, NOT_FOUND, []).passed
    assert judge(NO_ANSWER, "Not found in your documents.", []).passed
    assert judge(NO_ANSWER, "It is DE123456789.", []) == Verdict(False, SHOULD_REFUSE)


def test_retrieval_only_judging():
    assert judge_retrieval(question(), ["inv.pdf"]) == Verdict(True, None)
    assert judge_retrieval(question(), ["x.pdf"]) == Verdict(False, RETRIEVAL_MISS)
    assert judge_retrieval(NO_ANSWER, ["inv.pdf"]) is None


def test_count_by_type():
    def result(q, passed):
        return Result(q, "a", [], Verdict(passed, None if passed else ERROR), 0, 0.0)

    counts = count_by_type([result(question(), True), result(question(), False), result(NO_ANSWER, True)])
    assert counts == {"table": (1, 2), "no_answer": (1, 1)}


def test_load_golden_reads_the_jsonl(tmp_path):
    row = {"id": "s01", "type": "fact", "question": "Q?", "answer": "A", "must_include": ["a"],
           "answerable": True, "sources": ["x.pdf"]}
    path = tmp_path / "golden.jsonl"
    path.write_text(json.dumps(row) + "\n\n", encoding="utf-8")
    assert load_golden(path) == [GoldenQuestion(**row)]


def test_the_real_golden_file_loads():
    golden = scoring.load_golden(pytest.importorskip("research.config").REPO_ROOT / "eval/golden/golden.jsonl")
    assert len(golden) >= 10 and all(item.id for item in golden)