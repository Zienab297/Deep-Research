# Process Log

Every decision, assumption, and result gets an entry, with numbers. An `exp/` branch that is
not merged still gets its entry here, so the evidence survives.

Entry format: `ID | date | branch | what | numbers | decision`

## Decisions

| ID | Date | Branch | Decision | Numbers / evidence | Status |
|---|---|---|---|---|---|
| D-001 | | `exp/day1-provider-compare` | LLM provider: Groq vs OpenRouter (paid models, not `:free`) | retries, tokens, time, cost per paper, estimated Wh | pending |
| D-002 | | `chore/day0-setup` | Cognee version: `pyproject.toml` pins 1.6.2, `store.py` says tested on 1.4.0.dev4 | | pending |
| D-003 | | `feat/day1-ingestion` | Daily-limit markers in `store.py` were written for Groq errors; confirm against the first real OpenRouter error | error text seen: | pending |

## Assumptions

| ID | Assumption | Value | Source | Date | Uncertainty |
|---|---|---|---|---|---|
| A-001 | LLM energy per 1000 input tokens (Wh), model class: | | | | |
| A-002 | LLM energy per 1000 output tokens (Wh), same model class | | | | |
| A-003 | Grid intensity for estimated gCO2e (g per kWh), optional | | | | |
| A-004 | `MIN_PAGE_CHARS = 20` (chosen arbitrarily, see `config.py`) | 20 | none | | revisit after the baseline |

Rules: one value per assumption for the whole project. Set A-001 to A-003 in `.env`
(`LLM_WH_PER_1K_INPUT_TOKENS`, `LLM_WH_PER_1K_OUTPUT_TOKENS`, `LLM_GCO2E_PER_KWH`). Until they
are set, `est_llm_wh` stays null in the metrics log. Measured (CodeCarbon) and estimated
(tokens) energy are never added together.

## Results

Metrics log: `data/metrics/runs.jsonl` (one JSON line per measured call). Fields: tokens,
`llm_calls`, `llm_failures` (retry count), `wall_s`, `local_kwh` and `local_gco2e` (measured),
`est_llm_wh` and `est_llm_gco2e` (estimated), model, git commit.

### Day 0: setup check

- [ ] One measured call writes every field, with `token_counting` = `litellm`
- [ ] Token totals match the provider's usage page for the same call (note the difference):

### Day 1: first paper ingestion

- Paper:
- Retries ("Retrying cognee" lines vs `llm_failures`):
- `LLM_INSTRUCTOR_MODE` variants tried and counts:
- Page-4 box inspection and caption fallback finding:
- Tokens in/out, time, local kWh, estimated Wh:
