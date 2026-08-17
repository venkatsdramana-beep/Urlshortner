"""The dependency graph, gates, retry/rollback/safe-stop, and re-planning.

This is the core of the assignment's "critical differentiator" requirement.
See Section 3.2-3.6 of the architecture doc for the full design rationale.

Graph:
    requirements -> design -> implementation -> { testing, documentation } -> release_readiness

testing and documentation both depend only on implementation and are
executed concurrently (via asyncio.to_thread, genuine OS-thread
parallelism, not simulated) with a synchronization barrier before
release_readiness may start.
"""
import asyncio
import datetime
import uuid

from app.agent_client import AgentClient, AgentExecutionError
from app.audit import record_event, record_decision
from app.db import get_cursor, Json
from app.config import MAX_RETRIES
from app.stages import STAGE_HANDLERS

DEPENDENCIES = {
    "requirements": [],
    "design": ["requirements"],
    "implementation": ["design"],
    "testing": ["implementation"],
    "documentation": ["implementation"],
    "release_readiness": ["testing", "documentation"],
}

ALL_STAGES = list(DEPENDENCIES.keys())

# 'recoverable' -> roll back this stage and halt for re-planning on exhausted retries
# 'critical'    -> safe-stop the entire run on exhausted retries
CRITICALITY = {
    "requirements": "recoverable",
    "design": "recoverable",
    "implementation": "recoverable",
    "testing": "recoverable",
    "documentation": "recoverable",
    "release_readiness": "critical",
}


def _requires_approval(stage_name: str, output_artifact: dict) -> bool:
    if stage_name == "release_readiness":
        return True  # mandatory final gate, per Section 3.5
    if stage_name == "design":
        return bool(output_artifact.get("schema_change"))  # risk-based conditional gate
    return False


_agent = AgentClient()


class GraphRunner:

    def start_run(self, requirement_text: str, scenario_type: str, inject_failure_stage: str | None = None) -> uuid.UUID:
        with get_cursor() as cur:
            cur.execute(
                """
                INSERT INTO orchestrator.workflow_run (requirement_text, scenario_type, status)
                VALUES (%s, %s, 'RUNNING') RETURNING id
                """,
                (requirement_text, scenario_type),
            )
            run_id = cur.fetchone()["id"]
            for stage in ALL_STAGES:
                cur.execute(
                    """
                    INSERT INTO orchestrator.stage_execution (workflow_run_id, stage_name, status)
                    VALUES (%s, %s, 'PENDING')
                    """,
                    (run_id, stage),
                )
            record_event(cur, run_id, "run_started", {"requirement_text": requirement_text, "scenario_type": scenario_type})
        asyncio.run(self.advance(run_id, inject_failure_stage))
        return run_id

    async def advance(self, run_id: uuid.UUID, inject_failure_stage: str | None = None):
        """Execute every stage whose dependencies are satisfied, repeatedly,
        until the run completes, pauses for approval, or halts."""
        while True:
            with get_cursor() as cur:
                cur.execute(
                    "SELECT status FROM orchestrator.workflow_run WHERE id = %s", (run_id,)
                )
                run_status = cur.fetchone()["status"]
                if run_status in ("AWAITING_APPROVAL", "COMPLETED", "ROLLED_BACK", "SAFE_STOPPED"):
                    return

                cur.execute(
                    "SELECT stage_name, status FROM orchestrator.stage_execution WHERE workflow_run_id = %s",
                    (run_id,),
                )
                stage_status = {r["stage_name"]: r["status"] for r in cur.fetchall()}

            ready = [
                s for s in ALL_STAGES
                if stage_status[s] == "PENDING"
                and all(stage_status[d] == "PASSED_GATE" for d in DEPENDENCIES[s])
            ]
            if not ready:
                if all(stage_status[s] == "PASSED_GATE" for s in ALL_STAGES):
                    self._mark_run(run_id, "COMPLETED")
                return  # nothing ready and not all done -> blocked on approval/failure elsewhere

            fail_stage = inject_failure_stage if inject_failure_stage in ready else None
            results = await asyncio.gather(*[
                asyncio.to_thread(self._execute_stage, run_id, s, s == fail_stage)
                for s in ready
            ])

            if any(r == "HALTED" for r in results):
                return  # rollback / safe-stop / awaiting-approval — stop advancing

    def _execute_stage(self, run_id: uuid.UUID, stage_name: str, simulate_failure: bool) -> str:
        with get_cursor() as cur:
            cur.execute(
                """
                UPDATE orchestrator.stage_execution
                SET status = 'RUNNING', started_at = now()
                WHERE workflow_run_id = %s AND stage_name = %s
                """,
                (run_id, stage_name),
            )
            record_event(cur, run_id, "stage_started", {"stage": stage_name})
            cur.execute(
                "SELECT stage_name, output_artifact FROM orchestrator.stage_execution WHERE workflow_run_id = %s AND output_artifact IS NOT NULL",
                (run_id,),
            )
            context = {r["stage_name"]: r["output_artifact"] for r in cur.fetchall()}
            cur.execute("SELECT requirement_text, scenario_type FROM orchestrator.workflow_run WHERE id = %s", (run_id,))
            run_row = cur.fetchone()
            requirement_text = run_row["requirement_text"]
            scenario_type = run_row["scenario_type"]

        attempt = 0
        while True:
            try:
                handler = STAGE_HANDLERS[stage_name]
                # Injected failures fail every attempt, so retries visibly exhaust and
                # the demo can show the rollback/safe-stop path deterministically.
                output = handler(_agent, requirement_text, context, simulate_failure, str(run_id), scenario_type)
                return self._finalize_success(run_id, stage_name, output)
            except AgentExecutionError as exc:
                attempt += 1
                with get_cursor() as cur:
                    cur.execute(
                        """
                        UPDATE orchestrator.stage_execution
                        SET retry_count = %s, status = 'RETRYING'
                        WHERE workflow_run_id = %s AND stage_name = %s
                        """,
                        (attempt, run_id, stage_name),
                    )
                    record_event(cur, run_id, "stage_retry", {"stage": stage_name, "attempt": attempt, "error": str(exc)})
                if attempt > MAX_RETRIES:
                    return self._finalize_failure(run_id, stage_name, str(exc))
                continue

    def _finalize_success(self, run_id, stage_name, output_artifact: dict) -> str:
        with get_cursor() as cur:
            needs_approval = _requires_approval(stage_name, output_artifact)
            status = "AWAITING_APPROVAL" if needs_approval else "PASSED_GATE"
            cur.execute(
                """
                UPDATE orchestrator.stage_execution
                SET status = %s, output_artifact = %s, ended_at = now()
                WHERE workflow_run_id = %s AND stage_name = %s
                """,
                (status, Json(output_artifact), run_id, stage_name),
            )
            decision_text = (
                output_artifact.get("summary")
                or output_artifact.get("normalized_requirement")
                or output_artifact.get("api_design")
                or output_artifact.get("release_summary")
                or "(no summary field on this stage's output)"
            )
            record_decision(
                cur, run_id, stage_name,
                decision_text=str(decision_text)[:400],
                rationale=f"agent_mode={output_artifact.get('agent_mode', 'unknown')}",
            )
            if needs_approval:
                cur.execute(
                    """
                    SELECT id FROM orchestrator.stage_execution WHERE workflow_run_id = %s AND stage_name = %s
                    """,
                    (run_id, stage_name),
                )
                stage_execution_id = cur.fetchone()["id"]
                cur.execute(
                    "INSERT INTO orchestrator.approval (stage_execution_id) VALUES (%s)",
                    (stage_execution_id,),
                )
                cur.execute(
                    "UPDATE orchestrator.workflow_run SET status = 'AWAITING_APPROVAL', updated_at = now() WHERE id = %s",
                    (run_id,),
                )
                record_event(cur, run_id, "approval_requested", {"stage": stage_name})
                return "HALTED"
            record_event(cur, run_id, "stage_passed", {"stage": stage_name})
        return "OK"

    def _finalize_failure(self, run_id, stage_name, error_text: str) -> str:
        criticality = CRITICALITY[stage_name]
        final_status = "SAFE_STOPPED" if criticality == "critical" else "ROLLED_BACK"
        with get_cursor() as cur:
            cur.execute(
                """
                UPDATE orchestrator.stage_execution
                SET status = %s, ended_at = now()
                WHERE workflow_run_id = %s AND stage_name = %s
                """,
                (final_status, run_id, stage_name),
            )
            cur.execute(
                "UPDATE orchestrator.workflow_run SET status = %s, updated_at = now() WHERE id = %s",
                (final_status, run_id),
            )
            record_event(cur, run_id, f"stage_{final_status.lower()}", {"stage": stage_name, "error": error_text})
        return "HALTED"

    def _mark_run(self, run_id, status: str):
        with get_cursor() as cur:
            cur.execute(
                "UPDATE orchestrator.workflow_run SET status = %s, updated_at = now() WHERE id = %s",
                (status, run_id),
            )
            record_event(cur, run_id, "run_completed" if status == "COMPLETED" else "run_ended", {"status": status})

    def decide_approval(self, stage_execution_id: uuid.UUID, decision: str, decided_by: str, comment: str = ""):
        with get_cursor() as cur:
            cur.execute(
                "SELECT workflow_run_id, stage_name FROM orchestrator.stage_execution WHERE id = %s",
                (stage_execution_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise ValueError("stage_execution not found")
            run_id, stage_name = row["workflow_run_id"], row["stage_name"]

            cur.execute(
                """
                UPDATE orchestrator.approval
                SET decided_at = now(), decided_by = %s, decision = %s, comment = %s
                WHERE stage_execution_id = %s AND decided_at IS NULL
                """,
                (decided_by, decision, comment, stage_execution_id),
            )
            record_event(cur, run_id, "approval_decided", {"stage": stage_name, "decision": decision, "decided_by": decided_by})

            if decision == "approved":
                cur.execute(
                    """
                    UPDATE orchestrator.stage_execution SET status = 'PASSED_GATE'
                    WHERE id = %s
                    """,
                    (stage_execution_id,),
                )
                cur.execute(
                    "UPDATE orchestrator.workflow_run SET status = 'RUNNING', updated_at = now() WHERE id = %s",
                    (run_id,),
                )
            else:
                # Rejected: roll this stage back. Downstream stages remain PENDING
                # and are permanently blocked (their dependency never reaches
                # PASSED_GATE), which is the re-planning trigger described in
                # Section 3.6 — a human must submit a revised run to proceed.
                cur.execute(
                    "UPDATE orchestrator.stage_execution SET status = 'ROLLED_BACK' WHERE id = %s",
                    (stage_execution_id,),
                )
                cur.execute(
                    "UPDATE orchestrator.workflow_run SET status = 'ROLLED_BACK', updated_at = now() WHERE id = %s",
                    (run_id,),
                )
                record_event(cur, run_id, "stage_rolled_back", {"stage": stage_name, "reason": "rejected_at_gate"})
                return run_id

        asyncio.run(self.advance(run_id))
        return run_id
