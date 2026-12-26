"""The log of an Actions run's failed steps, as `gh run view --log-failed` prints it"""

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.forge import gh_call
from shipmill.forge.shipped_reads import Gh

RUNNING = "still in progress"
"""What gh says of a run whose logs don't exist yet"""


def failed_log(run_id: int, repo: RepoName | None, gh: Gh = gh_call.run) -> tuple[str, ...] | None:
    """The log's lines; None while the run is still in progress. repo is the checkout's own when None"""
    ran = gh(["gh", "run", "view", str(run_id), "--log-failed", *(["-R", repo.value] if repo else [])])
    if ran.returncode == 0:
        return tuple(ran.stdout.splitlines())
    said = ran.stderr.strip() or ran.stdout.strip()
    if RUNNING in said:
        return None
    raise ShipmillError(f"gh failed to read run {run_id}: {said}")
