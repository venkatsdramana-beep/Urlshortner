"""Computes reliability metrics from the audit_event / stage_execution tables
at query time, so the audit log stays the single source of truth (Section
3.7 of the architecture doc) rather than metrics drifting from a separately
tracked counter.
"""
from app.db import get_cursor, Json


def compute_metrics(run_id) -> dict:
    with get_cursor() as cur:
        cur.execute(
            "SELECT status, retry_count, started_at, ended_at FROM orchestrator.stage_execution WHERE workflow_run_id = %s",
            (run_id,),
        )
        stages = cur.fetchall()

        total = len(stages)
        passed = sum(1 for s in stages if s["status"] == "PASSED_GATE")
        rolled_back = sum(1 for s in stages if s["status"] in ("ROLLED_BACK", "SAFE_STOPPED"))
        total_retries = sum(s["retry_count"] or 0 for s in stages)

        durations = [
            (s["ended_at"] - s["started_at"]).total_seconds()
            for s in stages if s["started_at"] and s["ended_at"]
        ]
        retried_durations = [
            (s["ended_at"] - s["started_at"]).total_seconds()
            for s in stages if s["started_at"] and s["ended_at"] and (s["retry_count"] or 0) > 0
        ]

        started_ats = [s["started_at"] for s in stages if s["started_at"]]
        ended_ats = [s["ended_at"] for s in stages if s["ended_at"]]
        total_latency_ms = None
        if started_ats and ended_ats:
            total_latency_ms = (max(ended_ats) - min(started_ats)).total_seconds() * 1000

        metrics = {
            "total_stages": total,
            "passed_stages": passed,
            "success_rate": round(passed / total, 3) if total else 0,
            "retry_count": total_retries,
            "rollback_count": rolled_back,
            "mttr_seconds": round(sum(retried_durations) / len(retried_durations), 2) if retried_durations else None,
            "total_latency_ms": round(total_latency_ms, 1) if total_latency_ms is not None else None,
        }

        cur.execute(
            """
            INSERT INTO orchestrator.metric_snapshot
                (workflow_run_id, success_rate, retry_count, rollback_count, mttr_seconds, total_latency_ms)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (run_id, metrics["success_rate"], metrics["retry_count"], metrics["rollback_count"],
             metrics["mttr_seconds"], metrics["total_latency_ms"]),
        )
        return metrics
