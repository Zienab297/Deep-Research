from research.generation.prompt import (
    NOT_FOUND,
    SYSTEM_PROMPT,
    UNKNOWN_SOURCE,
    build_messages,
    is_not_found,
)
from research.retrieval.citations import parse_chunk

INVOICE = parse_chunk("[source: inv.pdf | page 1 | section: Totals]\nTotal due: 2,517.12 USD.")
HEADERLESS = parse_chunk("text without a header")


def test_messages_have_system_rules_and_the_question():
    messages = build_messages("What is the total due?", [INVOICE])
    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[0]["content"] == SYSTEM_PROMPT
    assert messages[1]["content"].endswith("Question: What is the total due?")


def test_each_excerpt_starts_with_its_citation_label():
    user_message = build_messages("q", [INVOICE])[1]["content"]
    assert "[inv.pdf, page 1]\nTotal due: 2,517.12 USD." in user_message


def test_chunk_without_citation_is_labelled_unknown():
    user_message = build_messages("q", [HEADERLESS])[1]["content"]
    assert f"[{UNKNOWN_SOURCE}]\ntext without a header" in user_message


def test_system_prompt_states_the_exact_not_found_sentence():
    assert NOT_FOUND in SYSTEM_PROMPT


def test_is_not_found_ignores_case_and_a_final_period():
    assert is_not_found("not found in your documents")
    assert is_not_found("  Not found in your documents.  ")


def test_is_not_found_rejects_real_answers():
    assert not is_not_found("The total is 2,517.12 [inv.pdf, page 1].")
    assert not is_not_found("not found in your documents, but the total might be 2,517.12")


def test_system_prompt_says_a_related_topic_is_not_enough():
    assert "merely mentions the same topic" in SYSTEM_PROMPT