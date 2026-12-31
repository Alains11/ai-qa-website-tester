import json
from pathlib import Path

import pytest

from qa_agent.dashboard import demo_data, load_reports, render_dashboard
from qa_agent.llm import StubProvider, get_provider, parse_action
from qa_agent.models import Finding, Report, Severity, StepRecord
from qa_agent.reporter import render_markdown, write_report


def test_stub_plan_deterministic_and_capped() -> None:
    plan = StubProvider().plan("goal", "http://localhost:3000", max_steps=3)
    assert len(plan) == 3
    assert plan[0].action == "goto"


def test_parse_action_json() -> None:
    action = parse_action('noise {"action": "click", "target": "#go"} tail')
    assert action.action == "click"
    assert action.target == "#go"


def test_parse_action_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        parse_action("no json here")


def test_get_provider_unknown() -> None:
    with pytest.raises(ValueError):
        get_provider("nope")


def _report() -> Report:
    report = Report("run-1", "http://localhost:3000", "goal", "stub", True)
    report.steps.append(StepRecord(1, "goto", report.url, True, "open"))
    report.findings.append(Finding("Missing h1", "a11y", Severity.LOW, "none", report.url))
    return report


def test_reporter_writes_json_and_md(tmp_path: Path) -> None:
    json_path, md_path = write_report(_report(), tmp_path)
    data = json.loads(json_path.read_text())
    assert data["run_id"] == "run-1"
    assert data["severity_counts"]["low"] == 1
    assert "Missing h1" in md_path.read_text()


def test_render_markdown_no_findings() -> None:
    report = Report("run-2", "http://localhost", "g", "stub", True)
    assert "No findings." in render_markdown(report)


def test_dashboard_demo_fallback(tmp_path: Path) -> None:
    assert load_reports(tmp_path) == demo_data()


def test_dashboard_loads_real_reports(tmp_path: Path) -> None:
    write_report(_report(), tmp_path)
    reports = load_reports(tmp_path)
    assert reports[0]["run_id"] == "run-1"
    assert "run-1" in render_dashboard(reports)
