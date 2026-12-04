# CHA-BAGAN OPS AI — AI Handoff

Use this file as a concise project status handoff before proposing or implementing work. It is intended to prevent rebuilding features that already exist. **Verify the current repository and git status before acting**; this snapshot was prepared on 2026-12-04 and may become stale.

## Project purpose

This is Team IdeaX's human-supervised AI incident commander for a hypothetical FinTech service mesh. It evaluates SLO health, attributes failures to changes using telemetry evidence, proposes guarded recovery, and verifies recovery before closure.

## Implemented — do not rebuild without first identifying a specific gap

- **Hexagonal backend:** `backend/core/` contains domain models, ports, services and decision engines. The core is intended to use Python standard library only; `backend/tests/test_architecture.py` checks this boundary. Adapters and application wiring live outside the core.
- **API and wiring:** `backend/api/main.py` exposes health/readiness, services, SLO, observations, revisions, incident, remediation, verification, autonomy, agent and history endpoints. `backend/api/wiring.py` is the composition root.
- **Fixture workflow:** `FixtureTelemetry` supports compact scenarios A–H, with `corrected` and `part1` readings. The advanced I–Q fixtures exist, but the application adapter does not load them yet.
- **Incident analysis:** SLI computation from request observations and metric series, exclusions, burn-rate tiers, error budget, blast radius/severity, evidence-linked attribution, ruled-out candidates and `NEEDS_REVIEW` decisions for thin evidence.
- **Safety and remediation:** lifecycle state machine, ordered safety gates, approvals, idempotent action replay, simulated-cluster and simulated-GitOps channels, Git PR saga simulation, verification and guarded closure.
- **Audit storage:** the `AuditStore` port has both a development/testing memory implementation and a PostgreSQL adapter selected with `AUDIT_STORE`. The PostgreSQL adapter persists typed incident snapshots and insertion-ordered audit events. It uses a connection pool, bootstraps its schema once per process under an advisory lock, and enforces append-only events with a trigger. `DATABASE_URL`, `DATABASE_POOL_MAX` and `DATABASE_CONNECT_TIMEOUT_SECONDS` are required only for PostgreSQL. `backend/tests/test_audit_store_contract.py` runs one spec against every store, and the API flow tests also run through a codec round-trip store. It does not implement the R17 outbox or multi-operation workflow transactions.
- **Bounded agent:** allowlisted tools, input/tool/output/policy/budget guardrails, trajectory and audit events, autonomy levels, operator corrections and kill switch. Reasoning options include rules, provider-backed LLMs and the Scenario R fault adapter.
- **Operator frontend:** Next.js console with incident workflows, Observe/Attribute/Remediate/Agent & History views, SLO editing and autonomy controls. It calls the FastAPI service directly.
- **Tests and manual QA:** backend tests and acceptance data exist under `backend/tests/` and `tests/`; manual run-throughs are documented in `TESTING.md`. Do not assume they were run for a future change.

For detailed requirements and run instructions, read `README.md`, `CLAUDE.md`, `PLAN.md`, `TESTING.md` and `docs/API.md` before changing code.

## Known gaps — not yet implemented end-to-end

- R17: worker, shared Postgres outbox, two API instances and load balancer integration.
- Application telemetry adapter for advanced scenarios I–Q and live Prometheus/Loki/Tempo adapters. The local telemetry stack and replay utilities are reference infrastructure, not integrated app adapters.
- Full Part II work for R7–R14, including advanced correlation/attribution, alerts/meta-telemetry and calibration. Basic verification exists for the implemented workflow, but that does not mean all Part II verification requirements are complete.
- Five ADRs and a C4 architecture diagram listed in the plan.

The GitOps and cluster remediation implementations are simulations; do not describe them as live integrations.

## Recommended next task

Next, implement the R17 shared outbox/worker and load-balanced API instances. The PostgreSQL AuditStore is only a durable store; individual store calls are not a transaction spanning an entire incident workflow. Before starting R17, inspect the current store and API behavior; keep the core standard-library-only and do not confuse the existing simulated GitOps adapters with live integrations.

If prioritizing Part II feature coverage instead, first confirm scope with the user; the advanced fixtures are not currently consumed by the application.

## Project constraints for future work

- Keep `backend/core/` standard-library-only; do not import API frameworks, database drivers, SDKs or adapters into it.
- Put integrations in `backend/adapters/` and select them through configuration, not hard-coded environment fallbacks.
- Backend environment loading is centralized in `backend/adapters/config/env.py`; never commit `.env` or `frontend/.env.local`, and update the matching example file for new variables.
- Keep safety enforcement in code outside the LLM. Do not let an agent approve its own action or close an incident without successful verification.
- Store timestamps in UTC and display them in Bangladesh Standard Time (UTC+6).
- Preserve existing user changes; inspect `git status` before editing.
- Do not automatically run `pytest`, `uvicorn`, `npm test`, `npm run build`, Docker or curl after code changes. Follow the repository's manual verification policy in `CLAUDE.md` and document verification steps in `TESTING.md` when relevant.

## Snapshot notes

- The latest commit seen while preparing this file was `089bedc Frontend Done`; `PLAN.md` has an older status commit reference. Re-check source and git history rather than treating that label as authoritative.
- No tests or services were run while preparing this handoff.
