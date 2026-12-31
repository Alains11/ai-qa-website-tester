"""Cadence slots, stuck-check, backup trigger, no parallel duplicates."""

from datetime import datetime, time, timezone

from qa_agent.cli import main
from qa_agent.schedule import CadenceConfig, RunRecord, Slot, evaluate

NOW = datetime(2026, 12, 30, 12, 45, tzinfo=timezone.utc)  # Wednesday
SLOT = Slot(name="midday", at=time(12, 0), stuck_after_minutes=30)
CONFIG = CadenceConfig(slots=[SLOT])
INSTANCE = "midday@2026-12-30"


def actions(runs: list[RunRecord], now: datetime = NOW) -> dict[str, str]:
    return {d.instance: d.action for d in evaluate(CONFIG, runs, now)}


def test_due_slot_no_run_runs_primary() -> None:
    now = datetime(2026, 12, 30, 12, 5, tzinfo=timezone.utc)
    assert actions([], now)[INSTANCE] == "run_primary"


def test_not_due_before_slot() -> None:
    now = datetime(2026, 12, 30, 11, 0, tzinfo=timezone.utc)
    assert actions([], now)[INSTANCE] == "not_due"


def test_missed_slot_triggers_backup() -> None:
    assert actions([])[INSTANCE] == "run_backup"  # 45m after, stuck_after=30


def test_active_run_never_parallel_duplicate() -> None:
    run = RunRecord("midday", INSTANCE, "running", started_at=NOW.replace(minute=35))
    assert actions([run])[INSTANCE] == "skip_active"


def test_stuck_active_run_triggers_backup_with_cancel_note() -> None:
    run = RunRecord("midday", INSTANCE, "running", started_at=NOW.replace(minute=1))
    decision = [d for d in evaluate(CONFIG, [run], NOW) if d.instance == INSTANCE][0]
    assert decision.action == "run_backup"
    assert "no parallel" in decision.reason


def test_completed_run_is_done() -> None:
    run = RunRecord("midday", INSTANCE, "completed", completed_at=NOW)
    assert actions([run])[INSTANCE] == "done"


def test_weekday_filter_and_config_parse() -> None:
    config = CadenceConfig.from_dict(
        {"slots": [{"name": "fri", "at": "19:00", "weekdays": ["fri"], "stuck_after_minutes": 15}]}
    )
    assert config.slots[0].weekdays == (4,)
    assert all(d.slot != "fri" for d in evaluate(config, [], NOW))  # Wed: no Fri slot


def test_cli_schedule_check(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    config = tmp_path / "cadence.json"
    config.write_text('{"slots": [{"name": "midday", "at": "12:00"}]}')
    rc = main(
        [
            "schedule",
            "--config",
            str(config),
            "--state",
            str(tmp_path / "state.json"),
            "--now",
            "2026-12-30T12:45:00+00:00",
        ]
    )
    assert rc == 0
    assert "run_backup" in capsys.readouterr().out
