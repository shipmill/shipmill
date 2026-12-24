"""The branch releases land on: the config's, else the default branch GitHub names"""

from collections.abc import Callable

from shipmill import policy
from shipmill.domain.errors import ShipmillError
from shipmill.forge import gh_call

type Runner = gh_call.Execute


def gh_read(cmd: list[str], run: Runner | None, what: str, pause: Callable[[float], None] | None = None) -> str:
    """A gh read's output through gh_call, which runs it once more when it fails on a transient
    error (S-011-11), a failure named with its stderr; run stands in for the call (a test's)"""
    ran = gh_call.run(cmd, execute=run, pause=pause)
    if ran.returncode != 0:
        raise ShipmillError(f"{what} failed (exit {ran.returncode}): {ran.stderr.strip()[-500:]}")
    return ran.stdout


def read_branch(repo: str, run: Runner | None = None, pause: Callable[[float], None] | None = None) -> str:
    cmd = ["gh", "repo", "view", repo, "--json", "defaultBranchRef", "-q", ".defaultBranchRef.name"]
    branch = gh_read(cmd, run, "gh repo view", pause).strip()
    if not branch:
        raise ShipmillError(f"gh repo view {repo} named no default branch")
    return branch


def landing_branch(repo: str, settings: policy.Settings | None, run: Runner | None = None) -> str:
    """The branch releases land on, which the repo line reads: the config's `branch`, as the
    watch fetches it, else GitHub's default branch, read only then (#694)"""
    branch = None if settings is None else settings.set_branch
    return branch if branch is not None else read_branch(repo, run)
