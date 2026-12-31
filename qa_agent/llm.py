"""Local-first provider abstraction: deterministic stub and Ollama."""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass


@dataclass
class PlannedAction:
    action: str
    target: str = ""
    rationale: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"action": self.action, "target": self.target, "rationale": self.rationale}


def parse_action(text: str) -> PlannedAction:
    """Parse a JSON action object from a model response."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("No JSON object in model response")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict) or "action" not in data:
        raise ValueError("Action JSON must contain 'action'")
    return PlannedAction(
        action=str(data["action"]),
        target=str(data.get("target", "")),
        rationale=str(data.get("rationale", "")),
    )


class StubProvider:
    """Deterministic, offline planner for CI."""

    name = "stub"

    def plan(self, goal: str, url: str, max_steps: int = 15) -> list[PlannedAction]:
        actions = [
            PlannedAction("goto", url, f"Open target for goal: {goal}"),
            PlannedAction("check", "http-status", "Verify page loads without 4xx/5xx"),
            PlannedAction("check", "accessibility", "Run deterministic a11y checks"),
            PlannedAction("check", "broken-images", "Detect missing/broken images"),
            PlannedAction("screenshot", "desktop", "Capture desktop viewport"),
            PlannedAction("screenshot", "mobile", "Capture mobile viewport"),
        ]
        return actions[:max_steps]


class OllamaProvider:
    """Local Ollama planner (requires a running Ollama server)."""

    name = "ollama"

    def __init__(self, model: str = "llama3.1", base_url: str = "http://localhost:11434") -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")

    def plan(self, goal: str, url: str, max_steps: int = 15) -> list[PlannedAction]:
        prompt = (
            f"Plan up to {max_steps} QA steps for {url}. Goal: {goal}. "
            'Reply with one JSON object: {"action": "goto", "target": "...", '
            '"rationale": "..."}'
        )
        payload = json.dumps({"model": self.model, "prompt": prompt, "stream": False}).encode()
        request = urllib.request.Request(
            f"{self.base_url}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
            body = json.loads(response.read().decode())
        return [parse_action(str(body.get("response", "")))]


def get_provider(name: str) -> StubProvider | OllamaProvider:
    if name == "stub":
        return StubProvider()
    if name == "ollama":
        return OllamaProvider()
    raise ValueError(f"Unknown provider: {name}")
