# Agentic Software Engineering System — URL Shortener

Interview assignment deliverable. Built by Claude in a cloud workspace per the
plan in `docs/`, then handed off for you to run locally.

**Read `docs/LIMITATIONS.md` first** — one real constraint (Maven Central was
unreachable in the build sandbox) means the Java side is unit-tested by
inspection only until you run it on your own machine. Everything else
(orchestrator, database, console, all three scenarios, retry/rollback/safe-stop,
approval gates) was actually run and verified end-to-end, not just written.

## What this is

Not really a URL shortener project — it's a governed **agentic orchestration
engine** that runs a small SDLC (requirements → design → implementation →
testing/documentation → release) with real dependency gates, human approval
checkpoints, retry/rollback/safe-stop, and a full audit trail. The URL
shortener is the target system it builds, used as tangible proof the
orchestration produces real engineering output.

See `docs/ARCHITECTURE.md` for the full design and `docs/SCENARIOS.md` for
captured evidence of the three required scenarios (greenfield, brownfield,
ambiguous).

## Repo layout

```
orchestrator/         Python/FastAPI orchestration engine (the "manager")
url-shortener-service/ Spring Boot target system (its own git repo — see below)
console/               React single-page app (live pipeline status, approvals, audit log, metrics)
db/init/               Postgres schema (applied automatically by docker-compose)
docs/                  Architecture, setup, limitations, scenario evidence, final summary
docker-compose.yml     Single Postgres container, two schemas
```

`url-shortener-service/` is **its own git repository** (not a subdirectory of
this one) — its commit history is part of the deliverable evidence: every
commit is tagged `[run:<workflow_run_id>][stage=...]`, showing exactly which
orchestrator run produced which file. Run `git log --oneline` inside that
folder to see it.

## Quick start

See `docs/SETUP.md` for full step-by-step instructions. Short version:

```bash
docker compose up -d                      # Postgres, both schemas auto-created
cd orchestrator && cp .env.example .env && python -m venv venv
./venv/bin/pip install -r requirements.txt
./venv/bin/uvicorn app.main:app --reload  # http://localhost:8000

cd ../console && npm install && npm run dev   # http://localhost:5173

cd ../url-shortener-service && mvn spring-boot:run   # http://localhost:8080 — requires `mvn` on your machine, see LIMITATIONS.md
```

Note: this repo does **not** include a Maven wrapper (`mvnw`) — generating one
requires downloading `maven-wrapper.jar` from Maven Central, which was
unreachable from the build sandbox (see `docs/LIMITATIONS.md`). Use a
standalone Maven install on your machine, or run `mvn -N wrapper:wrapper`
once you have `mvn` working to generate `mvnw` yourself.

Open the console, click a run in the sidebar (or start a new one), and watch
it move through the pipeline live.
