"""Per-call metrics: tokens, retries, time, and energy.

Usage (one measured call at a time, not nested or concurrent):

    from research import metrics

    async with metrics.ameasure("ingest", file="paper.pdf") as m:   # async code
        stats = await store.ingest_document(path)
        m.set(pages=stats["pages"], status=stats["status"])
    with metrics.measure("eval_q", id="s03") as m:                  # sync code
        ...
    print(m.result)          # the same dict that was appended to the log

Every call appends one JSON line to data/metrics/runs.jsonl.

Two kinds of energy, never added together:
  local_kwh / local_gco2e      MEASURED by CodeCarbon on this machine
  est_llm_wh / est_llm_gco2e   ESTIMATED from tokens x the assumption in .env
                               (LLM_WH_PER_1K_*), because the LLM runs remotely.
The estimate stays null until the assumption is set. Record its source in
PROCESS_LOG.md, Assumptions.

Tokens and retries come from LiteLLM callbacks (Cognee calls LiteLLM). Every
failed LLM attempt counts as one failure, so llm_failures is the retry count.
Check once against a real run that the numbers match the provider's usage page.

Short calls are measured coarsely: CodeCarbon samples power every
METRICS_POWER_SECS (default 1 s). For per-question energy, prefer measuring a
whole eval run and dividing, and use per-call values for ingestion.
"""
import asyncio
import json
import os
import subprocess
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone

from research import config

METRICS_DIR = config.DATA_DIR / "metrics"
RUNS_FILE = METRICS_DIR / "runs.jsonl"


# ------------------------------------------------------------------ tokens
class _Counter:
    """Thread-safe totals for the call currently being measured."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.input_tokens = 0
            self.output_tokens = 0
            self.calls = 0
            self.failures = 0

    def success(self, input_tokens: int, output_tokens: int) -> None:
        with self._lock:
            self.calls += 1
            self.input_tokens += input_tokens
            self.output_tokens += output_tokens

    def failure(self) -> None:
        with self._lock:
            self.failures += 1


COUNTER = _Counter()
_registered = False


def _usage(response_obj) -> tuple[int, int]:
    u = getattr(response_obj, "usage", None)
    if u is None and isinstance(response_obj, dict):
        u = response_obj.get("usage")
    if u is None:
        return 0, 0
    get = u.get if isinstance(u, dict) else (lambda k, d=0: getattr(u, k, d))
    return int(get("prompt_tokens", 0) or 0), int(get("completion_tokens", 0) or 0)


def register_litellm() -> bool:
    """Hook token and failure counting into LiteLLM. Safe to call repeatedly.
    Returns False when litellm is not installed."""
    global _registered
    if _registered:
        return True
    try:
        import litellm
        from litellm.integrations.custom_logger import CustomLogger
    except ImportError:
        return False

    def _skip(kwargs) -> bool:  # embeddings are not LLM generation tokens
        return "embedding" in str((kwargs or {}).get("call_type", ""))

    class _Logger(CustomLogger):
        def log_success_event(self, kwargs, response_obj, start_time, end_time):
            if not _skip(kwargs):
                COUNTER.success(*_usage(response_obj))

        def log_failure_event(self, kwargs, response_obj, start_time, end_time):
            if not _skip(kwargs):
                COUNTER.failure()

        async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
            self.log_success_event(kwargs, response_obj, start_time, end_time)

        async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
            self.log_failure_event(kwargs, response_obj, start_time, end_time)

    litellm.callbacks.append(_Logger())
    _registered = True
    return True


# ------------------------------------------------------------------ energy
def _env_float(name: str):
    raw = os.getenv(name, "").strip()
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def estimate_llm(input_tokens: int, output_tokens: int) -> dict:
    """Estimated LLM energy from tokens. Nulls when the assumption is unset."""
    wh_in = _env_float("LLM_WH_PER_1K_INPUT_TOKENS")
    wh_out = _env_float("LLM_WH_PER_1K_OUTPUT_TOKENS")
    if wh_in is None or wh_out is None:
        return {"est_llm_wh": None, "est_llm_gco2e": None}
    wh = input_tokens / 1000 * wh_in + output_tokens / 1000 * wh_out
    g_per_kwh = _env_float("LLM_GCO2E_PER_KWH")
    gco2e = wh / 1000 * g_per_kwh if g_per_kwh is not None else None
    return {"est_llm_wh": round(wh, 6),
            "est_llm_gco2e": None if gco2e is None else round(gco2e, 6)}


def _make_tracker():
    """CodeCarbon tracker, or None if it is not installed or cannot start."""
    try:
        from codecarbon import EmissionsTracker

        kw = dict(
            project_name="research",
            measure_power_secs=float(os.getenv("METRICS_POWER_SECS", "1")),
            output_methods=[],  # we write our own log
            log_level="error",
            allow_multiple_runs=True,
        )
        country = os.getenv("CARBON_COUNTRY_ISO", "").strip()
        if country:
            kw["country_iso_code"] = country
        return EmissionsTracker(**kw)
    except Exception:
        return None


def _git_state() -> dict:
    def run(*a):
        return subprocess.run(["git", *a], cwd=config.REPO_ROOT, capture_output=True,
                              text=True, timeout=5).stdout.strip()
    try:
        return {"git": run("rev-parse", "--short", "HEAD"),
                "git_dirty": bool(run("status", "--porcelain"))}
    except Exception:
        return {"git": None, "git_dirty": None}


# ------------------------------------------------------------------- measure
class Measurement:
    """One measured call. Use measure() or ameasure(), not this class directly."""

    def __init__(self, kind: str, meta: dict) -> None:
        self.fields: dict = {"kind": kind, **meta}
        self.result: dict = {}
        self._tracker = None
        self._registered = False
        self._t0 = 0.0

    def set(self, **kw) -> None:
        """Attach extra fields (pages, correct, status, ...) to the record."""
        self.fields.update(kw)

    def _start(self) -> None:
        self._registered = register_litellm()
        COUNTER.reset()
        self._tracker = _make_tracker()
        if self._tracker is not None:
            try:
                self._tracker.start()
            except Exception:
                self._tracker = None
        self._t0 = time.perf_counter()

    def _finish(self) -> None:
        wall = time.perf_counter() - self._t0
        local_kwh = local_gco2e = None
        if self._tracker is not None:
            try:
                kg = self._tracker.stop()
                data = self._tracker.final_emissions_data
                local_kwh = round(float(data.energy_consumed), 9)
                local_gco2e = round(float(kg) * 1000, 6) if kg is not None else None
            except Exception:
                pass
        in_t, out_t = COUNTER.input_tokens, COUNTER.output_tokens
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **self.fields,
            "provider": os.getenv("LLM_PROVIDER"),
            "model": os.getenv("LLM_MODEL"),
            **_git_state(),
            "wall_s": round(wall, 3),
            "input_tokens": in_t,
            "output_tokens": out_t,
            "llm_calls": COUNTER.calls,
            "llm_failures": COUNTER.failures,
            "token_counting": "litellm" if self._registered else "off",
            "local_kwh": local_kwh,
            "local_gco2e": local_gco2e,
            **estimate_llm(in_t, out_t),
        }
        METRICS_DIR.mkdir(parents=True, exist_ok=True)
        with RUNS_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        self.result = rec


@contextmanager
def measure(kind: str, **meta):
    """Measure one synchronous call and append a record to the log."""
    m = Measurement(kind, meta)
    m._start()
    try:
        yield m
    except BaseException as e:
        m.fields["error"] = type(e).__name__
        raise
    finally:
        m._finish()


@asynccontextmanager
async def ameasure(kind: str, **meta):
    """Same as measure() for async code. LiteLLM reports usage from background
    tasks, so this waits METRICS_SETTLE_SECS (default 1) for the last reports
    before reading the totals."""
    m = Measurement(kind, meta)
    m._start()
    try:
        yield m
    except BaseException as e:
        m.fields["error"] = type(e).__name__
        raise
    finally:
        await asyncio.sleep(float(os.getenv("METRICS_SETTLE_SECS", "1")))
        m._finish()
