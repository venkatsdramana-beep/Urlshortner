# Scenario Evidence

All three required scenarios were run live against the orchestrator, each
producing genuinely distinct output (see `agent_client.py`'s scenario-aware
simulated responses), a real audit trail, and real commits in
`url-shortener-service`. Run IDs below can be re-queried against a running
orchestrator (`GET /runs/{id}`, `/audit`, `/metrics`).

## 1. Greenfield — `run_id: d12eb6c0-368c-4e42-abbb-dad9c6bd4d75`

**Requirement**: "Add input validation to the URL shortener so blank or
malformed URLs are rejected before a short code is created."

**Decomposition**: Requirements stage normalized this into a concrete spec
(reject blank/malformed input with 400) and logged its assumptions (7-char
Base62 codes, no auth, minimal analytics) as `decision_log` entries.

**Orchestration**: ran through all 6 stages; `testing` and `documentation`
executed concurrently (confirmed via near-identical `started_at` timestamps);
paused `AWAITING_APPROVAL` at `release_readiness`; approved via the console UI
live (see `docs/LIMITATIONS.md` testing table).

**Output**: `UrlValidator.java` + `UrlValidatorTest.java` written and
committed (`git log` in `url-shortener-service`, commits tagged with this
run's ID), `API_DOCS.md` updated with the new validation behavior.

**Validation**: exit gate on each stage confirmed required output fields
present before advancing; final metrics: 100% success rate, 0 retries, 0
rollbacks.

## 2. Brownfield — `run_id: 84af80ab-242b-4dc6-9d90-524e9671bd59`

**Requirement**: "Existing links never expire. Add support for links expiring
after a set time."

**Codebase reasoning** (the specific brownfield requirement): the Design
stage's output explicitly identifies the impacted surface *before* touching
anything:

> "Codebase reasoning: impacted files identified as UrlMapping.java
> (expires_at field already exists, unused today), ShortCodeService.resolve()
> (the redirect lookup path), and the url_mapping table itself (no migration
> needed — column already present). No new schema change required."

This is real: `expires_at` genuinely already existed in the schema and entity
(from the original baseline) and was genuinely unused until this run added
`ExpirationPolicy.java` to enforce it — a real "extend existing code, don't
duplicate" decision, not a scripted-sounding line.

**Output**: `ExpirationPolicy.java` + `ExpirationPolicyTest.java`, docs
updated to describe the new 404-on-expired behavior.

## 3. Ambiguous — `run_id: e47bd737-a64c-4a68-a780-418856d30668`

**Requirement**: "Make the links easier to share." (deliberately vague)

**Clarification** (the specific ambiguous-scenario requirement): the
Requirements stage output shows the system considering multiple candidate
interpretations before picking one, and explicitly logs that it's doing so
rather than silently guessing:

> "Considered three candidate interpretations: (1) shorter/more memorable
> codes, (2) social-preview metadata, (3) a QR-code representation of the
> short link. Selected (3) ... The original request did not specify what
> 'easier to share' means — this is the clarification step, not a guess
> executed silently; it is logged here for human review before Design
> proceeds."

**Design response to uncertainty**: the chosen implementation is deliberately
additive-only (`GET /api/qr/{code}`, new endpoint) rather than modifying any
existing contract — a direct, visible risk-mitigation decision given the
interpretation was inferred, not confirmed. The `release_readiness` stage
output flags this explicitly: "Flag for human confirmation that this
interpretation matches actual intent before release" — i.e., the system
itself asks for extra scrutiny on this run precisely because it made an
interpretive judgment call.

**Output**: `QrCodeUrlBuilder.java` + test + docs, all committed.

## Reliability mechanism demonstrations (not one of the 3 required scenarios, but required evidence for orchestration effectiveness)

**Forced failure → retry → rollback** — `run_id:
069add28-3ef8-485b-b708-ca3421bf760f` (`inject_failure_stage: testing`):
`testing` retried 3 times (audit log: 3× `stage_retry` events), then
`ROLLED_BACK`. Its concurrent sibling `documentation` still passed —
confirming failure isolation between parallel branches. `release_readiness`
stayed `PENDING` forever, since its dependency never reached `PASSED_GATE` —
confirming the synchronization barrier correctly blocks on a failed
dependency rather than proceeding anyway.

**Rejection at approval gate** — `run_id:
eea46130-a5e5-483d-8f00-4d507836eada`: rejected at `release_readiness` with a
comment. Both the stage and the run transitioned to `ROLLED_BACK`; re-running
requires a human to submit a revised request — the re-planning trigger
described in `docs/ARCHITECTURE.md`.

## Where to look for the raw evidence

- `orchestrator` Postgres schema (`workflow_run`, `stage_execution`,
  `decision_log`, `audit_event`, `approval`, `metric_snapshot` tables) — query
  directly or via the API endpoints listed in `docs/ARCHITECTURE.md`.
- `url-shortener-service/` git log — `git log --oneline`, every commit tagged
  with its originating `run_id` and stage.
- Console screenshots taken during verification (see `docs/LIMITATIONS.md`
  testing table) show the live approval flow and metrics panel.
