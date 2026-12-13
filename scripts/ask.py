"""Ask one question and stream the cited answer.

  python scripts/ask.py "What is the total due on the invoice?"
  python scripts/ask.py "When does the lease renew?" --top 5

Needs ingested documents and OPENROUTER_API_KEY in .env. Prints the answer as it
streams, the sources the model was shown, and the tokens the question cost.
"""
import argparse
import asyncio

from research import config  # loads .env, must come before cognee
from research import metrics
from research.generation.answer import ask


def print_piece(piece: str) -> None:
    print(piece, end="", flush=True)


async def main(question: str, top: int, dataset: str) -> None:
    async with metrics.ameasure("ask", question=question) as measurement:
        answer = await ask(question, top_k=top, dataset=dataset, on_token=print_piece)
        measurement.set(chunks=len(answer.chunks), not_found=answer.not_found)

    print("\n\nSources shown to the model:")
    for label in answer.sources:
        print(f"  {label}")
    result = measurement.result
    print(f"\ntokens: {result['input_tokens']} in, {result['output_tokens']} out, "
          f"{result['wall_s']} s")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("question")
    parser.add_argument("--top", type=int, default=5, help="chunks to retrieve")
    parser.add_argument("--dataset", default=config.DEFAULT_WORKSPACE)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    asyncio.run(main(args.question, args.top, args.dataset))