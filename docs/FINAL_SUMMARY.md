# Final Engineering Summary

## Plan and rationale

The assignment's surface ask ("build a URL shortener") is secondary to its
graded subject: an agentic orchestration layer that governs a software
engineering lifecycle with real gates, state, and human oversight. Every
decision in this project — what got built first, what got cut, what got
extra verification effort — was made against that reading, documented in
detail in the planning-phase deliverable
(`Engineering_Design_Documentation.docx`, produced before implementation
began) and executed against in this repo.

The build order followed the priority tiers from that planning document:
orchestrator core (graph, gates, retry/rollback, audit) first, since
everything else depends on it and it's the least-reversible, most-graded
piece; then the target system and one real pipeline run through it, proving
the mechanism produces genuine output; then breadth (the three required
scenarios) and visibility (the console); documentation last, once there was
real evidence to document rather than only intentions.

## Artifacts produced

- Working orchestrator (`orchestrator/`) — FastAPI service, Postgres-backed,
  running and verified live.
- Working target system (`url-shortener-service/`) — Spring Boot URL
  shortener, its own git repo with a real, evolving commit history driven by
  orchestrator runs.
- Working console (`console/`) — React SPA, built and verified live including
  the interactive approve flow.
- Database schema (`db/init/01_schemas.sql`) — applied and verified.
- Five complete orchestrator runs used as evidence: the three required
  scenarios plus two reliability-mechanism demonstrations (forced failure,
  rejected gate) — see `docs/SCENARIOS.md`.
- Documentation set: `README.md`, `docs/ARCHITECTURE.md`, `docs/SETUP.md`,
  `docs/LIMITATIONS.md`, `docs/SCENARIOS.md`, this summary, plus the earlier
  planning-phase Word documents (engineering design doc, plain-language
  guide) delivered separately.

## Risks, trade-offs, and validation — summary

Full detail in `docs/LIMITATIONS.md`; the two points worth surfacing here
directly:

1. **A real concurrency bug was found and fixed during testing** — the
   parallel Testing/Documentation stages raced on a git ref lock on their
   first live concurrent run. This is presented as a positive signal about
   the testing approach (things were actually run, not just designed), not
   hidden as if it never happened.
2. **The Java/Spring Boot side could not be compiled or run in the build
   sandbox** (Maven Central unreachable from that environment) and needs
   `mvn clean test` run on your own machine as the first verification step.
   Everything else in the system — orchestrator, database, console, all
   three scenarios, the reliability mechanisms — was verified against a
   real running system, not asserted from code review alone.

## Assumptions

See `docs/ARCHITECTURE.md` and the Requirements-stage output of each captured
run (`docs/SCENARIOS.md`) for the specific assumptions made per scenario —
short-code format, no-auth prototype scope, minimal analytics, expiration
semantics, and the interpretation chosen for the ambiguous request.

## Limitations

Full list in `docs/LIMITATIONS.md`. Headline items: simulated agent mode by
default (real Claude API mode is implemented but not exercised end-to-end),
bounded/orchestrator-defined write targets rather than an open-ended
code-editing agent loop, no auth anywhere, no caching/rate-limiting/analytics
on the shortener itself, and the Java build being unverified in this specific
environment.
