# Document Deep Research Platform

Upload your own PDFs (papers, reports, invoices, scans), build a knowledge graph over them, and get cited, streamed answers. Every component is added only if it beats the baseline on a golden dataset.

**Status:** Sprint 1 (MVP baseline) in progress. See [[Sprints Plan]] for the plan.

---

## Problem

People spend hours reading long PDFs and pulling facts, especially from tables and image-based pages. Keyword search and single-shot RAG miss cross-document links and often garble table data. This project answers questions across a personal document set with trustworthy, cited output, and says "not found" instead of guessing.

## Objectives

1. Upload PDFs and ask questions across them.
2. Return accurate, cited answers, including values from tables and images.
3. Reply "not found in your documents" when the answer is not there.
4. Measure quality on a golden dataset before adding any component.
5. Keep each user's documents isolated and per-document cost under control.

## Features

|Feature|Stage|
|---|---|
|Search and answer with citations|MVP|
|Summarize (fixed template)|Sprint 2|
|Extract user-defined fields into a table|Sprint 3|
|Per-user isolation and quotas|Sprint 3|
|Related documents in your library|Later, optional|
|External search fallback (opt-in, labeled)|Later, optional|

---

## MVP Pipeline

```
PDF -> Page Analyzer -> [PyMuPDF4LLM (text + tables) | OCR (images + scanned pages)] -> Merge by Page -> Markdown
    -> Cognee (add, cognify) -> retrieval -> GPT-4o (streamed answer or "not found") -> golden set score
```

PyMuPDF4LLM and OCR run side by side because most PDFs mix text pages with embedded images. OCR runs only on pages with images or little extractable text.

### In scope (MVP)

- PDF upload and ingestion (text, tables, images)
- Knowledge graph and retrieval through Cognee
- Single-call synthesis with streaming and a "not found" response
- API with upload and ask endpoints
- Golden dataset and scripted evaluation

### Out of scope (later sprints)

- Jev routing model, structured table store
- Summarize and extract
- Multi-agent research loop
- Auth, per-user isolation, quotas
- Web frontend and job queue
- Langfuse tracing and metrics
- Cloud deployment and CI/CD

---

## Planned Architecture

|Zone|Components|
|---|---|
|Ingestion|Page analyzer, PyMuPDF4LLM and OCR (Tesseract) in parallel, merge by page|
|Routing|Jev router (tags and scores, never drops documents)|
|Knowledge layer|Cognee (relational, vector, graph stores), table store|
|Deep research agent|Clarify, brief, supervisor, parallel researchers, context budget, streaming writer|
|Web app|Next.js frontend, FastAPI backend, auth, job queue|
|Evaluation and observability|Golden dataset, Langfuse tracing|

---

## Repo Layout

```
Deep-Research/
├── app/
│   ├── api/            # FastAPI backend
│   └── web/            # Next.js frontend
├── src/research/
│   ├── ingestion/
│   ├── routing/
│   ├── knowledge/
│   ├── agent/
│   ├── config.py
│   └── schemas.py
├── eval/
│   ├── golden/
│   ├── metrics/
│   └── run_eval.py
├── tests/
├── infra/
├── notebooks/
├── .env.example
└── pyproject.toml
```

Only the folders needed for the current sprint are built. The MVP currently uses a flat layout: `core.py`, `api.py`, `run_eval.py`.

---

## Branching and Workflow

**Principle:** `main` always runs and always passes the eval. Components that must earn their place get their own `exp/` branch, and are merged only if the numbers justify it.

### Branch types

|Prefix|Use|Merge rule|
|---|---|---|
|`main`|Stable line. No direct commits.|Pull request only|
|`chore/`|Setup, tooling, repo hygiene|Pull request|
|`feat/`|Planned work, one branch per day or small group of days|Pull request, tests pass, eval re-run if retrieval, answers, or ingestion changed|
|`exp/`|Components under test (provider comparison, table index, router, research loop)|Merge only if it wins on accuracy, tokens, time, or energy, net of its own cost. Otherwise leave unmerged and record the numbers in `PROCESS_LOG.md`|
|`release/`|Final evaluation and docs|Pull request, then tag|

### Branches by sprint

|Branch|Days|Contents|Merge condition|
|---|---|---|---|
|`chore/day0-setup`|0|PROCESS_LOG.md, metrics schema, CodeCarbon wrapper, `.gitattributes`, env-driven `COGNEE_ROOT`, version pin|One logged call produces every metrics field|
|`exp/day1-provider-compare`|1|Groq vs OpenRouter ingestion test|Decision and numbers recorded|
|`feat/day1-ingestion`|1|Retry counting, daily-limit markers, caption check on real papers|One paper ingests with few retries|
|`feat/day2-retrieval`|2|`retrieval.py`, citation parser for `pages a-b \| section:` headers|Correct file and page citations|
|`feat/day3-answer`|3|`answer.py`, streaming, not-found short-circuit|Unanswerable questions get the exact reply|
|`feat/day4-eval-harness`|4|`run_eval.py`, figure questions, accuracy and Wh per type|One command prints scores and saves the run|
|`feat/day5-api`|5|FastAPI routes, baseline run, failure labels|Merge, then tag `baseline-v1`|
|`exp/day8-table-index`|8 to 9|Table parsing and `table_search`|Beats baseline on table questions per Wh|
|`exp/day10-router`|10 to 11|Jev router, light index|Wins on tokens, time, or energy, net of router cost|
|`feat/day12-summarize`|12|Summarize template, 3 eval checks|Checks pass|
|`exp/day14-research-loop`|14 to 18|LangGraph loop, caps, compression|Wins on accuracy per Wh for cross-document questions|
|`feat/day19-extract`|19|Extraction with source page per value|5 checks pass|
|`feat/day20-isolation`|20|Workspaces, quotas|Isolation tests pass|
|`feat/day21-discover-papers`|21|Paper search, cache, external label|Recent related papers returned|
|`feat/day22-discover-code`|22|GitHub MCP, property checks|Checks pass|
|`feat/day25-backend`|25 to 26|Routes, job queue, auth, storage backends|Isolation tests still pass|
|`feat/day27-frontend`|27 to 28|Web UI|Citations and streaming work|
|`feat/day29-containers`|29|Dockerfiles, compose, volumes|Fresh `docker compose up` works|
|`feat/day30-ci-gate`|30|Actions, eval and energy gate|Gate fails on a deliberate regression|
|`feat/day31-observability-deploy`|31|Traces, energy panel, cloud deploy|Live smoke test passes|
|`feat/day32-hardening`|32|Errors, limits, demo|None|
|`release/day33-final-eval`|33 to 34|Final eval, sustainability table, clean-checkout test|Tag `sprint-4`|

### Tags

`baseline-v1` (end of Day 5), then `sprint-1` to `sprint-4`. The CI regression gate (Day 30) compares against `baseline-v1`.

### Rules

1. Branch from the latest `main`, and keep branches to a few days.
2. Merge `main` into long-lived `exp/` branches weekly so they don't drift.
3. Every pull request carries its metrics row: accuracy, Wh per correct answer (measured and estimated kept separate), tokens, and latency.
4. Never merge an `exp/` branch without its numbers in the PR.
5. Commit messages state what changed and why, in the imperative.

### Start a new piece of work

```bash
git switch main && git pull
git switch -c feat/day2-retrieval
# work, commit, push
git push -u origin feat/day2-retrieval
```

---

## Setup

> To be filled in as the project develops.

### Prerequisites

- Python version: _TBD_
- API keys: _TBD_
- Tesseract installed: _TBD_

### Install

```bash
# TBD
```

### Environment variables

```bash
# TBD
```

---

## Running

> Add commands here as each piece works.

### Ingest documents

```bash
# TBD
```

### Start the API

```bash
# TBD
```

### Ask a question

```bash
# TBD
```

### Run the evaluation

```bash
# TBD
```

---

## Data

- **Test data:** arXiv subset, one narrow category, start with 10 PDFs. arXiv is test data, not the product scope.
- **Non-paper files:** at least one invoice, one report, one scanned document.
- **Sources:** arXiv API or OAI-PMH for PDFs (rate limited, check current terms, do not scrape). Kaggle arXiv metadata only to choose the subset.
- **Chosen category:** _TBD_
- **Golden set:** `eval/golden/questions.jsonl`, 15 to 20 questions covering single-document facts, table values, image-only values, cross-document comparisons, and no-answer questions.

---

## Evaluation

|Run|Date|Pipeline version|Score|Table score|Image score|No-answer score|Notes|
|---|---|---|---|---|---|---|---|
|Baseline|_TBD_|Sprint 1|_TBD_|_TBD_|_TBD_|_TBD_||

Failure causes are labeled per run: retrieval miss, table garbled, OCR error, synthesis error, or answer given for an unanswerable question.

---

## Process Log

> One line per meaningful step or decision, newest first.

- _TBD_

---

## Known Risks

|Risk|Mitigation|
|---|---|
|Cognify is slow and costly at scale|Start with 10 documents, extrapolate, cap count, add quotas|
|Tables garbled in markdown|Track table accuracy separately, add a table store in Sprint 2|
|OCR reads text in images but not charts|Note the limit, consider a vision model later|
|Cognee API changes between versions|Pin the version and inspect result shapes|
|Tuning only to academic papers|Include invoices, reports, and scans in the golden set|
|Answers guessed when nothing is found|Explicit "not found" rule and no-answer eval questions|
|Cross-user data leakage|Per-user datasets and isolation tests before any public launch|

---
