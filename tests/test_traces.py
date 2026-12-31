"""Suite trace contract, findings export, and CLI trace flag."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from qa_agent.cli import main
from qa_agent.models import Finding, Report, Severity
from qa_agent.traces import (
    TRACE_FIELDS,
    emit_trace,
    export_report_traces,
    finding_to_trace,
    make_trace,
    read_traces,
    report_to_traces,
    validate_trace,
)

STAMP = "2026-12-31T04:00:00Z"


def _trace(**overrides: object) -> dict:
    trace = make_trace("ai-qa-website-tester", "verify", "finding.reported", timestamp=STAMP)
    trace.update(overrides)
    return trace


def test_make_trace_defaults_and_exact_fields() -> None:
    trace = make_trace("ai-qa-website-tester", "verify", "run.completed")
    assert list(trace) == list(TRACE_FIELDS)
    assert trace["severity"] == "info"
    assert trace["payload"] == {}
    assert re.fullmatch(r"[0-9a-f]{32}", trace["trace_id"])  # uuid4 hex
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", trace["timestamp"])
    assert make_trace("r", "operate", "deploy.done")["trace_id"] != trace["trace_id"]


def test_make_trace_explicit_values_and_datetime_timestamp() -> None:
    trace = make_trace(
        "ai-email-admin-agent",
        "operate",
        "deploy.completed",
        severity="warning",
        payload={"url": "https://staging.example.com"},
        trace_id="abc123",
        timestamp=datetime(2026, 12, 31, 4, 0, tzinfo=timezone.utc),
    )
    assert trace == {
        "trace_id": "abc123",
        "repo": "ai-email-admin-agent",
        "pillar": "operate",
        "event": "deploy.completed",
        "severity": "warning",
        "payload": {"url": "https://staging.example.com"},
        "timestamp": STAMP,
    }
    assert validate_trace(trace) is trace


@pytest.mark.parametrize(
    "overrides",
    [
        {"pillar": "improve"},
        {"pillar": ""},
        {"severity": "high"},  # finding severity, not a trace severity
        {"severity": "warn"},
        {"payload": ["not", "a", "dict"]},
        {"payload": "nope"},
        {"payload": None},
        {"repo": ""},
        {"repo": "   "},
        {"event": ""},
        {"trace_id": ""},
        {"timestamp": "not-a-date"},
        {"timestamp": ""},
        {"extra": 1},
    ],
)
def test_validate_trace_rejects_contract_violations(overrides: dict) -> None:
    with pytest.raises(ValueError):
        validate_trace(_trace(**overrides))


def test_validate_trace_rejects_missing_field_and_non_dict() -> None:
    trace = _trace()
    del trace["payload"]
    with pytest.raises(ValueError, match="missing"):
        validate_trace(trace)
    with pytest.raises(ValueError, match="must be a dict"):
        validate_trace(["not", "a", "dict"])  # type: ignore[arg-type]


def test_make_trace_rejects_invalid_pillar_severity_payload() -> None:
    with pytest.raises(ValueError):
        make_trace("repo", "bogus", "x.y")
    with pytest.raises(ValueError):
        make_trace("repo", "verify", "x.y", severity="high")
    with pytest.raises(ValueError):
        make_trace("repo", "verify", "", severity="info")
    with pytest.raises(ValueError):
        make_trace("", "verify", "x.y")


def test_emit_and_read_traces_round_trip_append(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "traces.jsonl"
    first = _trace(trace_id="one")
    second = make_trace("repo", "govern", "eval.gated", severity="error", timestamp=STAMP)
    emit_trace(path, first)
    emit_trace(path, second)  # appends, does not overwrite
    assert read_traces(path) == [first, second]
    lines = path.read_text().splitlines()
    assert [json.loads(line)["trace_id"] for line in lines] == ["one", second["trace_id"]]


def test_read_traces_missing_empty_and_blank_lines(tmp_path: Path) -> None:
    assert read_traces(tmp_path / "missing.jsonl") == []
    path = tmp_path / "traces.jsonl"
    path.write_text("\n\n")
    assert read_traces(path) == []


def test_read_traces_rejects_malformed_line_with_location(tmp_path: Path) -> None:
    path = tmp_path / "traces.jsonl"
    emit_trace(path, _trace())
    with path.open("a") as handle:
        handle.write('{"pillar": "operate"}\n')
    with pytest.raises(ValueError, match=r"traces\.jsonl:2"):
        read_traces(path)
    path.write_text("not json\n")
    with pytest.raises(ValueError, match=r"traces\.jsonl:1"):
        read_traces(path)


def test_emit_trace_validates_before_writing(tmp_path: Path) -> None:
    path = tmp_path / "traces.jsonl"
    with pytest.raises(ValueError):
        emit_trace(path, _trace(pillar="bogus"))
    assert not path.exists()


def _report() -> Report:
    report = Report("run-42", "http://localhost:3000", "goal", "stub", True)
    report.findings = [
        Finding("HTTP 500", "http", Severity.CRITICAL, "Server error.", report.url),
        Finding("Broken image", "broken-image", Severity.HIGH, "No src.", report.url),
        Finding("Missing title", "a11y", Severity.MEDIUM, "No title.", report.url),
        Finding("Missing h1", "a11y", Severity.LOW, "No h1.", report.url),
        Finding("Note", "info", Severity.INFO, "FYI.", report.url),
    ]
    return report


def test_finding_severity_mapping_and_payload() -> None:
    traces = report_to_traces(_report(), timestamp=STAMP)
    assert [t["severity"] for t in traces] == [
        "critical",
        "error",
        "warning",
        "info",
        "debug",
    ]
    for trace in traces:
        assert trace["repo"] == "ai-qa-website-tester"
        assert trace["pillar"] == "verify"
        assert trace["event"] == "finding.reported"
        assert trace["timestamp"] == STAMP
        validate_trace(trace)
    first = traces[0]["payload"]
    assert first["category"] == "http"
    assert first["message"] == "Server error."
    assert first["title"] == "HTTP 500"
    assert first["url"] == "http://localhost:3000"
    assert first["run_id"] == "run-42"
    assert first["finding_severity"] == "critical"
    assert len({t["trace_id"] for t in traces}) == len(traces)


def test_finding_to_trace_single() -> None:
    finding = Finding("Missing h1", "a11y", Severity.LOW, "", "http://x.test")
    trace = finding_to_trace(finding, "run-1", trace_id="fixed", timestamp=STAMP)
    assert trace["trace_id"] == "fixed"
    assert trace["payload"]["message"] == "Missing h1"  # falls back to title
    assert trace["payload"]["run_id"] == "run-1"


def test_export_report_traces_writes_jsonl_and_overwrites(tmp_path: Path) -> None:
    path = tmp_path / "out" / "findings.jsonl"
    assert export_report_traces(_report(), path) == 5
    traces = read_traces(path)
    assert len(traces) == 5
    assert all(t["event"] == "finding.reported" for t in traces)
    # Export semantics: re-exporting replaces, it does not duplicate.
    assert export_report_traces(_report(), path) == 5
    assert len(read_traces(path)) == 5


def test_export_report_traces_no_findings_empty_file(tmp_path: Path) -> None:
    report = Report("run-0", "http://localhost", "g", "stub", True)
    path = tmp_path / "findings.jsonl"
    assert export_report_traces(report, path) == 0
    assert path.read_text() == ""
    assert read_traces(path) == []


def test_cli_run_traces_output_flag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    traces_path = tmp_path / "traces.jsonl"
    code = main(
        [
            "run",
            "--url",
            "http://localhost:3000",
            "--goal",
            "test",
            "--provider",
            "stub",
            "--allow-host",
            "localhost",
            "--dry-run",
            "--output-dir",
            str(tmp_path / "reports"),
            "--traces-output",
            str(traces_path),
        ]
    )
    assert code == 0
    assert traces_path.exists()
    assert read_traces(traces_path) == []  # dry-run stub produces no findings
    assert "Traces:" in capsys.readouterr().out
