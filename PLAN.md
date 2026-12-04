# CHA-BAGAN OPS AI — 22-Hour Execution Plan

## Status (commit `16b3912`)

| Wave | State | Notes |
|---|---|---|
| Wave 1 | Done | Core, ports, state machine, R1–R3, fixture + 3 reasoning adapters, FastAPI routes, architecture test. UI built in Next.js (not Vite). |
| Wave 2 | Mostly done | R4–R6 and R15–R16 done. **R17 not started:** no `backend/worker/`, no Postgres outbox, no :8002 instance. PostgreSQL-backed AuditStore is implemented (pooled, safe for concurrent schema bootstrap, append-only events, contract-tested against the memory store); this is storage only, not the R17 architecture. |
| Wave 3 | Started | `git_pr_saga.py` (R11, simulated) exists. R7–R10 and R12–R14 on scenarios I–Q not started. No ADRs or C4 diagram. |
| Wave 4 | Not started | — |

### Open gaps, in priority order
1. **R17.** Add `backend/worker/` and the shared outbox. Run 2 API instances behind `stack/lb/nginx.conf` on :8080. The current Postgres AuditStore persists individual operations but does not make multi-operation workflows atomic across API instances.
2. **Part II telemetry adapter.** `fixture_adapter.py` reads only A–H (`fixtures/`, `fixtures/corrected/`). I–Q in `fixtures/advanced/` need 72 h counters, OTLP traces and logs, and 4 change sources.
3. **Live stack adapters** (Prometheus, Loki, Tempo) for R7 and R9.
4. **R13 alerts and meta-telemetry, R14 calibration.**
5. **Docs:** 5 ADRs and a C4 diagram in `docs/`.
6. Never hard-code record IDs. Judges may regenerate fixtures with a new `--seed`.


## Wave 1 (Now – 4:00 PM | Checkpoint 1)
- Core Hexagonal domain (`backend/core/`), Ports, Section 9 State Machine, R1 (SLI + exclusions + 4-tier burn rate), R2 (Attribution + decline), R3 (Blast radius + severity).
- `fixture_adapter.py` (request path + metric path on `fixtures/corrected/`) + `rules_adapter.py` + `llm_adapter.py` + `fault_adapter.py`.
- FastAPI driving routes (`/services`, `/slo`, `/observations`, `/incidents`, `/scenarios/{id}/run`, `/health`, `/ready`) + `test_architecture.py`.
- React Vite UI shell with 1-click Role Switcher, Scenario Replay (A–E), and live SLO editor.

## Wave 2 (4:00 PM – 10:00 PM | Checkpoint 2)
- R4–R6 (7-guard Chain of Responsibility safety gate, ordered recovery ladder, idempotent execution + replay suppression, verification + human closure) for Scenarios F–H.
- R15–R16 (Bounded Agent trajectory viewer, L0–L3 autonomy toggle, Kill Switch, Scenario Q prompt-injection flagger, Scenario R fault adapter).
- R17 (2 FastAPI instances :8001/:8002 behind `stack/lb/nginx.conf` :8080 + separate `backend/worker/` + shared Postgres outbox).

## Wave 3 (10:00 PM – 6:00 AM | Part II Depth & Docs)
- R8–R12 (72h evaluator, latency/per-merchant SLI, 4 change sources, Git PR Saga, metastable retry storm) for Scenarios I–P.
- R7 + R13 (OTel Collector stack + 3 alerts from 14B + meta-telemetry) + R14 (calibration + operator correction reuse).
- 5 ADRs + C4 diagram in `docs/`. Hard Feature Freeze at 6:00 AM.

## Wave 4 (6:00 AM – 8:00 AM | Code Freeze)
- Execute full `TESTING.md` checklist across Scenarios A–R, chaos tests, and final commit before 8:00 AM.
