# Setup Instructions

Written for the tool versions confirmed working on your machine during this
project: Git 2.55, JDK 21 (Temurin), Python 3.12, Node 25 / npm, Docker
Desktop 29. Commands below are PowerShell.

## 1. Start Postgres

```powershell
cd agentic-url-shortener
docker compose up -d
docker ps   # confirm the "agentic-postgres" container is healthy
```

The schema in `db/init/01_schemas.sql` is applied automatically the first
time the container initializes its data volume. If you need to re-apply it
after changing the SQL, remove the volume first: `docker compose down -v`
then `docker compose up -d` again.

## 2. Start the orchestrator

```powershell
cd orchestrator
copy .env.example .env
python -m venv venv
.\venv\Scripts\pip install -r requirements.txt
.\venv\Scripts\uvicorn app.main:app --reload
```

Check it's up: open `http://localhost:8000/health` — should show
`{"status":"ok","agent_mode":"simulated"}`. `agent_mode` will say `"real"`
once you add a real `ANTHROPIC_API_KEY` to `.env` (a separate API key from
console.anthropic.com — not your Claude Pro chat subscription; see
`docs/LIMITATIONS.md` for what changes when you do this).

## 3. Start the console

In a new terminal:

```powershell
cd console
npm install
npm run dev
```

Open `http://localhost:5173`. You should see the run list on the left; click
"Start run" to kick off a new pipeline, or click an existing run to watch its
timeline, approve/reject pending gates, and see the audit log and metrics
live.

## 4. Build/run the Spring Boot target system

This was the one piece not verified end-to-end in the build sandbox (Maven
Central was unreachable there — see `docs/LIMITATIONS.md`) — confirmed
working once run on an actual machine with internet access.

```powershell
cd url-shortener-service
mvn spring-boot:run
```

It connects to the same Postgres container (`urlshortener` schema, already
created by step 1) on `localhost:8080`. Verify with `Invoke-RestMethod`
(preferred on Windows — it's a native PowerShell cmdlet, so there's no
external-process command-line re-quoting to go wrong, unlike `curl.exe`):

```powershell
Invoke-RestMethod -Uri http://localhost:8080/api/shorten -Method Post -ContentType "application/json" -Body '{"longUrl":"https://example.com"}'
# copy the returned shortCode, then:
Invoke-WebRequest -Uri http://localhost:8080/<shortCode> -MaximumRedirection 0 -ErrorAction SilentlyContinue
# check the response: StatusCode 302, Headers.Location = https://example.com
```

If you'd rather use `curl.exe`: PowerShell rebuilds the command line it hands
to external processes, which can mangle embedded double-quotes inside a
single-quoted JSON body — if you see a generic `{"status":400,...}` error
with no specific message, that's this happening, not a bug in the app.
`Invoke-RestMethod` avoids the issue entirely since it's not an external
process.

Run the unit tests: `mvn test`.

## 5. Reproduce the three required scenarios

The orchestrator already ran these once during the build (see
`docs/SCENARIOS.md` for the captured evidence and run IDs), but you can
re-run them yourself once steps 1–2 are up:

```powershell
# Greenfield
Invoke-RestMethod -Uri http://localhost:8000/runs -Method Post -ContentType "application/json" `
  -Body '{"requirement_text": "Add input validation to the URL shortener.", "scenario_type": "greenfield"}'

# Brownfield
Invoke-RestMethod -Uri http://localhost:8000/runs -Method Post -ContentType "application/json" `
  -Body '{"requirement_text": "Existing links never expire. Add support for links expiring after a set time.", "scenario_type": "brownfield"}'

# Ambiguous
Invoke-RestMethod -Uri http://localhost:8000/runs -Method Post -ContentType "application/json" `
  -Body '{"requirement_text": "Make the links easier to share.", "scenario_type": "ambiguous"}'
```

Each will pause `AWAITING_APPROVAL` at `release_readiness` — approve via the
console, or:

```powershell
Invoke-RestMethod -Uri http://localhost:8000/approvals/<stage_execution_id>/decide -Method Post `
  -ContentType "application/json" -Body '{"decision": "approved", "decided_by": "you"}'
```

(Preferring `Invoke-RestMethod`/`Invoke-WebRequest` over `curl.exe` throughout
this doc for the same reason as Step 4 — no external-process quote-mangling
risk on Windows. If you're on macOS/Linux, `curl` works fine as originally
written, without the `.exe` suffix.)

## 6. Demo the failure/retry/rollback mechanism

```powershell
Invoke-RestMethod -Uri http://localhost:8000/runs -Method Post -ContentType "application/json" `
  -Body '{"requirement_text": "Demo forced failure.", "scenario_type": "greenfield", "inject_failure_stage": "testing"}'
```

Watch the console: the `testing` node retries three times then goes red
(`ROLLED_BACK`), while `documentation` (its concurrent sibling) still passes,
and `release_readiness` stays permanently `PENDING` — a clean, live
demonstration of retry exhaustion, rollback, and the synchronization barrier
all in one call.

## Troubleshooting

- **Orchestrator can't connect to Postgres**: confirm `docker ps` shows the
  container healthy, and that `DATABASE_URL` in `orchestrator/.env` matches
  `docker-compose.yml` (`appuser` / `apppassword` / `appdb`).
- **`mvn` not found**: see the earlier setup conversation — either install
  Maven manually (maven.apache.org/download.cgi, add `bin` to PATH) or run
  `mvn -N wrapper:wrapper` once you have any working `mvn` to generate a
  project-local `mvnw`.
- **Console shows a CORS or network error**: confirm the orchestrator is
  running on port 8000 — `console/src/api.js` hardcodes
  `http://localhost:8000`.
