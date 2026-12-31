"""Stdlib HTTP dashboard on :8081 with demo-data fallback.

Binds loopback only. The in-board chat (POST /api/chat) is owner-only: it
additionally rejects any non-loopback client with 403, so it stays private
even if the bind address is ever widened.
"""

from __future__ import annotations

import html
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from qa_agent.chat import answer_question, build_snapshot

LOOPBACK_CLIENTS = frozenset({"127.0.0.1", "::1"})
MAX_CHAT_BODY_BYTES = 64 * 1024

# Fixed bottom-right chat panel; talks only to this dashboard's /api/chat.
CHAT_PANEL = """
<section id="qa-chat" aria-label="Ask about these QA runs"
  style="position:fixed;right:1rem;bottom:1rem;width:min(22rem,calc(100vw - 2rem));
  background:#fff;color:#111;border:1px solid #888;border-radius:.5rem;
  box-shadow:0 .25rem 1rem rgba(0,0,0,.25);padding:.75rem;font-family:system-ui,sans-serif">
  <h2 style="margin:0 0 .5rem;font-size:1rem">Ask about these runs</h2>
  <div id="qa-chat-log" aria-live="polite"
    style="max-height:14rem;overflow-y:auto;margin-bottom:.5rem;font-size:.9rem"></div>
  <form id="qa-chat-form" style="display:flex;gap:.5rem">
    <input id="qa-chat-input" type="text" autocomplete="off"
      placeholder="How many findings?" aria-label="Question"
      style="flex:1;min-width:0;padding:.4rem">
    <button type="submit" style="padding:.4rem .8rem">Ask</button>
  </form>
</section>
<script>
(function () {
  var form = document.getElementById("qa-chat-form");
  var input = document.getElementById("qa-chat-input");
  var log = document.getElementById("qa-chat-log");
  function addLine(who, text) {
    var line = document.createElement("p");
    line.style.margin = ".25rem 0";
    var label = document.createElement("strong");
    label.textContent = who + ": ";
    line.appendChild(label);
    line.appendChild(document.createTextNode(text));
    log.appendChild(line);
    log.scrollTop = log.scrollHeight;
  }
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var question = input.value.trim();
    if (!question) { return; }
    addLine("You", question);
    input.value = "";
    fetch("/api/chat", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({question: question})
    }).then(function (response) {
      return response.json().then(function (data) {
        if (!response.ok) {
          throw new Error(data.error || ("Request failed: " + response.status));
        }
        return data;
      });
    }).then(function (data) {
      addLine("QA", data.answer);
    }).catch(function (error) {
      addLine("QA", "Sorry, that failed: " + error.message);
    });
  });
})();
</script>
"""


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
        f"{CHAT_PANEL}"
        "</body></html>"
    )


def is_loopback_client(client_address: object) -> bool:
    """True only for a loopback client address (127.0.0.1 or ::1)."""
    if isinstance(client_address, tuple) and client_address:
        return str(client_address[0]) in LOOPBACK_CLIENTS
    return str(client_address) in LOOPBACK_CLIENTS


def chat_response(
    question: object, reports: list[dict[str, Any]], client_address: object
) -> tuple[int, dict[str, Any]]:
    """Return (status, JSON payload) for POST /api/chat; owner-only."""
    if not is_loopback_client(client_address):
        return 403, {"error": "forbidden: chat is available to the owner on loopback only"}
    if not isinstance(question, str):
        return 400, {"error": "expected JSON body with a string 'question'"}
    snapshot = build_snapshot(reports)
    return 200, {"answer": answer_question(question, snapshot), "snapshot": snapshot}


def make_handler(reports_dir: Path) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json")

        def do_GET(self) -> None:
            body = render_dashboard(load_reports(reports_dir)).encode()
            self._send(200, body, "text/html; charset=utf-8")

        def do_POST(self) -> None:
            if self.path != "/api/chat":
                self._send_json(404, {"error": "not found"})
                return
            if not is_loopback_client(self.client_address):
                status, payload = chat_response(None, [], self.client_address)
                self._send_json(status, payload)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_CHAT_BODY_BYTES:
                self._send_json(413, {"error": "request body too large"})
                return
            try:
                data = json.loads(self.rfile.read(length) or b"{}")
            except (OSError, json.JSONDecodeError):
                self._send_json(400, {"error": "expected a JSON body"})
                return
            question = data.get("question") if isinstance(data, dict) else None
            status, payload = chat_response(
                question, load_reports(reports_dir), self.client_address
            )
            self._send_json(status, payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    return Handler


def serve(reports_dir: Path, port: int = 8081) -> None:
    HTTPServer(("127.0.0.1", port), make_handler(reports_dir)).serve_forever()
