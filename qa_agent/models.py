"""Shared dataclasses for steps, findings, and reports."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass
class Finding:
    title: str
    category: str
    severity: Severity
    description: str
    url: str = ""
    repro_steps: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["severity"] = self.severity.value
        return data


@dataclass
class StepRecord:
    step_number: int
    action: str
    url: str
    allowed: bool = True
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Report:
    run_id: str
    url: str
    goal: str
    provider: str
    dry_run: bool
    status: str = "completed"
    steps: list[StepRecord] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    def severity_counts(self) -> dict[str, int]:
        counts = {s.value: 0 for s in Severity}
        for finding in self.findings:
            counts[finding.severity.value] += 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "url": self.url,
            "goal": self.goal,
            "provider": self.provider,
            "dry_run": self.dry_run,
            "status": self.status,
            "severity_counts": self.severity_counts(),
            "steps": [s.to_dict() for s in self.steps],
            "findings": [f.to_dict() for f in self.findings],
        }
