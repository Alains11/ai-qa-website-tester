"""Deterministic, owner-only chat over QA report data (stdlib only).

The chat never calls an LLM: it builds a small snapshot from the reports
already loaded by the dashboard and answers a fixed set of questions about
run counts, findings, and the latest run.
"""

from __future__ import annotations

from typing import Any

SEVERITIES = ("critical", "high", "medium", "low", "info")

HELP_TEXT = (
    "I can answer questions about the QA runs on this dashboard. Try: "
    "'How many runs are there?', 'How many findings are there?', "
    "'How many critical findings?', 'Findings by category?', "
    "'What was the latest run?', or 'Give me a summary'."
)


def _as_count(value: object) -> int:
    """Return ``value`` as a non-negative int, or 0 if it is not a count."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return max(value, 0)
    return 0


def _latest_run(report: dict[str, Any]) -> dict[str, Any]:
    findings = report.get("findings")
    return {
        "run_id": str(report.get("run_id", "")),
        "url": str(report.get("url", "")),
        "status": str(report.get("status", "")),
        "goal": str(report.get("goal", "")),
        "provider": str(report.get("provider", "")),
        "dry_run": bool(report.get("dry_run", False)),
        "findings": len(findings) if isinstance(findings, list) else 0,
    }


def build_snapshot(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize reports into run/findings counts and the latest run.

    Reports are expected in load order, so the latest run is the last one.
    Findings are counted from each report's ``findings`` list; when a report
    has no findings list entries (e.g. the dashboard demo data) its
    ``severity_counts`` mapping is used instead, never both, so findings are
    not double-counted.
    """
    by_severity: dict[str, int] = {severity: 0 for severity in SEVERITIES}
    by_category: dict[str, int] = {}

    for report in reports:
        findings = report.get("findings")
        if isinstance(findings, list) and findings:
            for finding in findings:
                if not isinstance(finding, dict):
                    continue
                severity = str(finding.get("severity", "info")).lower() or "info"
                by_severity[severity] = by_severity.get(severity, 0) + 1
                category = str(finding.get("category", "unknown")) or "unknown"
                by_category[category] = by_category.get(category, 0) + 1
        else:
            severity_counts = report.get("severity_counts")
            if isinstance(severity_counts, dict):
                for severity, count in severity_counts.items():
                    key = str(severity).lower()
                    by_severity[key] = by_severity.get(key, 0) + _as_count(count)

    return {
        "run_count": len(reports),
        "total_findings": sum(by_severity.values()),
        "findings_by_severity": by_severity,
        "findings_by_category": dict(sorted(by_category.items())),
        "latest_run": _latest_run(reports[-1]) if reports else None,
    }


def _severity_breakdown(by_severity: dict[str, Any]) -> str:
    parts = [
        f"{severity}: {_as_count(by_severity.get(severity))}"
        for severity in SEVERITIES
        if _as_count(by_severity.get(severity))
    ]
    extra = sorted(
        str(severity)
        for severity in by_severity
        if severity not in SEVERITIES and _as_count(by_severity.get(severity))
    )
    parts.extend(f"{severity}: {_as_count(by_severity.get(severity))}" for severity in extra)
    return ", ".join(parts) if parts else "none"


def _category_breakdown(by_category: dict[str, Any]) -> str:
    items = sorted(
        ((str(category), _as_count(count)) for category, count in by_category.items()),
        key=lambda item: (-item[1], item[0]),
    )
    parts = [f"{category}: {count}" for category, count in items if count]
    return ", ".join(parts) if parts else "none"


def _latest_text(snapshot: dict[str, Any]) -> str:
    latest = snapshot.get("latest_run")
    if not isinstance(latest, dict):
        return "There are no runs yet."
    run_id = str(latest.get("run_id", "")) or "(unnamed)"
    url = str(latest.get("url", ""))
    status = str(latest.get("status", "")) or "unknown status"
    goal = str(latest.get("goal", ""))
    text = f"The latest run is {run_id}"
    if url:
        text += f" for {url}"
    text += f" ({status})."
    if goal:
        text += f" Goal: {goal}"
    return text


def answer_question(question: str, snapshot: dict[str, Any]) -> str:
    """Answer ``question`` deterministically from ``snapshot``.

    Recognizes questions about run counts, total/per-severity/per-category
    findings, the latest run, and summaries; anything else gets help text.
    """
    text = " ".join(question.lower().split())
    run_count = _as_count(snapshot.get("run_count"))
    total = _as_count(snapshot.get("total_findings"))
    by_severity = snapshot.get("findings_by_severity")
    if not isinstance(by_severity, dict):
        by_severity = {}
    by_category = snapshot.get("findings_by_category")
    if not isinstance(by_category, dict):
        by_category = {}

    if not text or any(word in text for word in ("help", "what can you do", "examples")):
        return HELP_TEXT

    if any(phrase in text for phrase in ("latest", "most recent", "last run", "newest")):
        return _latest_text(snapshot)

    # A named category, e.g. "how many a11y findings?".
    for category in sorted((str(c) for c in by_category), key=len, reverse=True):
        if category.lower() in text:
            count = _as_count(by_category.get(category))
            noun = "finding" if count == 1 else "findings"
            return f"There {'is' if count == 1 else 'are'} {count} {category} {noun}."

    if "categor" in text:
        return f"Findings by category: {_category_breakdown(by_category)}."

    # A named severity, e.g. "any critical findings?".
    for severity in SEVERITIES:
        if severity in text:
            count = _as_count(by_severity.get(severity))
            noun = "finding" if count == 1 else "findings"
            return f"There {'is' if count == 1 else 'are'} {count} {severity} {noun}."

    if any(word in text for word in ("finding", "issue", "problem", "bug", "error")):
        return (
            f"There are {total} findings across {run_count} "
            f"{'run' if run_count == 1 else 'runs'}. "
            f"By severity: {_severity_breakdown(by_severity)}. "
            f"By category: {_category_breakdown(by_category)}."
        )

    if any(word in text for word in ("summary", "overview", "status")):
        return (
            f"{run_count} {'run' if run_count == 1 else 'runs'}, {total} findings "
            f"({_severity_breakdown(by_severity)}). {_latest_text(snapshot)}"
        )

    if any(word in text for word in ("run", "how many", "count", "total")):
        noun = "run" if run_count == 1 else "runs"
        return f"There {'is' if run_count == 1 else 'are'} {run_count} {noun} on this dashboard."

    return HELP_TEXT
