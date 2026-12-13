"""A cap on the tokens one process may spend on answers."""
from research import config


class SessionBudgetExceeded(RuntimeError):
    """The process has used its token allowance (SESSION_TOKEN_BUDGET in .env)."""


class TokenBudget:
    """Counts tokens and refuses new calls once the limit is reached. A limit of 0 means no cap."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.used = 0

    def check(self) -> None:
        """Raise before a call when the allowance is already used up."""
        if self.limit and self.used >= self.limit:
            raise SessionBudgetExceeded(
                f"Used {self.used} of {self.limit} tokens this session. "
                "Raise SESSION_TOKEN_BUDGET in .env if this is intended."
            )

    def add(self, tokens: int) -> None:
        self.used += tokens


SESSION_BUDGET = TokenBudget(config.SESSION_TOKEN_BUDGET)