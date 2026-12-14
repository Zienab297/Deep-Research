import asyncio

from research.evaluation import runner
from research.evaluation.scoring import GoldenQuestion
from research.generation.answer import Answer
from research.generation.prompt import NOT_FOUND
from research.retrieval.citations import parse_chunk

INVOICE_CHUNK = parse_chunk("[source: inv.pdf | page 1]\nTotal due: 2,517.12 USD.")
TOTAL_DUE = GoldenQuestion("s03", "table", "Total due?", "2,517.12", ["2517.12"], True, ["inv.pdf"])
VAT = GoldenQuestion("s11", "no_answer", "VAT number?", NOT_FOUND, [], False, [])


def fake_ask(budget_cost: int):
    async def ask(question, top_k, dataset, budget):
        budget.add(budget_cost)
        if "VAT" in question:
            return Answer(question, NOT_FOUND, [INVOICE_CHUNK])
        return Answer(question, "It is 2,517.12 [inv.pdf, page 1].", [INVOICE_CHUNK])

    return ask


def test_full_run_scores_and_counts_tokens(monkeypatch):
    monkeypatch.setattr(runner, "ask", fake_ask(300))
    results, stopped = asyncio.run(runner.run_all([TOTAL_DUE, VAT], 5, "ws", retrieval_only=False))
    assert stopped is None
    assert [r.verdict.passed for r in results] == [True, True]
    assert [r.tokens for r in results] == [300, 300]


def test_retrieval_only_skips_no_answer_questions_and_the_llm(monkeypatch):
    async def fake_retrieve(query, top_k, dataset):
        return [INVOICE_CHUNK]

    async def must_not_run(*args, **kwargs):
        raise AssertionError("the model must not be called")

    monkeypatch.setattr(runner, "retrieve", fake_retrieve)
    monkeypatch.setattr(runner, "ask", must_not_run)
    results, _ = asyncio.run(runner.run_all([TOTAL_DUE, VAT], 5, "ws", retrieval_only=True))
    assert [r.question.id for r in results] == ["s03"] and results[0].verdict.passed


def test_an_error_is_recorded_and_the_run_continues(monkeypatch):
    async def broken_ask(question, top_k, dataset, budget):
        raise RuntimeError("boom")

    monkeypatch.setattr(runner, "ask", broken_ask)
    results, stopped = asyncio.run(runner.run_all([TOTAL_DUE, VAT], 5, "ws", retrieval_only=False))
    assert stopped is None and [r.verdict.cause for r in results] == ["error", "error"]


def test_a_used_up_session_budget_stops_the_run(monkeypatch):
    async def ask_over_budget(question, top_k, dataset, budget):
        budget.limit, budget.used = 10, 10
        budget.check()

    monkeypatch.setattr(runner, "ask", ask_over_budget)
    results, stopped = asyncio.run(runner.run_all([TOTAL_DUE, VAT], 5, "ws", retrieval_only=False))
    assert results == [] and "tokens this session" in stopped


def test_per_correct_handles_missing_values():
    assert runner.per_correct(1.0, 4) == 0.25
    assert runner.per_correct(None, 4) is None
    assert runner.per_correct(1.0, 0) is None


def test_record_report_and_save(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "ask", fake_ask(100))
    results, _ = asyncio.run(runner.run_all([TOTAL_DUE, VAT], 5, "ws", retrieval_only=False))
    measured = {"local_kwh": 0.002, "wall_s": 12.5, "est_llm_wh": None, "git": "abc1234", "git_dirty": False}
    record = runner.build_run_record(results, None, measured, 5, "ws", False)

    assert record["correct"] == 2 and record["accuracy"] == 1.0
    assert record["by_type"] == {"table": [1, 1], "no_answer": [1, 1]}
    assert record["local_wh"] == 2.0 and record["local_wh_per_correct"] == 1.0
    assert record["tokens"] == 200 and record["git"] == "abc1234"

    report = runner.format_report(record)
    assert "overall    2/2  (100%)" in report and "Failures" not in report

    path = runner.save_run(record, tmp_path / "runs")
    assert path.exists() and path.name.startswith("run_")