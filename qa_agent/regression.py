"""Regression trigger intake: consume an *operate* trace, decide what to do.

An operate-pillar event (a deploy, a release, a content change, ...) is a
request to re-verify.  This module turns one such trace -- passed as a
dict or as a JSONL file path -- into a single decision, using the
cadence logic in :mod:`qa_agent.schedule` for timing:

- ``run_now``               operate trigger, due, nothing active
- ``schedule``              operate trigger, but the cadence slot is not
                            due yet (or today's slot already completed);
                            ``scheduled_for`` says when
- ``skip_duplicate_active`` a run is already queued/running (or this
                            exact trace was already processed) -- never
                            start a parallel duplicate, even if the
                            active run looks stuck; cancel/expire it first
- ``ignore_non_operate``    verify/govern traces (and empty files) are
                            not regression triggers

With no cadence config, an operate trigger runs now.  With a config,
the slot named by ``slot_name`` / ``payload["slot"]`` (else the first
slot) governs timing via :func:`qa_agent.schedule.evaluate`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from qa_agent.schedule import ACTIVE, CadenceConfig, RunRecord, Slot, evaluate
from qa_agent.traces import read_traces, validate_trace

RUN_NOW = "run_now"
SCHEDULE = "schedule"
SKIP_DUPLICATE_ACTIVE = "skip_duplicate_active"
IGNORE_NON_OPERATE = "ignore_non_operate"


@dataclass(frozen=True)
class RegressionDecision:
    action: str  # run_now|schedule|skip_duplicate_active|ignore_non_operate
    reason: str
    trace_id: str = ""
    slot: str = ""
    instance: str = ""
    scheduled_for: datetime | None = None
    url: str = ""
    goal: str = ""


def _next_occurrence(slot: Slot, now: datetime, *, after_today: bool = False) -> datetime:
    """Next datetime ``slot`` fires, strictly after ``now`` if due today is past."""
    for offset in range(0, 8):
        day = now + timedelta(days=offset)
        if offset == 0 and after_today:
            continue
        if slot.occurs_on(day):
            when = slot.scheduled_for(day)
            if when > now or offset > 0:
                return when
    # A slot with weekdays always recurs within a week; unreachable in practice.
    return slot.scheduled_for(now + timedelta(days=7))


def _select_trace(source: dict[str, Any] | str | Path) -> dict[str, Any] | None:
    if isinstance(source, dict):
        return validate_trace(source)
    traces = read_traces(source)
    if not traces:
        return None
    # Consume the most recent operate event; if the file holds none, the
    # latest trace still identifies what was ignored.
    operate = [trace for trace in traces if trace["pillar"] == "operate"]
    return operate[-1] if operate else traces[-1]


def intake_regression_trigger(
    source: dict[str, Any] | str | Path,
    *,
    config: CadenceConfig | None = None,
    runs: list[RunRecord] | None = None,
    now: datetime | None = None,
    slot_name: str | None = None,
    processed_trace_ids: Iterable[str] | None = None,
) -> RegressionDecision:
    """Decide how to handle one operate trace (dict or JSONL path).

    ``runs`` are known QA run records (see ``schedule.load_runs``); any
    queued/running run blocks a new one.  ``processed_trace_ids`` makes
    intake idempotent for a trace already acted on.  Invalid traces
    raise ``ValueError`` (contract violations are not silently ignored);
    valid non-operate traces return ``ignore_non_operate``.
    """
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    known_runs = runs or []

    trace = _select_trace(source)
    if trace is None:
        return RegressionDecision(IGNORE_NON_OPERATE, "no traces in source; nothing to trigger")
    trace_id = str(trace["trace_id"])
    if trace["pillar"] != "operate":
        return RegressionDecision(
            IGNORE_NON_OPERATE,
            f"{trace['pillar']} trace {trace['event']!r} is not an operate trigger",
            trace_id=trace_id,
        )

    payload: dict[str, Any] = trace["payload"]
    url = str(payload.get("url") or payload.get("target_url") or "")
    goal = str(payload.get("goal") or "")

    if processed_trace_ids is not None and trace_id in set(processed_trace_ids):
        return RegressionDecision(
            SKIP_DUPLICATE_ACTIVE,
            "duplicate trigger: trace already processed; no parallel duplicate",
            trace_id=trace_id,
            url=url,
            goal=goal,
        )

    active = [run for run in known_runs if run.status in ACTIVE]
    if active:
        first = active[0]
        return RegressionDecision(
            SKIP_DUPLICATE_ACTIVE,
            f"run already active for {first.instance} ({first.status}); "
            "no parallel duplicate -- cancel/expire it before re-triggering",
            trace_id=trace_id,
            slot=first.slot,
            instance=first.instance,
            url=url,
            goal=goal,
        )

    if config is None or not config.slots:
        return RegressionDecision(
            RUN_NOW,
            f"operate event {trace['event']!r} received; no cadence constraint",
            trace_id=trace_id,
            url=url,
            goal=goal or "Regression verification",
        )

    wanted = slot_name or str(payload.get("slot") or "") or config.slots[0].name
    slot = next((s for s in config.slots if s.name == wanted), None)
    if slot is None:
        raise ValueError(
            f"unknown cadence slot {wanted!r}; known: {[s.name for s in config.slots]}"
        )
    url = url or slot.url
    goal = goal or slot.goal
    instance = slot.instance_key(moment)

    decisions = evaluate(CadenceConfig(slots=[slot]), known_runs, moment)
    today = next((d for d in decisions if d.instance == instance), None)
    # A missed slot from yesterday (evaluate's late stuck-check window)
    # is caught up now rather than waiting for today's slot.
    missed = next(
        (d for d in decisions if d.instance != instance and d.action == "run_backup"), None
    )
    if today is not None and today.action in ("run_primary", "run_backup"):
        return RegressionDecision(
            RUN_NOW,
            f"operate event {trace['event']!r}; cadence: {today.reason}",
            trace_id=trace_id,
            slot=slot.name,
            instance=instance,
            url=url,
            goal=goal,
        )
    if missed is not None and (today is None or today.action == "not_due"):
        return RegressionDecision(
            RUN_NOW,
            f"operate event {trace['event']!r}; cadence catch-up: {missed.reason}",
            trace_id=trace_id,
            slot=slot.name,
            instance=missed.instance,
            url=url,
            goal=goal,
        )
    if today is not None and today.action == "not_due":
        when = slot.scheduled_for(moment)
        return RegressionDecision(
            SCHEDULE,
            f"operate event {trace['event']!r}; slot not due until {when.isoformat()}",
            trace_id=trace_id,
            slot=slot.name,
            instance=instance,
            scheduled_for=when,
            url=url,
            goal=goal,
        )
    # Today's slot already completed, or the slot does not occur today:
    # defer to its next occurrence instead of running off-cadence.
    when = _next_occurrence(slot, moment, after_today=today is not None)
    reason = (
        "today's slot already completed"
        if today is not None and today.action == "done"
        else "slot does not occur today"
    )
    return RegressionDecision(
        SCHEDULE,
        f"operate event {trace['event']!r}; {reason}; next slot {when.isoformat()}",
        trace_id=trace_id,
        slot=slot.name,
        instance=slot.instance_key(when),
        scheduled_for=when,
        url=url,
        goal=goal,
    )
