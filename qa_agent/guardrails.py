"""Host allowlists, step caps, and destructive-action blocking."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

DESTRUCTIVE_RE = re.compile(
    r"\b(delete|remove account|checkout|pay now|purchase|billing|"
    r"submit order|deactivate|close account)\b",
    re.I,
)


class GuardrailError(Exception):
    """Raised when an action violates a guardrail."""


@dataclass
class Guardrails:
    allowed_hosts: list[str] = field(default_factory=list)
    max_steps: int = 15
    allow_destructive: bool = False
    dry_run: bool = False
    _steps_used: int = field(default=0, repr=False)

    def host_allowed(self, url: str) -> bool:
        host = (urlparse(url).hostname or "").lower()
        if not host:
            return False
        if not self.allowed_hosts:
            return True
        return host in {h.lower() for h in self.allowed_hosts}

    def check_url(self, url: str) -> None:
        if urlparse(url).scheme not in {"http", "https"}:
            raise GuardrailError(f"Unsupported URL scheme: {url}")
        if not self.host_allowed(url):
            raise GuardrailError(f"Host not in allowlist: {url}")

    @staticmethod
    def is_destructive(text: str) -> bool:
        return bool(DESTRUCTIVE_RE.search(text))

    def check_action(self, text: str) -> None:
        if self.is_destructive(text) and not self.allow_destructive:
            raise GuardrailError(f"Destructive action blocked: {text}")

    def consume_step(self) -> int:
        if self._steps_used >= self.max_steps:
            raise GuardrailError(f"Step cap reached ({self.max_steps})")
        self._steps_used += 1
        return self._steps_used

    @property
    def steps_used(self) -> int:
        return self._steps_used
