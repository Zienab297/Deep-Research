import asyncio
import json

import pytest

from research import metrics


@pytest.fixture(autouse=True)
def tmp_log(tmp_path, monkeypatch):
    monkeypatch.setattr(metrics, "METRICS_DIR", tmp_path)
    monkeypatch.setattr(metrics, "RUNS_FILE", tmp_path / "runs.jsonl")
    for k in ("LLM_WH_PER_1K_INPUT_TOKENS", "LLM_WH_PER_1K_OUTPUT_TOKENS", "LLM_GCO2E_PER_KWH"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("METRICS_POWER_SECS", "0.5")
    monkeypatch.setenv("METRICS_SETTLE_SECS", "0.05")


def _last():
    lines = metrics.RUNS_FILE.read_text().strip().splitlines()
    return json.loads(lines[-1])


def test_record_has_core_fields_and_extras():
    with metrics.measure("unit", file="a.pdf") as m:
        metrics.COUNTER.success(1000, 200)
        metrics.COUNTER.failure()
        m.set(pages=3)
    rec = _last()
    assert rec["kind"] == "unit" and rec["file"] == "a.pdf" and rec["pages"] == 3
    assert rec["input_tokens"] == 1000 and rec["output_tokens"] == 200
    assert rec["llm_calls"] == 1 and rec["llm_failures"] == 1
    assert rec["wall_s"] >= 0
    assert "local_kwh" in rec and "git" in rec
    assert m.result == rec


def test_estimate_is_null_until_assumption_is_set():
    with metrics.measure("unit"):
        metrics.COUNTER.success(1000, 1000)
    rec = _last()
    assert rec["est_llm_wh"] is None and rec["est_llm_gco2e"] is None


def test_estimate_uses_env_assumption(monkeypatch):
    monkeypatch.setenv("LLM_WH_PER_1K_INPUT_TOKENS", "0.1")
    monkeypatch.setenv("LLM_WH_PER_1K_OUTPUT_TOKENS", "0.5")
    monkeypatch.setenv("LLM_GCO2E_PER_KWH", "400")
    with metrics.measure("unit"):
        metrics.COUNTER.success(2000, 1000)  # 0.2 + 0.5 = 0.7 Wh
    rec = _last()
    assert rec["est_llm_wh"] == pytest.approx(0.7)
    assert rec["est_llm_gco2e"] == pytest.approx(0.7 / 1000 * 400)


def test_counter_resets_between_calls():
    with metrics.measure("a"):
        metrics.COUNTER.success(500, 50)
    with metrics.measure("b"):
        pass
    assert _last()["input_tokens"] == 0


def test_error_is_recorded_and_reraised():
    with pytest.raises(ValueError):
        with metrics.measure("unit"):
            raise ValueError("boom")
    assert _last()["error"] == "ValueError"


def test_usage_parser_handles_object_and_dict():
    class U:
        prompt_tokens, completion_tokens = 7, 3

    class R:
        usage = U()

    assert metrics._usage(R()) == (7, 3)
    assert metrics._usage({"usage": {"prompt_tokens": 5, "completion_tokens": 2}}) == (5, 2)
    assert metrics._usage(object()) == (0, 0)


def test_async_measure_records_and_waits_for_late_reports():
    async def run():
        async with metrics.ameasure("unit_async", file="b.pdf") as m:
            async def late_report():
                await asyncio.sleep(0.01)
                metrics.COUNTER.success(40, 10)
            asyncio.get_running_loop().create_task(late_report())
            m.set(pages=2)
        return m

    m = asyncio.run(run())
    rec = _last()
    assert rec["kind"] == "unit_async" and rec["pages"] == 2
    assert rec["input_tokens"] == 40 and rec["output_tokens"] == 10
    assert m.result == rec
