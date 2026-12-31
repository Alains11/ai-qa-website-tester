"""Agentic QA loop tying planner, guardrails, and checks together."""

from __future__ import annotations

import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

from qa_agent.checks import check_html, check_status_code
from qa_agent.guardrails import GuardrailError, Guardrails
from qa_agent.llm import get_provider
from qa_agent.models import Report, StepRecord


def run_qa(
    url: str,
    goal: str,
    max_steps: int = 15,
    provider: str = "stub",
    allowed_hosts: list[str] | None = None,
    dry_run: bool = False,
    allow_destructive: bool = False,
) -> Report:
    guardrails = Guardrails(
        allowed_hosts=allowed_hosts or [],
        max_steps=max_steps,
        allow_destructive=allow_destructive,
        dry_run=dry_run,
    )
    guardrails.check_url(url)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    report = Report(
        run_id=f"run-{stamp}-{uuid.uuid4().hex[:6]}",
        url=url,
        goal=goal,
        provider=provider,
        dry_run=dry_run,
    )
    actions = get_provider(provider).plan(goal, url, max_steps)
    for action in actions:
        try:
            number = guardrails.consume_step()
            guardrails.check_action(f"{action.action} {action.target}")
        except GuardrailError as exc:
            report.steps.append(
                StepRecord(len(report.steps) + 1, action.action, url, False, str(exc))
            )
            continue
        detail = action.rationale or action.target
        if dry_run:
            detail = f"[dry-run] {detail}"
        report.steps.append(StepRecord(number, action.action, url, True, detail))

    if not dry_run:
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "ai-qa/0.1"})
            with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
                status = int(response.status)
                html = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            status, html = int(exc.code), ""
        report.findings.extend(check_status_code(status, url))
        if html:
            report.findings.extend(check_html(html, url))
    return report
