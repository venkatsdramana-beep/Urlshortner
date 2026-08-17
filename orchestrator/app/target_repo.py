"""Applies an Implementation/Testing/Documentation stage's output artifact to
the actual target repository (the Spring Boot URL shortener) and commits it,
so the git log itself becomes part of the audit trail — a git commit tagged
with the workflow_run_id is cheap, real evidence that the orchestrator drove
genuine engineering output, per Section 3.1 of the architecture doc.

Writes are deliberately constrained to a path the stage output specifies
under the target repo root, rather than allowing arbitrary shell/file
access — a bounded, orchestrator-controlled write, not an open-ended
code-editing agent loop. See docs/limitations.md.
"""
import subprocess
import threading
from pathlib import Path

from app.config import TARGET_REPO_PATH

_REPO_ROOT = Path(__file__).resolve().parent.parent / TARGET_REPO_PATH

# The Testing and Documentation stages run concurrently (genuine OS-thread
# parallelism via asyncio.to_thread — see graph.py). Both may call
# write_and_commit() at the same moment; git's ref lock only allows one
# commit at a time against a given HEAD, so without this lock the second
# concurrent commit fails with "cannot lock ref 'HEAD'". File writes stay
# concurrent; only the git add/commit sequence is serialized.
_git_lock = threading.Lock()


def write_and_commit(relative_path: str, content: str, commit_message: str) -> str:
    target = (_REPO_ROOT / relative_path).resolve()
    if _REPO_ROOT.resolve() not in target.parents and target != _REPO_ROOT.resolve():
        raise ValueError(f"Refusing to write outside target repo: {relative_path}")

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)

    try:
        with _git_lock:
            subprocess.run(["git", "add", str(target)], cwd=_REPO_ROOT, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", commit_message, "--allow-empty"],
                cwd=_REPO_ROOT, check=True, capture_output=True, text=True,
            )
            commit_hash = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=_REPO_ROOT, check=True, capture_output=True, text=True,
            ).stdout.strip()
        return commit_hash
    except subprocess.CalledProcessError as exc:
        return f"git_commit_failed: {exc.stderr}"
