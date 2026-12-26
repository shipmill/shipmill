"""What GitHub says of a release commit and of the pull requests still open (`script release-ready`)"""

from shipmill.domain.release.ready import OpenPull, WorkflowRun
from shipmill.forge.branch_gh import BranchReads, int_of, str_of


def default_branch(gh: BranchReads) -> str:
    return str_of(gh.json(["repos/{owner}/{repo}"]), "default_branch", "the repo")


def runs_on(gh: BranchReads, sha: str) -> list[WorkflowRun]:
    """Every workflow run on the commit"""
    found = gh.lines(f"repos/{{owner}}/{{repo}}/actions/runs?head_sha={sha}&per_page=100", ".workflow_runs[]")
    what = "a workflow run"
    return [
        WorkflowRun(
            str_of(run, "name", what),
            str_of(run, "status", what),
            str_of(run, "conclusion", what) if run.get("conclusion") is not None else None,
        )
        for run in found
    ]


def open_pulls(gh: BranchReads) -> list[OpenPull]:
    found = gh.lines("repos/{owner}/{repo}/pulls?state=open&per_page=100", ".[]")
    what = "a pull request"
    return [OpenPull(int_of(p, "number", what), str_of(p, "title", what), str_of(p, "updated_at", what)) for p in found]
