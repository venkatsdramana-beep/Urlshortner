# Architecture Overview

This describes what was actually built and verified, not just planned — every
claim below was exercised via a running orchestrator, a real Postgres
database, real git commits, and a live console (see `docs/SCENARIOS.md` for
the evidence).

## Components

| Component | Tech | Role |
|---|---|---|
| Orchestrator | Python 3.11 / FastAPI | Control plane: owns the stage graph, gates, state, retries, audit log, metrics |
| Target system | Java 21 / Spring Boot | The URL shortener the orchestrator builds — its own independent git repo |
| Console | React (Vite) | Live view of pipeline state, approvals, audit log, metrics; polls the orchestrator's REST API |
| State store | PostgreSQL 16 | One instance, two schemas: `orchestrator` (workflow state/audit) and `urlshortener` (the target app's data) |

## Stage graph

```
requirements → design → implementation → { testing ‖ documentation } → release_readiness
```

`testing` and `documentation` both depend only on `implementation` and run
concurrently via `asyncio.to_thread` — genuine OS-thread parallelism, not
simulated — with `release_readiness` as the synchronization barrier that
waits for both. This is implemented in `orchestrator/app/graph.py`.

## Stage execution contract

Every stage handler (`orchestrator/app/stages.py`) has the same shape:
precondition (dependencies satisfied) → execute (call `AgentClient`, the LLM
boundary) → postcondition (does the output satisfy the stage's gate rule).
This uniform contract is what lets `GraphRunner` treat every stage generically
rather than hardcoding logic per stage.

## Governance mechanics (verified, not just designed)

- **Approval gates**: `release_readiness` always requires human approval;
  `design` requires it conditionally, when the output flags a schema change.
  A gated stage sets `status = AWAITING_APPROVAL` and the whole run pauses —
  confirmed live via the console (see `docs/SCENARIOS.md`).
- **Bounded retry**: each stage gets `MAX_RETRIES` (default 2) attempts. When
  a failure is injected (`inject_failure_stage` on `POST /runs`, used for the
  demo), the stage retries 3 times total, then the run transitions to
  `ROLLED_BACK` — verified live, see the forced-failure run in
  `docs/SCENARIOS.md`.
- **Rollback / safe-stop**: stage criticality (`orchestrator/app/graph.py`,
  `CRITICALITY` dict) decides which: `recoverable` stages roll back and halt
  for re-planning; `release_readiness` is `critical` and safe-stops the whole
  run on exhausted retries.
- **Rejection re-planning**: rejecting an approval marks that stage
  `ROLLED_BACK` and the workflow `ROLLED_BACK`; downstream stages stay
  `PENDING` forever since their dependency never reaches `PASSED_GATE` — a
  human must submit a revised run to proceed. Verified live.
- **Audit trail**: every state transition writes an `audit_event` row
  (`orchestrator/app/audit.py`). Metrics (success rate, retry count, rollback
  count, latency) are computed from this table at query time
  (`orchestrator/app/metrics.py`), so the audit log is the single source of
  truth rather than a separately-tracked counter.
- **Decision lineage**: each stage's key decision is written to
  `decision_log`, giving a human-readable trace of *why*, not just *what* —
  visible in both the API (`GET /runs/{id}`) and the console.

## Agent execution boundary

`orchestrator/app/agent_client.py` is the only place that talks to an LLM.
It runs in one of two modes, chosen automatically by whether
`ANTHROPIC_API_KEY` is set:

- **real** — calls the Claude API and parses a structured JSON response.
- **simulated** (the default, and what every verification in this repo used)
  — returns deterministic, clearly-labeled (`"agent_mode": "simulated"`)
  responses. Critically, these are **scenario-aware**: greenfield,
  brownfield, and ambiguous requests each produce genuinely different
  requirements/design/implementation/testing/documentation output (see
  `_SIMULATED_RESPONSES` in `agent_client.py`), not the same template
  reworded. This is what makes the three captured scenarios distinguishable
  evidence rather than three runs of the same content.

This boundary is a deliberate scope decision: the Implementation/Testing/
Documentation stages write to a small set of orchestrator-determined target
files (via `orchestrator/app/target_repo.py`, which also does the `git commit`
tying each file back to its `workflow_run_id`), rather than an open-ended
code-editing agent loop with arbitrary write access. See `docs/LIMITATIONS.md`
for why, and what a larger version would look like.

## Data model

```
orchestrator schema:
  workflow_run(id, requirement_text, scenario_type, status, ...)
  stage_execution(id, workflow_run_id, stage_name, status, retry_count, output_artifact JSONB, ...)
  decision_log(id, workflow_run_id, stage_name, decision_text, rationale)
  approval(id, stage_execution_id, decision, decided_by, comment)
  audit_event(id, workflow_run_id, event_type, payload JSONB)
  metric_snapshot(id, workflow_run_id, success_rate, retry_count, rollback_count, mttr_seconds, total_latency_ms)

urlshortener schema:
  url_mapping(id, short_code, long_url, custom_alias, expires_at, is_active)
  click_event(id, url_mapping_id, clicked_at, referrer, user_agent)
```

Full DDL: `db/init/01_schemas.sql` — applied automatically by
`docker-compose up` on first run.

## API surface (orchestrator, port 8000)

| Endpoint | Purpose |
|---|---|
| `POST /runs` | Start a run (`requirement_text`, `scenario_type`, optional `inject_failure_stage` for demos) |
| `GET /runs` / `GET /runs/{id}` | List / inspect a run and its stages + decision log |
| `GET /runs/{id}/audit` | Full audit event trail |
| `GET /runs/{id}/metrics` | Computed reliability metrics |
| `GET /pending-approvals` | Every stage currently awaiting a human decision, across all runs |
| `POST /approvals/{stage_execution_id}/decide` | Approve or reject a gate |

## Why this tech stack

Full comparative rationale (with rejected alternatives) is in the delivered
`Engineering_Design_Documentation.docx` from the planning phase. Summary:
Java/Spring Boot for the target system (fastest reliable path to credible
running code); Python/FastAPI with a hand-rolled state machine for the
orchestrator (Python owns the agentic-AI ecosystem, and a small hand-rolled
graph is fully defensible under a tight deadline vs. an unfamiliar framework);
Postgres for both stores (one container, JSONB for semi-structured audit
data); React for the console (fastest legitimate path to a small live-polling
UI).
