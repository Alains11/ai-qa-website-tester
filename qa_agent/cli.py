"""`ai-qa` CLI entry point (`run`, `dashboard`)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from qa_agent.agent import run_qa
from qa_agent.dashboard import serve
from qa_agent.guardrails import GuardrailError
from qa_agent.reporter import write_report
from qa_agent.schedule import CadenceConfig, evaluate, load_runs
from qa_agent.traces import export_report_traces


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai-qa", description="Agentic website QA tester")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run a QA check against a URL")
    run.add_argument("--url", required=True)
    run.add_argument("--goal", required=True)
    run.add_argument("--max-steps", type=int, default=15)
    run.add_argument("--provider", choices=["stub", "ollama"], default="stub")
    run.add_argument("--allow-host", action="append", default=[])
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--allow-destructive", action="store_true")
    run.add_argument("--output-dir", default="reports")
    run.add_argument(
        "--traces-output",
        "--export-traces",
        dest="traces_output",
        default=None,
        help="Also export findings as suite trace JSONL to this path",
    )

    sched = sub.add_parser("schedule", help="Check scheduled verification cadence")
    sched.add_argument("--config", required=True, help="Cadence config JSON")
    sched.add_argument("--state", default="schedule-state.json", help="Run records JSON")
    sched.add_argument("--now", default=None, help="ISO timestamp override (testing)")

    dash = sub.add_parser("dashboard", help="Serve the stdlib dashboard")
    dash.add_argument("--reports-dir", default="reports")
    dash.add_argument("--port", type=int, default=8081)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "schedule":
        now = datetime.fromisoformat(args.now) if args.now else datetime.now().astimezone()
        decisions = evaluate(
            CadenceConfig.load(Path(args.config)), load_runs(Path(args.state)), now
        )
        print(json.dumps([vars(d) for d in decisions], indent=2))
        return 0
    if args.command == "dashboard":
        print(f"Dashboard at http://localhost:{args.port}")
        serve(Path(args.reports_dir), args.port)
        return 0
    try:
        report = run_qa(
            url=args.url,
            goal=args.goal,
            max_steps=args.max_steps,
            provider=args.provider,
            allowed_hosts=args.allow_host,
            dry_run=args.dry_run,
            allow_destructive=args.allow_destructive,
        )
    except GuardrailError as exc:
        print(f"Blocked by guardrails: {exc}", file=sys.stderr)
        return 2
    json_path, md_path = write_report(report, Path(args.output_dir))
    print(f"Report: {json_path}")
    print(f"Report: {md_path}")
    print(f"Findings: {len(report.findings)}")
    if args.traces_output:
        count = export_report_traces(report, Path(args.traces_output))
        print(f"Traces: {args.traces_output} ({count} finding traces)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
