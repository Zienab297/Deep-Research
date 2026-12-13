import pytest

from research.generation.budget import SessionBudgetExceeded, TokenBudget


def test_calls_are_allowed_below_the_limit():
    budget = TokenBudget(limit=100)
    budget.add(99)
    budget.check()


def test_a_used_up_budget_refuses_the_next_call():
    budget = TokenBudget(limit=100)
    budget.add(100)
    with pytest.raises(SessionBudgetExceeded):
        budget.check()


def test_limit_zero_means_no_cap():
    budget = TokenBudget(limit=0)
    budget.add(10_000_000)
    budget.check()