"""Retrieve, then answer from the retrieved chunks only, streamed from OpenRouter."""
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from research import config
from research.generation.budget import SESSION_BUDGET, TokenBudget
from research.generation.prompt import NOT_FOUND, build_messages, is_not_found
from research.retrieval.citations import RetrievedChunk
from research.retrieval.search import retrieve

import litellm

CHARS_PER_TOKEN = 4  # rough estimate, used only when the provider reports no usage


@dataclass(frozen=True)
class Answer:
    question: str
    text: str
    chunks: list[RetrievedChunk]  # what the model was shown

    @property
    def not_found(self) -> bool:
        return is_not_found(self.text)

    @property
    def sources(self) -> list[str]:
        """Citation labels of the chunks the model saw, without repeats, in order."""
        labels = [chunk.citation.label() for chunk in self.chunks if chunk.citation]
        return list(dict.fromkeys(labels))


def _estimate_tokens(messages: list[dict], reply: str) -> int:
    prompt_chars = sum(len(message["content"]) for message in messages)
    return (prompt_chars + len(reply)) // CHARS_PER_TOKEN


async def stream_completion(
    messages: list[dict], budget: TokenBudget = SESSION_BUDGET, **overrides
) -> AsyncIterator[str]:
    """The model's reply, piece by piece. Raises SessionBudgetExceeded when over budget.

    overrides go straight to litellm.acompletion (tests pass mock_response here).
    """
    budget.check()
    stream = await litellm.acompletion(
        model=f"openrouter/{config.GENERATION_MODEL}",
        messages=messages,
        api_base=config.GENERATION_ENDPOINT,
        api_key=config.OPENROUTER_API_KEY or None,
        max_tokens=config.ANSWER_MAX_TOKENS,
        temperature=0.0,
        stream=True,
        stream_options={"include_usage": True},
        **overrides,
    )

    reply = ""
    reported_tokens = 0
    async for part in stream:
        if part.choices and part.choices[0].delta.content:
            piece = part.choices[0].delta.content
            reply += piece
            yield piece
        usage = getattr(part, "usage", None)
        if usage:
            reported_tokens = usage.total_tokens
    budget.add(reported_tokens or _estimate_tokens(messages, reply))


async def ask(
    question: str,
    top_k: int = 5,
    dataset: str = config.DEFAULT_WORKSPACE,
    budget: TokenBudget = SESSION_BUDGET,
    on_token: Callable[[str], None] | None = None,
) -> Answer:
    """Answer the question from the top_k retrieved chunks.

    With nothing retrieved the model is not called and the answer is NOT_FOUND.
    on_token receives each piece of the reply as it streams.
    """
    chunks = await retrieve(question, top_k=top_k, dataset=dataset)
    if not chunks:
        return Answer(question, NOT_FOUND, [])

    reply = ""
    async for piece in stream_completion(build_messages(question, chunks), budget):
        reply += piece
        if on_token:
            on_token(piece)
    return Answer(question, reply.strip(), chunks)