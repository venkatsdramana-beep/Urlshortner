"""Helpers for writing to the audit_event and decision_log tables.

Every state transition in the orchestrator goes through record_event() so the
audit_event table is the single source of truth that both the metrics
computation and the console's audit view read from (Section 3.7 of the
architecture doc).
"""
from app.db import Json


def record_event(cur, workflow_run_id, event_type: str, payload: dict | None = None):
    cur.execute(
        """
        INSERT INTO orchestrator.audit_event (workflow_run_id, event_type, payload)
        VALUES (%s, %s, %s)
        """,
        (workflow_run_id, event_type, Json(payload or {})),
    )


def record_decision(cur, workflow_run_id, stage_name: str, decision_text: str, rationale: str = ""):
    cur.execute(
        """
        INSERT INTO orchestrator.decision_log (workflow_run_id, stage_name, decision_text, rationale)
        VALUES (%s, %s, %s, %s)
        """,
        (workflow_run_id, stage_name, decision_text, rationale),
    )
