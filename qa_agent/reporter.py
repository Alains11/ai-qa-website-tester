"""PR / GitHub-Issue-ready Markdown and JSON report writers."""

from __future__ import annotations

import json
from pathlib import Path

from qa_agent.models import Report


def render_markdown(report: Report) -> str:
    counts = report.severity_counts()
    lines = [
        f"# Website QA Report — {report.run_id}",
        "",
        f"- **URL:** {report.url}",
        f"- **Goal:** {report.goal}",
        f"- **Provider:** {report.provider} (dry-run: {report.dry_run})",
        f"- **Status:** {report.status}",
        "- **Findings:** " + (", ".join(f"{k}={v}" for k, v in counts.items() if v) or "none"),
        "",
        "## Steps",
        "",
    ]
    for step in report.steps:
        mark = "ok" if step.allowed else "blocked"
        lines.append(f"{step.step_number}. [{mark}] {step.action} — {step.detail}")
    lines += ["", "## Findings", ""]
    if not report.findings:
        lines.append("No findings.")
    for finding in report.findings:
        lines.append(
            f"- **[{finding.severity.value}] {finding.title}** "
            f"({finding.category}): {finding.description}"
        )
    return "\n".join(lines) + "\n"


def write_report(report: Report, output_dir: Path) -> tuple[Path, Path]:
    run_dir = output_dir / report.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    json_path = run_dir / "report.json"
    md_path = run_dir / "report.md"
    json_path.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path
