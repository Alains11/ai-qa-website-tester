"""Stdlib HTTP dashboard on :8081 with demo-data fallback."""

from __future__ import annotations

import html
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any


def demo_data() -> list[dict[str, Any]]:
    return [
        {
            "run_id": "demo-run-1",
            "url": "http://localhost:3000",
            "goal": "Demo: verify navigation and layout",
            "provider": "stub",
            "dry_run": True,
            "status": "completed",
            "severity_counts": {"critical": 0, "high": 0, "medium": 1, "low": 2, "info": 0},
            "steps": [],
            "findings": [],
        }
    ]


def load_reports(reports_dir: Path) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    if reports_dir.is_dir():
        for path in sorted(reports_dir.glob("*/report.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(data, dict):
                reports.append(data)
    return reports or demo_data()


def render_dashboard(reports: list[dict[str, Any]]) -> str:
    rows = "".join(
        "<tr>"
        f"<td>{html.escape(str(r.get('run_id', '')))}</td>"
        f"<td>{html.escape(str(r.get('url', '')))}</td>"
        f"<td>{html.escape(str(r.get('status', '')))}</td>"
        f"<td>{html.escape(str(r.get('goal', '')))}</td>"
        "</tr>"
        for r in reports
    )
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<title>ai-qa-website-tester dashboard</title></head><body>"
        "<h1>Website QA runs</h1>"
        "<table><thead><tr><th>Run</th><th>URL</th><th>Status</th>"
        f"<th>Goal</th></tr></thead><tbody>{rows}</tbody></table>"
        "</body></html>"
    )


def serve(reports_dir: Path, port: int = 8081) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = render_dashboard(load_reports(reports_dir)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
