"""Turning retrieved chunks into a cited answer.

  prompt.py   the instructions and the message layout (pure Python, no network)
  budget.py   a cap on the tokens one process may spend, so a loop cannot run away
  answer.py   retrieval, then the streamed OpenRouter call, then the Answer

Import from the submodules, for example:

    from research.generation.answer import ask
"""