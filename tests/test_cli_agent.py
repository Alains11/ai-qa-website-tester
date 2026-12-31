from pathlib import Path

import pytest

from qa_agent.agent import run_qa
from qa_agent.cli import main
from qa_agent.crawler import playwright_available
from qa_agent.guardrails import GuardrailError


def test_agent_dry_run_no_network() -> None:
    report = run_qa(
        "http://localhost:3000",
        "test",
        provider="stub",
        allowed_hosts=["localhost"],
        dry_run=True,
    )
    assert report.dry_run
    assert report.steps
    assert all("[dry-run]" in s.detail for s in report.steps)


def test_agent_blocks_unlisted_host() -> None:
    with pytest.raises(GuardrailError):
        run_qa("https://evil.example.com", "test", allowed_hosts=["localhost"], dry_run=True)


def test_cli_dry_run_writes_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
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
            str(tmp_path),
        ]
    )
    assert code == 0
    assert list(tmp_path.glob("*/report.json"))
    assert list(tmp_path.glob("*/report.md"))
    assert "Findings: 0" in capsys.readouterr().out


def test_cli_guardrail_block_exit_code(tmp_path: Path) -> None:
    code = main(
        [
            "run",
            "--url",
            "https://evil.example.com",
            "--goal",
            "test",
            "--allow-host",
            "localhost",
            "--dry-run",
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert code == 2


def test_playwright_available_is_bool() -> None:
    assert isinstance(playwright_available(), bool)
