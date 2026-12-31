"""Scheduled verification cadence with stuck-check and backup runner.

Shop-style posting logic applied to QA runs: each slot fires at a set
weekday/time, a stuck-check flags runs not completed X minutes after
their slot, and a backup runner is triggered only when the primary run
is missed or stuck -- never in parallel with an active run for the
same slot instance.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any

WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
ACTIVE = {"running", "queued"}


@dataclass(frozen=True)
class Slot:
    name: str
    at: time
    weekdays: tuple[int, ...] = tuple(range(7))  # default daily
    url: str = ""
    goal: str = "Scheduled verification"
    stuck_after_minutes: int = 30

    def instance_key(self, day: datetime) -> str:
        return f"{self.name}@{day.date().isoformat()}"

    def scheduled_for(self, day: datetime) -> datetime:
        return datetime.combine(day.date(), self.at, tzinfo=day.tzinfo)

    def occurs_on(self, day: datetime) -> bool:
        return day.weekday() in self.weekdays


@dataclass
class RunRecord:
    slot: str
    instance: str  # Slot.instance_key
    status: str  # queued|running|completed|failed
    started_at: datetime | None = None
    completed_at: datetime | None = None
    runner: str = "primary"  # primary|backup

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> RunRecord:
        def parse(key: str) -> datetime | None:
            value = raw.get(key)
            return datetime.fromisoformat(value) if value else None

        return cls(
            slot=str(raw["slot"]),
            instance=str(raw["instance"]),
            status=str(raw.get("status", "queued")),
            started_at=parse("started_at"),
            completed_at=parse("completed_at"),
            runner=str(raw.get("runner", "primary")),
        )


@dataclass
class Decision:
    slot: str
    instance: str
    action: str  # run_primary|run_backup|wait|skip_active|done|not_due
    reason: str


@dataclass
class CadenceConfig:
    slots: list[Slot] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> CadenceConfig:
        slots = []
        for item in raw.get("slots", []):
            days = item.get("weekdays", ["mon", "tue", "wed", "thu", "fri", "sat", "sun"])
            slots.append(
                Slot(
                    name=str(item["name"]),
                    at=time.fromisoformat(str(item["at"])),
                    weekdays=tuple(WEEKDAYS[str(d).lower()[:3]] for d in days),
                    url=str(item.get("url", "")),
                    goal=str(item.get("goal", "Scheduled verification")),
                    stuck_after_minutes=int(item.get("stuck_after_minutes", 30)),
                )
            )
        return cls(slots=slots)

    @classmethod
    def load(cls, path: Path) -> CadenceConfig:
        return cls.from_dict(json.loads(path.read_text()))


def load_runs(path: Path) -> list[RunRecord]:
    if not path.exists():
        return []
    return [RunRecord.from_dict(item) for item in json.loads(path.read_text())]


def evaluate(config: CadenceConfig, runs: list[RunRecord], now: datetime) -> list[Decision]:
    """Decide per slot occurring today (and yesterday, for late stuck-checks)."""
    decisions: list[Decision] = []
    for slot in config.slots:
        for day in (now - timedelta(days=1), now):
            if not slot.occurs_on(day):
                continue
            scheduled = slot.scheduled_for(day)
            if day.date() == now.date() and now < scheduled:
                decisions.append(
                    Decision(slot.name, slot.instance_key(day), "not_due", "slot not reached")
                )
                continue
            if day.date() < now.date() and now - scheduled > timedelta(days=1):
                continue
            decisions.append(_decide(slot, day, scheduled, runs, now))
    return decisions


def _decide(
    slot: Slot, day: datetime, scheduled: datetime, runs: list[RunRecord], now: datetime
) -> Decision:
    instance = slot.instance_key(day)
    mine = [r for r in runs if r.instance == instance]
    if any(r.status == "completed" for r in mine):
        return Decision(slot.name, instance, "done", "run completed")
    active = [r for r in mine if r.status in ACTIVE]
    stuck_deadline = scheduled + timedelta(minutes=slot.stuck_after_minutes)
    if active:
        started = min((r.started_at or scheduled) for r in active)
        if now > stuck_deadline and started <= stuck_deadline:
            # Primary stuck: backup may take over, but never parallel --
            # caller must cancel/expire the active run first.
            return Decision(
                slot.name,
                instance,
                "run_backup",
                f"stuck: active since {started.isoformat()}, "
                f"not completed {slot.stuck_after_minutes}m after slot; "
                "cancel active run before backup (no parallel duplicates)",
            )
        return Decision(slot.name, instance, "skip_active", "run already active; no duplicate")
    if now > stuck_deadline:
        return Decision(
            slot.name,
            instance,
            "run_backup",
            f"missed: no run {slot.stuck_after_minutes}m after slot",
        )
    return Decision(slot.name, instance, "run_primary", "slot due, no run yet")
