import json
import threading
import urllib.request
from http.server import HTTPServer
from pathlib import Path
from typing import Any

from qa_agent.chat import answer_question, build_snapshot
from qa_agent.dashboard import (
    chat_response,
    demo_data,
    is_loopback_client,
    make_handler,
    render_dashboard,
)


def _reports() -> list[dict[str, Any]]:
    return [
        {
            "run_id": "run-1",
            "url": "http://localhost:3000",
            "goal": "first",
            "provider": "stub",
            "dry_run": True,
            "status": "completed",
            "severity_counts": {"critical": 1, "high": 0, "medium": 0, "low": 1, "info": 0},
            "findings": [
                {"title": "Boom", "category": "http", "severity": "critical"},
                {"title": "Missing h1", "category": "a11y", "severity": "low"},
            ],
        },
        {
            "run_id": "run-2",
            "url": "http://localhost:3001",
            "goal": "second",
            "provider": "stub",
            "dry_run": False,
            "status": "completed",
            "severity_counts": {"critical": 0, "high": 1, "medium": 0, "low": 1, "info": 0},
            "findings": [
                {"title": "Slow", "category": "performance", "severity": "high"},
                {"title": "Missing alt", "category": "a11y", "severity": "low"},
            ],
        },
    ]


def test_snapshot_counts_and_latest() -> None:
    snapshot = build_snapshot(_reports())
    assert snapshot["run_count"] == 2
    assert snapshot["total_findings"] == 4
    assert snapshot["findings_by_severity"] == {
        "critical": 1,
        "high": 1,
        "medium": 0,
        "low": 2,
        "info": 0,
    }
    assert snapshot["findings_by_category"] == {"a11y": 2, "http": 1, "performance": 1}
    assert snapshot["latest_run"]["run_id"] == "run-2"
    assert snapshot["latest_run"]["url"] == "http://localhost:3001"
    json.dumps(snapshot)  # snapshot must stay JSON-serializable for /api/chat


def test_snapshot_empty_reports() -> None:
    snapshot = build_snapshot([])
    assert snapshot["run_count"] == 0
    assert snapshot["total_findings"] == 0
    assert snapshot["findings_by_category"] == {}
    assert snapshot["latest_run"] is None
    assert "no runs" in answer_question("What was the latest run?", snapshot)


def test_snapshot_uses_severity_counts_without_findings() -> None:
    # Demo data has severity_counts but an empty findings list.
    snapshot = build_snapshot(demo_data())
    assert snapshot["run_count"] == 1
    assert snapshot["total_findings"] == 3
    assert snapshot["findings_by_severity"]["medium"] == 1
    assert snapshot["findings_by_severity"]["low"] == 2
    assert snapshot["latest_run"]["run_id"] == "demo-run-1"


def test_answer_run_count() -> None:
    snapshot = build_snapshot(_reports())
    assert answer_question("How many runs are there?", snapshot) == (
        "There are 2 runs on this dashboard."
    )


def test_answer_findings_total_and_severity() -> None:
    snapshot = build_snapshot(_reports())
    answer = answer_question("How many findings are there?", snapshot)
    assert "4 findings across 2 runs" in answer
    assert "critical: 1" in answer
    assert answer_question("Any critical findings?", snapshot) == ("There is 1 critical finding.")
    assert answer_question("How many medium findings?", snapshot) == (
        "There are 0 medium findings."
    )


def test_answer_findings_by_category() -> None:
    snapshot = build_snapshot(_reports())
    assert answer_question("Findings by category?", snapshot) == (
        "Findings by category: a11y: 2, http: 1, performance: 1."
    )
    assert answer_question("How many a11y findings?", snapshot) == "There are 2 a11y findings."


def test_answer_latest_run() -> None:
    snapshot = build_snapshot(_reports())
    answer = answer_question("What was the latest run?", snapshot)
    assert "run-2" in answer
    assert "http://localhost:3001" in answer
    assert "second" in answer


def test_answer_help_fallback() -> None:
    snapshot = build_snapshot(_reports())
    for question in ("", "help", "Tell me a joke"):
        answer = answer_question(question, snapshot)
        assert "How many runs" in answer
        assert "latest run" in answer


def test_chat_response_loopback_only() -> None:
    status, payload = chat_response("How many runs?", _reports(), ("127.0.0.1", 1234))
    assert status == 200
    assert payload["answer"] == "There are 2 runs on this dashboard."
    assert payload["snapshot"]["run_count"] == 2

    status, payload = chat_response("How many runs?", _reports(), ("::1", 1234))
    assert status == 200

    status, payload = chat_response("How many runs?", _reports(), ("192.0.2.1", 1234))
    assert status == 403
    assert "answer" not in payload

    assert is_loopback_client(("127.0.0.1", 1))
    assert is_loopback_client(("::1", 1))
    assert not is_loopback_client(("10.0.0.5", 1))
    assert not is_loopback_client(None)


def test_chat_response_rejects_non_string_question() -> None:
    status, _payload = chat_response(None, _reports(), ("127.0.0.1", 1234))
    assert status == 400


def test_dashboard_html_has_chat_panel() -> None:
    page = render_dashboard(_reports())
    assert 'id="qa-chat"' in page
    assert "position:fixed" in page
    assert "bottom:1rem" in page
    assert 'fetch("/api/chat"' in page


def test_http_get_and_chat_post(tmp_path: Path) -> None:
    server = HTTPServer(("127.0.0.1", 0), make_handler(tmp_path))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/", timeout=5) as response:
            assert response.status == 200
            assert 'id="qa-chat"' in response.read().decode()

        request = urllib.request.Request(
            base + "/api/chat",
            data=json.dumps({"question": "How many findings?"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 200
            payload = json.loads(response.read())
        # tmp_path is empty, so the dashboard serves demo data.
        assert payload["snapshot"]["run_count"] == 1
        assert payload["snapshot"]["total_findings"] == 3
        assert "3 findings" in payload["answer"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
