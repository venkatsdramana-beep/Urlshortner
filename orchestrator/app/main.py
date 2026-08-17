from typing import Optional, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.config import AGENT_MODE
from app.db import get_cursor
from app.graph import GraphRunner, ALL_STAGES
from app.metrics import compute_metrics

app = FastAPI(title="Agentic SDLC Orchestrator", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # local prototype only — not for production
    allow_methods=["*"],
    allow_headers=["*"],
)

runner = GraphRunner()


class StartRunRequest(BaseModel):
    requirement_text: str
    scenario_type: Literal["greenfield", "brownfield", "ambiguous"]
    inject_failure_stage: Optional[str] = None


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    decided_by: str = "reviewer"
    comment: str = ""


@app.get("/health")
def health():
    return {"status": "ok", "agent_mode": AGENT_MODE}


@app.post("/runs")
def start_run(req: StartRunRequest):
    if req.inject_failure_stage and req.inject_failure_stage not in ALL_STAGES:
        raise HTTPException(400, f"inject_failure_stage must be one of {ALL_STAGES}")
    run_id = runner.start_run(req.requirement_text, req.scenario_type, req.inject_failure_stage)
    return get_run_detail(run_id)


@app.get("/runs")
def list_runs():
    with get_cursor() as cur:
        cur.execute(
            "SELECT id, requirement_text, scenario_type, status, created_at, updated_at "
            "FROM orchestrator.workflow_run ORDER BY created_at DESC"
        )
        return cur.fetchall()


@app.get("/runs/{run_id}")
def get_run_detail(run_id: UUID):
    with get_cursor() as cur:
        cur.execute("SELECT * FROM orchestrator.workflow_run WHERE id = %s", (run_id,))
        run = cur.fetchone()
        if run is None:
            raise HTTPException(404, "run not found")
        cur.execute(
            "SELECT * FROM orchestrator.stage_execution WHERE workflow_run_id = %s ORDER BY created_at",
            (run_id,),
        )
        stages = cur.fetchall()
        cur.execute(
            "SELECT * FROM orchestrator.decision_log WHERE workflow_run_id = %s ORDER BY created_at",
            (run_id,),
        )
        decisions = cur.fetchall()
    return {"run": run, "stages": stages, "decisions": decisions}


@app.get("/runs/{run_id}/audit")
def get_audit(run_id: UUID):
    with get_cursor() as cur:
        cur.execute(
            "SELECT * FROM orchestrator.audit_event WHERE workflow_run_id = %s ORDER BY created_at",
            (run_id,),
        )
        return cur.fetchall()


@app.get("/runs/{run_id}/metrics")
def get_metrics(run_id: UUID):
    with get_cursor() as cur:
        cur.execute("SELECT id FROM orchestrator.workflow_run WHERE id = %s", (run_id,))
        if cur.fetchone() is None:
            raise HTTPException(404, "run not found")
    return compute_metrics(run_id)


@app.get("/pending-approvals")
def pending_approvals():
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT a.id AS approval_id, se.id AS stage_execution_id, se.stage_name,
                   se.output_artifact, wr.id AS workflow_run_id, wr.requirement_text, a.requested_at
            FROM orchestrator.approval a
            JOIN orchestrator.stage_execution se ON se.id = a.stage_execution_id
            JOIN orchestrator.workflow_run wr ON wr.id = se.workflow_run_id
            WHERE a.decided_at IS NULL
            ORDER BY a.requested_at
            """
        )
        return cur.fetchall()


@app.post("/approvals/{stage_execution_id}/decide")
def decide_approval(stage_execution_id: UUID, req: ApprovalDecisionRequest):
    try:
        run_id = runner.decide_approval(stage_execution_id, req.decision, req.decided_by, req.comment)
    except ValueError as exc:
        raise HTTPException(404, str(exc))
    return get_run_detail(run_id)
