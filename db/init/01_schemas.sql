-- Two logical schemas sharing one Postgres instance/container, per the
-- documented tech-stack rationale (single docker-compose service to
-- minimize environment setup time under a 2-day budget).

CREATE EXTENSION IF NOT EXISTS pgcrypto; -- provides gen_random_uuid() defensively across PG versions

CREATE SCHEMA IF NOT EXISTS orchestrator;
CREATE SCHEMA IF NOT EXISTS urlshortener;

-- =========================================================
-- Orchestrator schema: workflow state, gates, audit, metrics
-- =========================================================

CREATE TABLE IF NOT EXISTS orchestrator.workflow_run (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    requirement_text TEXT NOT NULL,
    scenario_type   TEXT NOT NULL CHECK (scenario_type IN ('greenfield', 'brownfield', 'ambiguous')),
    status          TEXT NOT NULL DEFAULT 'RUNNING'
                    CHECK (status IN ('RUNNING', 'AWAITING_APPROVAL', 'COMPLETED', 'ROLLED_BACK', 'SAFE_STOPPED')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS orchestrator.stage_execution (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workflow_run_id   UUID NOT NULL REFERENCES orchestrator.workflow_run(id) ON DELETE CASCADE,
    stage_name        TEXT NOT NULL CHECK (stage_name IN
                        ('requirements', 'design', 'implementation', 'testing', 'documentation', 'release_readiness')),
    status            TEXT NOT NULL DEFAULT 'PENDING'
                        CHECK (status IN ('PENDING', 'RUNNING', 'PASSED_GATE', 'AWAITING_APPROVAL',
                                           'FAILED', 'RETRYING', 'ROLLED_BACK', 'SAFE_STOPPED')),
    input_context     JSONB,
    output_artifact   JSONB,
    retry_count       INTEGER NOT NULL DEFAULT 0,
    started_at        TIMESTAMPTZ,
    ended_at          TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_stage_execution_run ON orchestrator.stage_execution(workflow_run_id);

CREATE TABLE IF NOT EXISTS orchestrator.decision_log (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workflow_run_id   UUID NOT NULL REFERENCES orchestrator.workflow_run(id) ON DELETE CASCADE,
    stage_name        TEXT NOT NULL,
    decision_text     TEXT NOT NULL,
    rationale         TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS orchestrator.approval (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    stage_execution_id  UUID NOT NULL REFERENCES orchestrator.stage_execution(id) ON DELETE CASCADE,
    requested_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at          TIMESTAMPTZ,
    decided_by          TEXT,
    decision            TEXT CHECK (decision IN ('approved', 'rejected')),
    comment              TEXT
);

CREATE TABLE IF NOT EXISTS orchestrator.audit_event (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workflow_run_id   UUID NOT NULL REFERENCES orchestrator.workflow_run(id) ON DELETE CASCADE,
    event_type        TEXT NOT NULL,
    payload           JSONB,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_event_run ON orchestrator.audit_event(workflow_run_id);

CREATE TABLE IF NOT EXISTS orchestrator.metric_snapshot (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workflow_run_id     UUID NOT NULL REFERENCES orchestrator.workflow_run(id) ON DELETE CASCADE,
    success_rate        NUMERIC,
    retry_count         INTEGER,
    rollback_count      INTEGER,
    mttr_seconds        NUMERIC,
    total_latency_ms    NUMERIC,
    captured_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- =========================================================
-- URL shortener schema: the target engineering artifact
-- =========================================================

CREATE TABLE IF NOT EXISTS urlshortener.url_mapping (
    id            BIGSERIAL PRIMARY KEY,
    short_code    VARCHAR(16) NOT NULL UNIQUE,
    long_url      TEXT NOT NULL,
    custom_alias  VARCHAR(64),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at    TIMESTAMPTZ,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS urlshortener.click_event (
    id              BIGSERIAL PRIMARY KEY,
    url_mapping_id  BIGINT NOT NULL REFERENCES urlshortener.url_mapping(id) ON DELETE CASCADE,
    clicked_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    referrer        TEXT,
    user_agent      TEXT
);
