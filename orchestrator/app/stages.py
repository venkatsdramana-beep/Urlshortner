"""Concrete stage handlers.

Each handler has the same shape: (agent_client, requirement_text, context,
simulate_failure, run_id, scenario_type) -> output_artifact dict. This
uniform shape is what lets GraphRunner treat every stage generically
(Section 3.3 of the architecture doc — the stage execution contract).
"""
from app.agent_client import AgentClient
from app.target_repo import write_and_commit


def requirements_handler(agent: AgentClient, requirement_text, context, simulate_failure, run_id, scenario_type):
    return agent.run_stage("requirements", requirement_text, context, simulate_failure, scenario_type)


def design_handler(agent: AgentClient, requirement_text, context, simulate_failure, run_id, scenario_type):
    return agent.run_stage("design", requirement_text, context, simulate_failure, scenario_type)


def implementation_handler(agent: AgentClient, requirement_text, context, simulate_failure, run_id, scenario_type):
    result = agent.run_stage("implementation", requirement_text, context, simulate_failure, scenario_type)
    commit_hash = write_and_commit(
        result["file_path"],
        result["code_snippet"],
        f"[run:{run_id}][stage=implementation] {result['summary']}",
    )
    result["commit_hash"] = commit_hash
    return result


def testing_handler(agent: AgentClient, requirement_text, context, simulate_failure, run_id, scenario_type):
    result = agent.run_stage("testing", requirement_text, context, simulate_failure, scenario_type)
    commit_hash = write_and_commit(
        result["test_file_path"],
        result["test_code"],
        f"[run:{run_id}][stage=testing] {result['summary']}",
    )
    result["commit_hash"] = commit_hash
    return result


def documentation_handler(agent: AgentClient, requirement_text, context, simulate_failure, run_id, scenario_type):
    result = agent.run_stage("documentation", requirement_text, context, simulate_failure, scenario_type)
    commit_hash = write_and_commit(
        "API_DOCS.md",
        _append_doc_section(result["doc_section"], run_id),
        f"[run:{run_id}][stage=documentation] {result['summary']}",
    )
    result["commit_hash"] = commit_hash
    return result


def release_readiness_handler(agent: AgentClient, requirement_text, context, simulate_failure, run_id, scenario_type):
    return agent.run_stage("release_readiness", requirement_text, context, simulate_failure, scenario_type)


def _append_doc_section(section_text: str, run_id) -> str:
    from pathlib import Path
    from app.config import TARGET_REPO_PATH
    doc_path = (Path(__file__).resolve().parent.parent / TARGET_REPO_PATH / "API_DOCS.md").resolve()
    existing = doc_path.read_text() if doc_path.exists() else "# API Documentation\n"
    return existing + f"\n<!-- added by run:{run_id} -->\n" + section_text


STAGE_HANDLERS = {
    "requirements": requirements_handler,
    "design": design_handler,
    "implementation": implementation_handler,
    "testing": testing_handler,
    "documentation": documentation_handler,
    "release_readiness": release_readiness_handler,
}
