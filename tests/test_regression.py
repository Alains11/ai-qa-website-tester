"""Regression trigger intake from operate traces via cadence logic."""

from datetime import datetime, time, timezone
from pathlib import Path

import pytest

from qa_agent.regression import intake_regression_trigger
from qa_agent.schedule import CadenceConfig, RunRecord, Slot
from qa_agent.traces import emit_trace, make_trace

# Wednesday 2026-12-30; daily slot at noon, stuck after 30 minutes.
CONFIG = CadenceConfig(
    slots=[Slot(name="midday", at=time(12, 0), url="http://localhost:3000", goal="Verify")]
)
INSTANCE = "midday@2026-12-30"


def _operate(**payload: object) -> dict:
    return make_trace(
        "atelier-concept-website",
        "operate",
        "deploy.completed",
        payload=payload or {"url": "https://staging.example.com", "goal": "Regression"},
        timestamp="2026-12-30T12:05:00Z",
    )


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 30, hour, minute, tzinfo=timezone.utc)


def test_operate_trace_no_config_runs_now() -> None:
    decision = intake_regression_trigger(_operate(), now=_at(9))
    assert decision.action == "run_now"
    assert decision.url == "https://staging.example.com"
    assert decision.goal == "Regression"
    assert decision.trace_id


def test_non_operate_traces_ignored() -> None:
    for pillar in ("verify", "govern"):
        trace = make_trace("repo", pillar, "finding.reported", timestamp="2026-12-30T12:00:00Z")
        decision = intake_regression_trigger(trace, config=CONFIG, now=_at(12, 5))
        assert decision.action == "ignore_non_operate"
        assert decision.trace_id == trace["trace_id"]


def test_invalid_trace_raises_not_ignored() -> None:
    trace = _operate()
    trace["pillar"] = "bogus"
    with pytest.raises(ValueError):
        intake_regression_trigger(trace, now=_at(12, 5))


def test_due_slot_runs_now() -> None:
    decision = intake_regression_trigger(_operate(), config=CONFIG, runs=[], now=_at(12, 5))
    assert decision.action == "run_now"
    assert decision.slot == "midday"
    assert decision.instance == INSTANCE


def test_missed_slot_runs_now_as_backup_catchup() -> None:
    # 45m after the slot with no run: schedule.evaluate says run_backup.
    decision = intake_regression_trigger(_operate(), config=CONFIG, runs=[], now=_at(12, 45))
    assert decision.action == "run_now"
    assert "missed" in decision.reason


def test_not_due_slot_schedules_for_slot_time() -> None:
    # Yesterday's slot completed, so there is no missed-slot catch-up.
    runs = [RunRecord("midday", "midday@2026-12-29", "completed")]
    decision = intake_regression_trigger(_operate(), config=CONFIG, runs=runs, now=_at(11))
    assert decision.action == "schedule"
    assert decision.scheduled_for == _at(12)
    assert decision.instance == INSTANCE


def test_completed_today_schedules_next_occurrence() -> None:
    runs = [RunRecord("midday", INSTANCE, "completed", completed_at=_at(12, 10))]
    decision = intake_regression_trigger(_operate(), config=CONFIG, runs=runs, now=_at(13))
    assert decision.action == "schedule"
    assert decision.scheduled_for == datetime(2026, 12, 31, 12, tzinfo=timezone.utc)
    assert decision.instance == "midday@2026-12-31"


def test_weekday_slot_not_today_schedules_next_occurrence() -> None:
    config = CadenceConfig(slots=[Slot(name="fri", at=time(19, 0), weekdays=(4,))])
    decision = intake_regression_trigger(_operate(), config=config, runs=[], now=_at(13))
    assert decision.action == "schedule"
    # Wed 2026-12-30 -> Fri 2027-01-01 19:00 UTC.
    assert decision.scheduled_for == datetime(2027, 1, 1, 19, tzinfo=timezone.utc)


@pytest.mark.parametrize("status", ["running", "queued"])
def test_active_run_skips_duplicate_never_parallel(status: str) -> None:
    runs = [RunRecord("midday", INSTANCE, status, started_at=_at(12, 1))]
    decision = intake_regression_trigger(_operate(), config=CONFIG, runs=runs, now=_at(12, 5))
    assert decision.action == "skip_duplicate_active"
    assert decision.instance == INSTANCE
    assert "no parallel" in decision.reason


def test_stuck_active_run_still_never_parallel() -> None:
    # schedule.evaluate would say run_backup for a stuck run, but intake
    # must not start a parallel duplicate: cancel/expire it first.
    runs = [RunRecord("midday", INSTANCE, "running", started_at=_at(12, 1))]
    decision = intake_regression_trigger(_operate(), config=CONFIG, runs=runs, now=_at(12, 45))
    assert decision.action == "skip_duplicate_active"
    assert "cancel/expire" in decision.reason


def test_active_run_blocks_even_without_config() -> None:
    runs = [RunRecord("adhoc", "adhoc@2026-12-30", "running")]
    decision = intake_regression_trigger(_operate(), runs=runs, now=_at(9))
    assert decision.action == "skip_duplicate_active"


def test_already_processed_trace_skips_duplicate() -> None:
    trace = _operate()
    decision = intake_regression_trigger(
        trace, now=_at(12, 5), processed_trace_ids={trace["trace_id"]}
    )
    assert decision.action == "skip_duplicate_active"
    assert "already processed" in decision.reason


def test_payload_slot_and_url_goal_fallbacks() -> None:
    config = CadenceConfig(
        slots=[
            Slot(name="morning", at=time(9, 0)),
            Slot(name="midday", at=time(12, 0), url="http://slot.test", goal="Slot goal"),
        ]
    )
    trace = _operate(slot="midday")
    runs = [RunRecord("midday", "midday@2026-12-29", "completed")]
    decision = intake_regression_trigger(trace, config=config, runs=runs, now=_at(11))
    assert decision.action == "schedule"
    assert decision.slot == "midday"
    assert decision.url == "http://slot.test"
    assert decision.goal == "Slot goal"


def test_unknown_slot_raises() -> None:
    with pytest.raises(ValueError, match="unknown cadence slot"):
        intake_regression_trigger(_operate(slot="nope"), config=CONFIG, now=_at(12, 5))


def test_jsonl_path_consumes_latest_operate_trace(tmp_path: Path) -> None:
    path = tmp_path / "traces.jsonl"
    emit_trace(path, make_trace("repo", "verify", "finding.reported"))
    emit_trace(path, _operate(url="https://one.example.com"))
    emit_trace(path, _operate(url="https://two.example.com"))
    emit_trace(path, make_trace("repo", "govern", "eval.gated"))
    decision = intake_regression_trigger(path, now=_at(12, 5))
    assert decision.action == "run_now"
    assert decision.url == "https://two.example.com"
    # str paths work too.
    assert intake_regression_trigger(str(path), now=_at(12, 5)).action == "run_now"


def test_jsonl_path_without_operate_trace_ignored(tmp_path: Path) -> None:
    path = tmp_path / "traces.jsonl"
    emit_trace(path, make_trace("repo", "verify", "finding.reported"))
    decision = intake_regression_trigger(path, config=CONFIG, now=_at(12, 5))
    assert decision.action == "ignore_non_operate"
    empty = tmp_path / "empty.jsonl"
    empty.write_text("")
    assert intake_regression_trigger(empty, now=_at(12, 5)).action == "ignore_non_operate"
    assert intake_regression_trigger(tmp_path / "missing.jsonl").action == "ignore_non_operate"
