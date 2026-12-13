import asyncio

import pytest

from research.generation import answer
from research.generation.budget import SessionBudgetExceeded, TokenBudget
from research.generation.prompt import NOT_FOUND
from research.retrieval.citations import parse_chunk

INVOICE = parse_chunk("[source: inv.pdf | page 1]\nTotal due: 2,517.12 USD.")
MESSAGES = [{"role": "user", "content": "x" * 400}]


def collect(stream) -> str:
    async def run():
        return "".join([piece async for piece in stream])

    return asyncio.run(run())


def test_stream_returns_the_reply_and_counts_tokens():
    budget = TokenBudget(limit=10_000)
    reply = collect(
        answer.stream_completion(MESSAGES, budget, mock_response="Total is 2,517.12 [inv.pdf, page 1].")
    )
    assert reply == "Total is 2,517.12 [inv.pdf, page 1]."
    assert budget.used > 0


def test_stream_refuses_when_the_budget_is_used_up():
    budget = TokenBudget(limit=10)
    budget.add(10)
    with pytest.raises(SessionBudgetExceeded):
        collect(answer.stream_completion(MESSAGES, budget, mock_response="never sent"))


def patch_retrieval(monkeypatch, chunks):
    async def fake_retrieve(question, top_k, dataset):
        return chunks

    monkeypatch.setattr(answer, "retrieve", fake_retrieve)


def test_ask_with_nothing_retrieved_skips_the_model(monkeypatch):
    patch_retrieval(monkeypatch, [])

    async def must_not_run(*args, **kwargs):
        raise AssertionError("the model must not be called")
        yield  # makes this an async generator

    monkeypatch.setattr(answer, "stream_completion", must_not_run)
    result = asyncio.run(answer.ask("anything"))
    assert result.text == NOT_FOUND and result.not_found and result.chunks == []


def test_ask_streams_pieces_and_returns_the_full_answer(monkeypatch):
    patch_retrieval(monkeypatch, [INVOICE])

    async def fake_stream(messages, budget):
        for piece in ["Total ", "is 2,517.12 ", "[inv.pdf, page 1]."]:
            yield piece

    monkeypatch.setattr(answer, "stream_completion", fake_stream)
    seen = []
    result = asyncio.run(answer.ask("total?", on_token=seen.append))
    assert seen == ["Total ", "is 2,517.12 ", "[inv.pdf, page 1]."]
    assert result.text == "Total is 2,517.12 [inv.pdf, page 1]."
    assert result.sources == ["inv.pdf, page 1"] and not result.not_found