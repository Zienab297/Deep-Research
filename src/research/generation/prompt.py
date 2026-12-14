"""What the model is told, and how retrieved chunks are laid out for it."""
from research.retrieval.citations import RetrievedChunk

NOT_FOUND = "not found in your documents"
UNKNOWN_SOURCE = "unknown source"

SYSTEM_PROMPT = (
    "You answer questions using only the document excerpts provided.\n"
    "Each excerpt starts with its source in square brackets, "
    "for example [report.pdf, page 2].\n"
    "Rules:\n"
    "1. Use only facts stated in the excerpts. Never use outside knowledge.\n"
    "2. After each fact, cite its source exactly as written in its brackets, "
    "for example [report.pdf, page 2].\n"
    "3. If the excerpts do not state the specific fact asked for, reply with exactly this "
    f"sentence and nothing else: {NOT_FOUND}\n"
    "An excerpt that merely mentions the same topic is not enough: if the number, name, "
    "date or address asked for is not written in the excerpts, use that sentence."
)


def format_excerpt(chunk: RetrievedChunk) -> str:
    """One excerpt: its source label in brackets, then the chunk text."""
    label = chunk.citation.label() if chunk.citation else UNKNOWN_SOURCE
    return f"[{label}]\n{chunk.text}"


def build_messages(question: str, chunks: list[RetrievedChunk]) -> list[dict]:
    """The chat messages that ask the question over the given excerpts."""
    excerpts = "\n\n".join(format_excerpt(chunk) for chunk in chunks)
    user_message = f"Excerpts:\n\n{excerpts}\n\nQuestion: {question}"
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]


def is_not_found(text: str) -> bool:
    """True when the reply is the exact not-found sentence (case and a final period ignored)."""
    return text.strip().rstrip(".").strip().lower() == NOT_FOUND