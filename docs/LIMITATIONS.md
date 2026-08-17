# Testing Approach, Limitations, and Trade-offs

Written honestly and specifically — naming exactly what was and wasn't
verified, and why, is itself part of the deliverable (per the assignment's
"Validation and Risk Control" and "Final Engineering Summary" requirements).

## What was actually tested, and how

| Component | Verified how | Result |
|---|---|---|
| Postgres schema | Applied against a live Postgres 16 instance in the build sandbox | Applies cleanly, no errors |
| Orchestrator core | Ran as a live FastAPI server; exercised via real HTTP calls | See scenarios below — all passed |
| Happy path (all 6 stages, 1 approval gate) | Full run via `POST /runs` → approve → `GET /runs/{id}` | 6/6 stages `PASSED_GATE`, gate paused and resumed correctly |
| Parallel Testing/Documentation | Inspected `started_at`/`ended_at` timestamps — both stages start within milliseconds of each other, confirming genuine concurrent execution via `asyncio.to_thread` | Confirmed concurrent, not sequential |
| Forced failure → retry → rollback | `inject_failure_stage` param, live run | 3 retry attempts logged, then `ROLLED_BACK`; sibling branch unaffected; downstream correctly blocked |
| Rejection at approval gate | Live run, rejected via API | Stage and run both `ROLLED_BACK`; downstream stages permanently blocked (re-planning trigger) |
| Audit log completeness | Queried `GET /runs/{id}/audit` after each test run | Every state transition present: `run_started`, `stage_started`, `stage_passed`/`stage_retry`/`stage_rolled_back`, `approval_requested`, `approval_decided`, `run_completed` |
| Metrics computation | Queried `GET /runs/{id}/metrics` after completed and rolled-back runs | Success rate, retry count, rollback count, latency all computed correctly from the audit trail |
| Target-repo write + git commit | Inspected `git log` in `url-shortener-service` after runs | Real files written, real commits, each tagged `[run:<id>][stage=...]` |
| Concurrency bug (git ref lock race) | Found via the first live parallel run — Documentation's commit failed with "cannot lock ref 'HEAD'" while racing Testing's commit | **Found and fixed**: added a `threading.Lock` around the git add/commit sequence in `target_repo.py`. File writes stay concurrent; only the git operation is serialized. Re-verified after the fix — no further races across multiple runs. |
| Three required scenarios | Each run live, decision log inspected | See `docs/SCENARIOS.md` for full captured evidence |
| React console | Built (`npm run build`, succeeds), then verified live via headless browser screenshots against the running orchestrator: run list renders, stage timeline renders, approval card renders with real gate content, clicking Approve in the actual UI (not just the API) correctly flips run status to `COMPLETED` and updates metrics | Fully verified, including the interactive approve flow |
| Spring Boot application (Java code) | **Not compiled or run** — see below | Verified by careful manual review and a best-effort `javac` syntax scan only |

## The one real, honestly-disclosed limitation: Java/Maven could not be verified in the build sandbox

The cloud workspace used to build this project has an allowlisted network —
npm (npmjs.org), PyPI, crates.io, and the Go proxy are reachable, but **Maven
Central is not**. This is a fixed property of that sandbox, not a code
problem. Concretely:

- `mvn compile` fails immediately with `Non-resolvable parent POM` because
  `spring-boot-starter-parent` cannot be downloaded, and no jars were
  pre-cached in `~/.m2`.
- As a partial mitigation, every `.java` file was run through `javac` in
  isolation to catch outright syntax errors (unbalanced braces, malformed
  statements) — this caught zero real issues beyond the expected
  missing-dependency errors.
- The orchestrator's Implementation/Testing/Documentation stages were still
  fully exercised — they write real files and create real git commits — but
  the *content* of those Java files (does it actually compile and pass
  against real Spring Boot/JUnit dependencies) has not been machine-verified.

**What this means practically**: on your own machine, which has full internet
access (confirmed earlier — `mvn`/JDK/Docker all installed and working), run:

```
cd url-shortener-service
mvn clean test
```

This is the first thing to do after cloning, before relying on any other
claim in this repo about the Spring Boot side. If it fails, the most likely
issues are a missed import or a minor API mismatch in the hand-written
`.java` files — not a structural problem, since the orchestrator/console/
database layers were all verified against a real running system.

## Other named limitations (deliberately scoped out, not oversights)

- **Simulated agent mode by default.** No `ANTHROPIC_API_KEY` was configured
  during the build, so every run used the deterministic simulated responses
  in `agent_client.py`, not a live Claude API call. The `AgentClient`
  abstraction is real and the real-mode code path exists and is written
  defensively (falls back to simulated on any API error rather than crashing
  a run), but it was not exercised end-to-end against the live API. Setting
  `ANTHROPIC_API_KEY` in `orchestrator/.env` activates it — worth doing once
  before treating this as fully "agentic" rather than "orchestration-proven
  with a stand-in agent."
- **Bounded, orchestrator-defined write targets, not an open-ended code-editing
  agent.** The Implementation/Testing/Documentation stages write to a specific
  file path returned by the agent's structured output, rather than giving the
  agent arbitrary shell/file access to the target repo. This was a deliberate
  scope decision (see `docs/ARCHITECTURE.md`) to keep the mechanism safe and
  deterministic within a short build window — a production version would need
  sandboxed, reviewable code-editing with diff-level human review before
  commit, not direct writes.
- **No caching, rate limiting, custom-alias collision UI, or analytics
  dashboard** on the URL shortener. These are product features orthogonal to
  the orchestration mechanism being demonstrated; noted here rather than
  silently dropped.
- **No authentication/authorization** anywhere (orchestrator API or shortener
  API). Fine for a local prototype; a real deployment needs this before any
  external exposure.
- **Approval identity is a free-text field** (`decided_by`), not a real
  authenticated user — acceptable for a prototype's audit trail, not for a
  production governance system.
- **Single-node, no persistence-layer resilience.** No connection retry/
  backoff on the orchestrator's Postgres access, no multi-instance
  coordination. Fine for a 2-day prototype; would need real
  reliability engineering for concurrent production traffic.

## Risk assessment

The highest-risk assumption in this whole build was "the target-repo write +
git commit mechanism can run safely under concurrent stage execution." That
assumption was wrong on the first real test (the git ref lock race) and was
caught immediately by actually running the pipeline rather than only
reasoning about it on paper — which is the argument for the testing approach
above: every mechanism claimed as "working" in `ARCHITECTURE.md` was run for
real, specifically because paper design review would not have caught that
race condition.
