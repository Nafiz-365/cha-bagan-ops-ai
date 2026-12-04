# CHA-BAGAN OPS AI — Team IdeaX

## Mandatory Architecture (Hexagonal — Section 19)
- `backend/core/` MUST use Python stdlib ONLY (ZERO FastAPI, SQLAlchemy, psycopg, httpx, openai, google-genai, or adapter imports).
- Required driven ports in `backend/core/ports/`: MetricsQuery, LogQuery, TraceQuery, ChangeEvent, Remediation, Reasoning, Notification, AuditStore, Clock.
- Adapters in `backend/adapters/` are swappable by `.env` / `config/agent.yaml` only (Reasoning ships: `rules_adapter.py`, `llm_adapter.py`, `fault_adapter.py`).
- Driving layer: `backend/api/` (FastAPI on :8001/:8002 behind `stack/lb/nginx.conf` :8080) + `backend/worker/` (separate process using shared Postgres outbox).
- Frontend: `frontend/` (Next.js 16 + React 19 + TypeScript + Tailwind 4 + shadcn/ui + Recharts; `npm run dev` on :5173, the only origin the API CORS list allows). Routes: `/` landing (`src/app/page.tsx`, server component, no API calls), `/console` dashboard (`src/app/console/page.tsx`).

## Current State (keep in sync with PLAN.md)
- Composition root: `backend/api/wiring.py`. Remediation port routes via `adapters/remediation/router.py` to `simulated_cluster.py` (channel `cluster`) or `git_pr_saga.py` (channel `gitops`).
- AuditStore is selected with `AUDIT_STORE=memory|postgres`: `adapters/storage/memory_store.py` remains for development/tests and `adapters/storage/postgres_store.py` persists incidents and ordered history. PostgreSQL uses `DATABASE_URL`, `DATABASE_POOL_MAX` and `DATABASE_CONNECT_TIMEOUT_SECONDS` (pooled connections, schema bootstrapped once per process under an advisory lock, audit events append-only via trigger). The worker/outbox and the :8002 instance do not exist yet.
- Env: NO hard-coded env values or fallbacks in code. Backend reads root `.env` only through `backend/adapters/config/env.py` (`load_settings` -> `Settings`; missing/invalid -> `EnvError`); run with `python -m backend.api`. Frontend reads `frontend/.env.local` via `node --env-file` in `frontend/scripts/next.mjs` (`PORT`, `NEXT_PUBLIC_API_URL`). Tests load `.env.example` (`backend/tests/conftest.py`). Never commit `.env` or `.env.local`; add every new variable to the matching `.env.example`.
- Telemetry adapter `adapters/telemetry/fixture_adapter.py` reads only scenarios A–H (`FIXTURE_READING=corrected|part1`). Part II scenarios I–Q have no adapter yet.
- Safety gate order (`core/engines/safety_chain.py`): human_recency -> emergency_change -> self_heal_ownership -> sync_window -> idempotency -> blast_radius -> autonomy_level -> approval.
- Agent guardrail layers (`core/engines/guardrails.py`): input, tool, output, policy, budget.

## Core Domain Rules
- Timestamps: store UTC, display Bangladesh Standard Time (UTC+6).
- R1/R8: Compute SLI at `gateway-edge` from BOTH `request_observations` AND `metric_series`; show per-exclusion removed counts + SLI without each exclusion; 4-tier multi-window burn rate (14.4x, 6x, 3x, 1x); load `config/slo.yaml` dynamically so judges can edit SLO/exclusions live without code changes.
- R2/R10: Attribution requires `object_kind`, `object_name`, `field`, `previous_value`, `current_value`, `change_event`, linked evidence (metric+log+trace), and `ruled_out[]`; decline (`NEEDS_REVIEW`) if evidence is thin. Never confuse `fx-rates-service` (edge) with `fx-rates-cache` (off-edge).
- R4/R5/R16: Validation order = field/type -> identifier -> idempotency -> auth/approval -> state precondition. Safety chain (code outside LLM) refuses human change <30m, emergency change, or GitOps self-heal conflict. Never close (`RESOLVED`) without `VERIFYING` both `cause_removed` and `symptom_resolved`.
- AI Provider: support `AI_PROVIDER=gemini|groq|openrouter` with `temperature=0`.

## STRICT TOKEN-SAVING RULE
- NEVER run `pytest`, `uvicorn`, `npm test`, `npm run build`, `docker`, or `curl` automatically after writing code.
- Write clean, lint-safe code and append all manual verification commands/steps to `TESTING.md`.
