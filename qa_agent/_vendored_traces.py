# Vendored fallback copy. Delete once loop-core is published and depended on.
"""Suite trace contract: JSONL events shared by all six suite repos.

Every trace is a JSON object with exactly these fields::

    trace_id   str, uuid4 hex by default
    repo       str, non-empty (this repo: "ai-qa-website-tester")
    pillar     "operate" | "verify" | "govern"
    event      str, non-empty, dotted (e.g. "finding.reported")
    severity   "debug" | "info" | "warning" | "error" | "critical"
               (default "info")
    payload    dict (default {})
    timestamp  ISO-8601 UTC, e.g. "2026-12-31T04:00:00Z"

This repo is the *verify* pillar.  It emits ``finding.reported`` traces
from QA report findings (see :func:`report_to_traces`) and consumes
*operate* traces as regression triggers (see ``qa_agent.regression``).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qa_agent.models import Finding, Report, Severity

REPO = "ai-qa-website-tester"
PILLAR = "verify"

PILLARS = ("operate", "verify", "govern")
SEVERITIES = ("debug", "info", "warning", "error", "critical")
TRACE_FIELDS = (
    "trace_id",
    "repo",
    "pillar",
    "event",
    "severity",
    "payload",
    "timestamp",
)

# Finding severities (models.Severity) mapped rank-for-rank onto trace
# severities: critical>high>medium>low>info -> critical>error>warning>info>debug.
FINDING_SEVERITY_TO_TRACE: dict[str, str] = {
    Severity.CRITICAL.value: "critical",
    Severity.HIGH.value: "error",
    Severity.MEDIUM.value: "warning",
    Severity.LOW.value: "info",
    Severity.INFO.value: "debug",
}


def _format_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_timestamp(value: str) -> datetime:
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def make_trace(
    repo: str,
    pillar: str,
    event: str,
    severity: str = "info",
    payload: dict[str, Any] | None = None,
    trace_id: str | None = None,
    timestamp: str | datetime | None = None,
) -> dict[str, Any]:
    """Build one validated trace dict in canonical field order."""
    if timestamp is None:
        stamp = _format_timestamp(datetime.now(UTC))
    elif isinstance(timestamp, datetime):
        stamp = _format_timestamp(timestamp)
    else:
        stamp = timestamp
    trace: dict[str, Any] = {
        "trace_id": trace_id if trace_id is not None else uuid.uuid4().hex,
        "repo": repo,
        "pillar": pillar,
        "event": event,
        "severity": severity,
        "payload": dict(payload) if payload is not None else {},
        "timestamp": stamp,
    }
    validate_trace(trace)
    return trace


def validate_trace(obj: Any) -> dict[str, Any]:
    """Validate ``obj`` against the trace contract.

    Returns the trace unchanged on success; raises ``ValueError`` with a
    specific reason on any violation: not a dict, missing/extra fields,
    empty ``repo``/``event``/``trace_id``, invalid ``pillar``/``severity``,
    non-dict (or non-JSON-serializable) ``payload``, or a ``timestamp``
    that is not ISO-8601.
    """
    if not isinstance(obj, dict):
        raise ValueError(f"trace must be a dict, got {type(obj).__name__}")
    fields = set(obj)
    if fields != set(TRACE_FIELDS):
        missing = sorted(set(TRACE_FIELDS) - fields)
        extra = sorted(fields - set(TRACE_FIELDS))
        raise ValueError(
            f"trace fields must be exactly {list(TRACE_FIELDS)}; missing={missing} extra={extra}"
        )
    for name in ("trace_id", "repo", "event"):
        value = obj[name]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"trace {name} must be a non-empty string")
    if obj["pillar"] not in PILLARS:
        raise ValueError(f"trace pillar must be one of {PILLARS}, got {obj['pillar']!r}")
    if obj["severity"] not in SEVERITIES:
        raise ValueError(f"trace severity must be one of {SEVERITIES}, got {obj['severity']!r}")
    if not isinstance(obj["payload"], dict):
        raise ValueError(f"trace payload must be a dict, got {type(obj['payload']).__name__}")
    try:
        json.dumps(obj["payload"])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"trace payload must be JSON-serializable: {exc}") from exc
    timestamp = obj["timestamp"]
    if not isinstance(timestamp, str) or not timestamp.strip():
        raise ValueError("trace timestamp must be a non-empty ISO-8601 string")
    try:
        _parse_timestamp(timestamp)
    except ValueError as exc:
        raise ValueError(f"trace timestamp must be ISO-8601, got {timestamp!r}") from exc
    return obj


def emit_trace(path: str | Path, trace: dict[str, Any]) -> dict[str, Any]:
    """Validate and append ``trace`` as one JSONL line to ``path``.

    Parent directories are created.  Returns the trace written.
    """
    validate_trace(trace)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(trace, ensure_ascii=False) + "\n")
    return trace


def read_traces(path: str | Path) -> list[dict[str, Any]]:
    """Read and validate every trace in a JSONL file.

    A missing file reads as ``[]``; blank lines are skipped.  A malformed
    or contract-violating line raises ``ValueError`` naming the line.
    """
    target = Path(path)
    if not target.exists():
        return []
    traces: list[dict[str, Any]] = []
    for number, line in enumerate(target.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            traces.append(validate_trace(json.loads(line)))
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"{target}:{number}: invalid trace: {exc}") from exc
    return traces


def finding_to_trace(
    finding: Finding,
    run_id: str = "",
    *,
    trace_id: str | None = None,
    timestamp: str | datetime | None = None,
) -> dict[str, Any]:
    """Convert one report finding to a ``finding.reported`` verify trace."""
    severity = FINDING_SEVERITY_TO_TRACE[finding.severity.value]
    return make_trace(
        REPO,
        PILLAR,
        "finding.reported",
        severity=severity,
        payload={
            "category": finding.category,
            "message": finding.description or finding.title,
            "title": finding.title,
            "url": finding.url,
            "run_id": run_id,
            "finding_severity": finding.severity.value,
            "repro_steps": list(finding.repro_steps),
        },
        trace_id=trace_id,
        timestamp=timestamp,
    )


def report_to_traces(
    report: Report,
    *,
    timestamp: str | datetime | None = None,
) -> list[dict[str, Any]]:
    """Convert every finding in ``report`` to a trace (fresh trace_id each)."""
    return [
        finding_to_trace(finding, report.run_id, timestamp=timestamp) for finding in report.findings
    ]


def export_report_traces(report: Report, path: str | Path) -> int:
    """Write ``report``'s findings as JSONL traces to ``path``.

    This is an export, so an existing file is overwritten (use
    :func:`emit_trace` to append to a running trace log).  Parent
    directories are created; a report with no findings produces an
    empty file.  Returns the number of traces written.
    """
    traces = report_to_traces(report)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "".join(json.dumps(trace, ensure_ascii=False) + "\n" for trace in traces),
        encoding="utf-8",
    )
    return len(traces)
