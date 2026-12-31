# ai-qa-website-tester

**The web/CI verification pillar** of a local-first, guardrailed AI operations suite (**Operate / Verify / Improve & Govern**).

`ai-qa-website-tester` autonomously crawls staging and preview web apps with Playwright, enforces host allowlists and destructive-action guardrails, runs deterministic browser/DOM/accessibility/visual-diff checks, emits PR- and GitHub-Issue-ready Markdown & JSON reports, and ships with a zero-dependency stdlib web dashboard on `:8081`.

---

## Suite Positioning: Operate / Verify / Improve & Govern

| Pillar | Responsibility | Primary Repos |
| :--- | :--- | :--- |
| **Operate** | Live apps, user-facing workflows, and human-in-the-loop automation | [`ai-email-admin-agent`](https://github.com/Alains11/ai-email-admin-agent), [`atelier-concept-website`](https://github.com/Alains11/atelier-concept-website), [`3D-printing-app`](https://github.com/Alains11/3D-printing-app) |
| **Verify** | Automated web & mobile QA, safety guardrails, and CI release gating | **`ai-qa-website-tester` (web/CI — `:8081`)**, [`ai-qa-app-tester`](https://github.com/Alains11/ai-qa-app-tester) (mobile-native — `:8082`) |
| **Improve & Govern** | PII-scrubbed trace curation, LoRA/QLoRA fine-tuning, eval gates, and rollback | [`ai-model-retrain-pipeline`](https://github.com/Alains11/ai-model-retrain-pipeline) (`:8080`) |

---

## Scope & Sibling Integration

Keeping each repository focused on one clear lane prevents drift and duplicate infrastructure.

### What ONLY this repo owns
- **Playwright browser crawling** across staging, preview, and local web servers.
- **HTTP, console, and network error checks** (4xx/5xx responses, uncaught exceptions, failed resource requests).
- **Broken image detection** (missing assets, zero-dimension/unloaded `<img>` elements).
- **Basic accessibility checks** (missing alt text, unlabeled controls, heading/landmark sanity).
- **Desktop vs. mobile screenshot diffs** to flag responsive layout regressions.
- **Allowlist & destructive-action guardrails** (strict host allowlist, step caps, dry-run planning, and explicit opt-in for destructive interactions).
- **PR / GitHub-Issue-ready reports** in structured Markdown and JSON with severity, reproduction steps, and screenshot references.
- **Lightweight stdlib dashboard on `:8081`** (Python `http.server` with zero mandatory third-party dashboard dependencies).

### What stays OUT
- **Mobile native device drivers** (Android ADB/UIAutomator2, iOS Appium/XCUITest, ANR/logcat parsing) → owned by [`ai-qa-app-tester`](https://github.com/Alains11/ai-qa-app-tester).
- **Model retraining & lifecycle management** (PII scrubbing, LoRA/QLoRA fine-tuning, Ollama GGUF export, golden-set eval gates, model registry/rollback) → owned by [`ai-model-retrain-pipeline`](https://github.com/Alains11/ai-model-retrain-pipeline).

### Sibling Repositories
- [`ai-qa-app-tester`](https://github.com/Alains11/ai-qa-app-tester) — Mobile-native QA sibling (Android/iOS/Mock drivers, transition latency, UI hierarchy viewer, dashboard on `:8082`).
- [`ai-model-retrain-pipeline`](https://github.com/Alains11/ai-model-retrain-pipeline) — Model lifecycle hub (ingests anonymized failure traces in JSONL format for evaluation and retraining, dashboard on `:8080`).
- [`ai-email-admin-agent`](https://github.com/Alains11/ai-email-admin-agent) — Human-in-the-loop governance & safety-by-design reference (draft-only guardrails, FastAPI + LangGraph + Ollama).
- [`atelier-concept-website`](https://github.com/Alains11/atelier-concept-website) — Web target verified by `ai-qa-website-tester` in staging/CI.
- [`3D-printing-app`](https://github.com/Alains11/3D-printing-app) — Web target verified by `ai-qa-website-tester` in staging/CI.

---

## Quickstart

### 1. Install
Requires **Python 3.12+**.

```bash
git clone https://github.com/Alains11/ai-qa-website-tester.git
cd ai-qa-website-tester
pip install -e ".[dev]"
playwright install chromium
```

### 2. Run a QA Check
Run against a staging or local URL with an explicit plain-English goal:

```bash
# Offline / CI-safe run using the deterministic stub provider
ai-qa run \
  --url http://localhost:3000 \
  --goal "Verify navigation, contact form validation, and mobile layout" \
  --max-steps 15 \
  --provider stub \
  --allow-host localhost
```

Run with a local [Ollama](https://ollama.com/) model for agentic step planning:

```bash
ai-qa run \
  --url https://staging.example.com \
  --goal "Check product listing, cart updates, and checkout guardrails" \
  --max-steps 15 \
  --provider ollama \
  --allow-host staging.example.com
```

### Common CLI Flags

| Flag | Purpose |
| :--- | :--- |
| `--url <staging-url>` | Target starting URL for the crawl. |
| `--goal "..."` | Plain-English verification goal guiding exploration. |
| `--max-steps 15` | Hard cap on agentic steps per run. |
| `--provider stub\|ollama` | Choose `stub` (deterministic, offline/CI) or `ollama` (local-first LLM planner). |
| `--allow-host <host>` | Restrict browser navigation strictly to approved host(s) (prevents off-site drift). |
| `--dry-run` | Plan and validate guardrail rules without executing live actions. |
| `--allow-destructive` | Explicitly permit potentially destructive actions (disabled by default). |
| `--traces-output <path>` | Also export findings as suite trace JSONL (alias `--export-traces`). |

### Outputs
Each run writes structured artifacts to `./reports/<run-id>/`:
- `report.json` — Machine-readable summary, step records, findings, and screenshot references (ready for CI gates or downstream ingestion by `ai-model-retrain-pipeline`).
- `report.md` — PR- and GitHub-Issue-ready Markdown report with severity counts, reproduction steps, and error context.
- `screenshots/` — Desktop and mobile viewport captures for visual diff inspection.
- With `--traces-output <path>`, findings are also written as trace JSONL (below).

---

## Suite Traces (Verify Pillar)

All six suite repos share one JSONL trace contract (`qa_agent/traces.py`): each event has exactly `trace_id` (uuid4 hex), `repo`, `pillar` (`operate`\|`verify`\|`govern`), `event` (dotted), `severity` (`debug`\|`info`\|`warning`\|`error`\|`critical`, default `info`), `payload` (dict), and `timestamp` (ISO-8601 UTC). Helpers: `make_trace`, `validate_trace`, `emit_trace` (append JSONL), `read_traces`.

This repo is the **verify** pillar. Report findings export as `finding.reported` traces (`report_to_traces` / `export_report_traces`, or `ai-qa run --traces-output traces.jsonl`), with finding severities mapped rank-for-rank (`critical`→`critical`, `high`→`error`, `medium`→`warning`, `low`→`info`, `info`→`debug`) and a payload carrying `category`, `message`, `url`, and `run_id`.

Inbound, `qa_agent.regression.intake_regression_trigger` consumes an **operate** trace (dict or JSONL path) and decides — using the cadence logic in `qa_agent/schedule.py` — to `run_now`, `schedule` for the next due slot, `skip_duplicate_active` (a run is already queued/running; never a parallel duplicate), or `ignore_non_operate`.

---

## Dashboard (`:8081`)

Launch the local, zero-dependency stdlib web dashboard:

```bash
ai-qa dashboard --reports-dir ./reports --port 8081
```

Then open `http://localhost:8081`.

- **Auto-demo mode:** If `./reports` contains no run reports yet, the dashboard automatically loads built-in demo data so you can inspect the UI immediately.
- **Zero extra dependencies:** Served via Python's standard library `http.server` with no external CDN requirements.
- **Visualizations:** Run history and status filters, HTTP/console/network error summaries, broken image and accessibility findings, and desktop vs. mobile screenshot diff references.

---

## Safety & Guardrails

`ai-qa-website-tester` is safe-by-default for staging and CI environments:
- **Host allowlisting (`--allow-host`)** blocks navigation outside approved domains.
- **Step budget (`--max-steps`)** prevents runaway crawls.
- **Destructive-action protection** blocks high-impact actions (e.g., account deletion, live form submissions with side effects, checkout/billing) unless `--allow-destructive` is explicitly passed.
- **Dry-run mode (`--dry-run`)** lets you verify targets, goals, and guardrail policies before hitting a live server.

---

## Architecture (`qa_agent/`)

```text
qa_agent/
├── __init__.py       # Package exports and version metadata
├── cli.py            # `ai-qa` CLI entry point (`run`, `dashboard`)
├── models.py         # Shared dataclasses for steps, findings, screenshots, and reports
├── crawler.py        # Playwright browser driver, viewport switching, and screenshot capture
├── checks.py         # Deterministic HTTP, console, network, broken-image, a11y, and diff checks
├── guardrails.py     # Host allowlists, step caps, dry-run enforcement, destructive-action blocking
├── llm.py            # Local-first provider abstraction (`stub` and `ollama`) + action parsing
├── agent.py          # Agentic crawl loop tying together planner, guardrails, and checks
├── reporter.py       # PR / GitHub-Issue-ready Markdown and JSON report writers
├── traces.py         # Suite trace contract (JSONL) + findings export as verify traces
├── regression.py     # Operate-trace regression trigger intake via cadence logic
├── schedule.py       # Verification cadence slots, stuck-check, backup runner
└── dashboard.py      # Stdlib HTTP dashboard on :8081 with automatic demo-data fallback
```

---

## CI & Quality Checks

The repository enforces formatting, linting, static typing, and unit tests in local pre-commit hooks and GitHub Actions CI:

```bash
ruff check .
ruff format --check .
mypy qa_agent
pytest
```

- **Unit test suite:** **91 unit tests** covering guardrails, browser/check logic, LLM/stub provider parsing, report generation, dashboard API/demo fallback, cadence scheduling, the suite trace contract/findings export, regression trigger intake, and CLI flag handling.
- **CI-safe by default:** Run `ai-qa run --provider stub --dry-run` in pull-request pipelines without requiring live LLM services or external API keys.

---

## License

Licensed under the [MIT License](LICENSE).
