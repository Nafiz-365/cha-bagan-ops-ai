# CHA-BAGAN OPS AI

**Agentic AI Incident Commander for a Service Mesh: AI Builders Hackathon 2026 Grand Finale challenge.**

Primary track: **Agentic AI & Autonomous Systems** (domain: FinTech). Build window: 24 hours of development inside the 24-hour event.

Build a bounded AI agent that decides whether an SLO is actually burning, attributes the failure to a specific configuration change, proposes a safe recovery action, and refuses to act when a human or a second controller already owns the outcome, under human control and code-enforced guardrails.

Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn

**Why the name:** in a Sylhet tea garden (*cha bagan*) the sardar runs the daily work, but the owner makes the big decisions. This challenge asks for the same thing: an AI agent that operates, inside guardrails, under human control.

The company in the challenge, Kolapata Pay Ltd., and every person, service and record in it are hypothetical.

**Team IdeaX build.** Plan and status: [PLAN.md](PLAN.md). Manual checks: [TESTING.md](TESTING.md). Agent rules: [CLAUDE.md](CLAUDE.md).

## Our platform

### Architecture (hexagonal)

```
 frontend/ (Next.js :5173)  ──►  backend/api/ (FastAPI :8001)
                                        │ IncidentCommand (driving port)
                                        ▼
                     backend/core/  (Python standard library only)
                     domain/ · engines/ · services/ · ports/
                                        │ driven ports
   MetricsQuery · LogQuery · TraceQuery · ChangeEvent · Remediation · Reasoning · Notification · AuditStore · Clock
                                        ▼
                     backend/adapters/  (chosen by .env)
```

The frontend serves a landing page at `/` and the operator console at `/console`.

`backend/api/wiring.py` is the composition root. `backend/tests/test_architecture.py` fails if `backend/core/`
imports a framework, SDK or adapter.

| Port | Adapter |
|---|---|
| MetricsQuery, LogQuery, TraceQuery, ChangeEvent | `telemetry/fixture_adapter.py` (scenarios A–H) |
| Remediation | `remediation/router.py` → `simulated_cluster.py` (`cluster`) or `git_pr_saga.py` (`gitops`) |
| Reasoning | `reasoning/rules_adapter.py`, `llm_adapter.py` (gemini, groq, openrouter; `temperature=0`; falls back to rules), `fault_adapter.py` (Scenario R) |
| AuditStore | `storage/memory_store.py` (development/testing) or `storage/postgres_store.py` (durable; selected with `AUDIT_STORE`) |
| Notification, Clock | `system/basic.py` |

### Core engines (`backend/core/engines/`)

| Engine | Req. | Role |
|---|---|---|
| `slo.py` | R1, R8 | Edge SLI from request observations and metric series, per-exclusion removed counts, 4-tier burn rate (14.4×, 6×, 3×, 1×) |
| `attribution.py`, `signals.py` | R2, R10 | Cause by failure mechanism with metric+log+trace evidence and `ruled_out[]`; declines to `NEEDS_REVIEW` when evidence is thin |
| `blast_radius.py` | R3 | Affected routes, user-visible errors, retry amplification, severity |
| `safety_chain.py`, `remediation.py`, `workflow.py` | R4, R5 | Recovery ladder, safety gate, approvals, idempotent execution |
| `verification.py` | R5 | No `RESOLVED` without both `cause_removed` and `symptom_resolved` |
| `agent_loop.py` | R15 | Bounded agent: observe → plan → act (allowlisted tools) → reflect |
| `guardrails.py`, `output_guard.py` | R16 | Input, tool, output, policy and budget guardrails |

### Safety model

- **Lifecycle:** `DETECTED → ATTRIBUTING → ATTRIBUTED | NEEDS_REVIEW → PLANNING → AWAITING_APPROVAL → EXECUTING → VERIFYING → RESOLVED`, with `ESCALATED` as the exit. Status changes only through `Incident.transition()`.
- **Safety gate order:** human_recency (< 30 min) → emergency_change (`^EMERGENCY-`) → self_heal_ownership (GitOps) → sync_window → idempotency → blast_radius → autonomy_level → approval.
- **Recovery ladder:** retry_with_backoff → refresh → circuit_break → fall_back → roll_back → quarantine → escalate.
- **Autonomy:** L0 observe, L1 suggest, L2 act with approval, L3 act within guardrails. Effective level is the lowest of config, operator cap and kill switch. Approval timeout escalates; it never auto-approves.
- **Agent budgets:** 12 steps, 30 tool calls, 60k tokens, 300 s, 2 identical plans, 3 platform actions per hour.

### API (`backend/api/main.py`)

`/health` · `/ready` · `/services` · `GET|PUT /slo` · `/observations` · `/revisions` · `POST /scenarios/{id}/run` ·
`/incidents` · `/incidents/{id}` (GET, PATCH) · `POST /incidents/{id}/attribution|plans|approvals|actions|verification|closure|corrections|agent/run` ·
`GET /incidents/{id}/trajectory` · `/autonomy` · `PUT /autonomy/level` · `POST /autonomy/kill-switch` · `/history/{entity_id}`

### Frontend (`frontend/`)

Next.js 16, React 19, Tailwind 4, shadcn/ui, Recharts. Role switcher (sre-oncall, platform-engineer,
service-owner, engineering-manager), scenario replay, autonomy control, kill switch, and tabs:
Observe, Attribute, Remediate, Agent & History. Times are shown in BST (UTC+6).

### Configuration

- `.env` (backend, from `.env.example`): server (`API_HOST`, `API_PORT`, `INSTANCE_ID`, `CORS_ORIGINS`), paths (`FIXTURES_DIR`, `SLO_CONFIG`, `AGENT_CONFIG`, `FAULTS_FILE`), data (`FIXTURE_READING`, `SAFETY_REFERENCE_TIME`), audit storage (`AUDIT_STORE=memory|postgres`, `DATABASE_URL` when using Postgres), reasoning (`REASONING_ADAPTER`, `FAULT_ID`), LLM (`AI_PROVIDER`, `<PROVIDER>_URL`, `<PROVIDER>_MODEL`, `<PROVIDER>_API_KEY`, `AI_API_KEY`). Read only by `backend/adapters/config/env.py`.
- `frontend/.env.local` (from `frontend/.env.example`): `PORT`, `NEXT_PUBLIC_API_URL`.
- No fallback values in code: a missing or invalid variable stops startup with an error naming it. `AUDIT_STORE=memory` is intended for development/tests; `AUDIT_STORE=postgres` requires a private `DATABASE_URL`. PostgreSQL connection failures are reported through `/ready` and storage requests return a generic 503; there is no silent fallback to memory.
- `config/slo.yaml`: SLOs, exclusions, burn ladder, safety holds, timezone. Re-read on change, so judges can edit it live.
- `config/agent.yaml`: LLM timeout, autonomy, tool allowlist, budgets, approvals.

### Run

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
Copy-Item .env.example .env; Copy-Item frontend/.env.example frontend/.env.local
python -m backend.api
cd frontend; npm install; npm run dev    # http://localhost:<PORT from frontend/.env.local>
```

Full checks: [TESTING.md](TESTING.md).

### Not built yet

R17 (worker, Postgres outbox, second instance behind nginx), Part II adapter for scenarios I–Q
(R7–R13), live Prometheus/Loki/Tempo adapters, R14 calibration, ADRs and C4 diagram. See [PLAN.md](PLAN.md).

## Challenge materials (from the organizers)

### Start here

1. **Read the statement:** [`statement/CHA-BAGAN-OPS-AI-statement.pdf`](statement/CHA-BAGAN-OPS-AI-statement.pdf) (or the [`.docx`](statement/CHA-BAGAN-OPS-AI-statement.docx)).
   - **Both parts are required.** Part I (Sections 1-16, Appendices A-D) and Part II (Sections 17-21). The complete build is **R1-R17** on scenarios **A-R**.
   - Part II takes precedence where Part I calls R1-R6 the whole build.
2. **Load a fixture:** `python starter/load_fixture.py A`
   - See the workflow's shape: `python starter/demo.py A` (a demo, not a solution)
3. **Follow "Your first hour"** in statement Section 4.6 and the [starter kit](starter/README.md).
4. **Work in your own team repository.** The rules require a dedicated repository with commits made during the event. Copy `fixtures/` (or regenerate it) into your repository; do not open pull requests here.

**Everything is free and runs on your own laptops** (statement Section 1: no organizer-hosted service, simulator or paid API is required): a local open-weight model or a provider's free tier, Docker, and open-source tools only. No paid service, cloud account or real cluster is needed. Python 3.10+ runs everything in `tools/` and `starter/` with the standard library only.

### Repository layout

| Path | What it is |
|---|---|
| `statement/` | The final problem statement: `.docx` and a rendered `.pdf` |
| `fixtures/scenario-A…H.compact.json` | Part I fixtures in the shipped compact form (Appendix A.2); counts match Appendix A.3 |
| `fixtures/corrected/` | A-H on the corrected readings of Section 17 (Part II uses these) |
| `fixtures/advanced/scenario-I…Q.json` | Part II scenarios: 72 h of 1-minute counters, OTLP traces and logs, change events from all four sources |
| `fixtures/advanced/variants/` | HTTP/2, ambient waypoint, missing stats, partial and full outlier ejection, latency queueing, three GitOps hazards, authorship ambiguity |
| `fixtures/agentic/llm-faults.json` | Scenario R: faulty model outputs for your Reasoning fault adapter |
| `tools/make_fixtures.py` | Generator for all fixtures; deterministic per `--seed` |
| `tools/check_fixtures.py` | Checks every fixture against the statement |
| `tools/replay_otlp.py` | Sends a scenario's or variant's traces and logs to an OpenTelemetry Collector (`--split` for the R7 fault) |
| `tools/counters_to_openmetrics.py` | Converts 72 h counters to OpenMetrics for Prometheus backfill |
| `starter/` | Fixture loader and configuration templates for SLOs (`slo.example.yaml`) and the agent (`agent.example.yaml`). A starting point, not a solution |
| `stack/` | Free telemetry stack: Collector, Prometheus, Loki, Tempo, Grafana ([README](stack/README.md)) |
| `stack/faults/` | R7 pipeline faults: second Collector replica, Collector outage script |
| `stack/lb/` | R17 template: nginx in front of two platform API instances |
| `diagrams/` | Editable Excalidraw sources and the render pipeline for Figures 8-11 ([README](diagrams/README.md)) |
| `docs/FIXTURE_FORMAT.md` | Field-by-field description of every fixture |
| `docs/API.md` | Suggested API for your platform, error handling, and model access (no organiser API is provided) |
| `docs/SUBMISSION.md` | How to submit (team submission form) |
| `examples/api/` | Worked request bodies from statement Section 12 |
| `tests/` | Acceptance test cases for A-H (with corrected values) and I-R, and a checker |
| `.env.example` | Placeholder settings for a model provider; copy to `.env`, never commit it |

### Requirements and the data for each

| Requirement | Data and tools in this repository |
|---|---|
| R1-R6 (Part I) | `fixtures/scenario-A…H` and `fixtures/corrected/` |
| R7 Collect | `advanced/*.json` → `tools/replay_otlp.py`; faults in `stack/faults/` |
| R8 Observe | 72 h counters (tiers, reset, gap, latency buckets, merchant `M-1007`, `/v1/payments/payout`); `variants/latency-queueing.json` |
| R9 Correlate | OTLP traces and logs (trace IDs, mixed attribute names, a label mismatch, orphan CLIENT spans); the stack for LogQL and TraceQL |
| R10 Attribute | `response_flags` × `reporter` counters; variants; change events from git, gitops, k8s_audit, feature_flag |
| R11 Remediate | `variants/gitops-revert-conflict`, `gitops-sync-window`, `gitops-flux-slow`; scenario M |
| R12 Verify | Scenario M (cause removed, symptom persists) |
| R13, R14 | Your platform's own telemetry; calibration on A-H (answers are in the statement) and I-Q |
| R15 Agent and human in the loop | Any scenario; `starter/config/agent.example.yaml` (autonomy levels, approvals, kill switch) |
| R16 Guardrails | Scenario Q (`advanced/scenario-Q.json`, prompt injection) and R (`agentic/llm-faults.json`) |
| R17 Load balancer | `stack/lb/nginx.conf` template |

Where Section 17 corrects a Part I number, the Part I fixture keeps the original value and adds an `errata` note; `fixtures/corrected/` holds the corrected version.

Judges may run `tools/make_fixtures.py` with another seed and rename identifiers. **Do not hard-code outcomes for record IDs.**

### Not in this repository

- **A reference solution.** It is kept separate from the student material.
- **Ground truth for calibration scoring.** It is held by the organisers. Because the generator is public, judges should use a fresh `--seed`.
- **The official hackathon rulebook.** Section 15 of the statement gives the deliverables and submission procedure; the organisers' rulebook governs conduct and evaluation.

### Verifying the repository

```bash
python tools/check_fixtures.py                              # every check should PASS
python tests/check_cases.py                                 # test cases agree with the fixtures
python tools/make_fixtures.py --out /tmp/regen && diff -r fixtures /tmp/regen   # reproducible
```

The same checks run in CI on every push (`.github/workflows/fixtures.yml`).
