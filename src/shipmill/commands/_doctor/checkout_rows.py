"""The rows of the checkout itself: how current it is, its branches and where its item cache sits"""

from collections.abc import Callable

from shipmill.commands._doctor.reads import Git
from shipmill.commands._doctor.row import Row, Status
from shipmill.domain.errors import ShipmillError
from shipmill.policy.requires import FILE as CONFIG_FILE

REMOTE = "origin"

ITEM_CACHE = "item cache"


def cache_row(why: str | None) -> Row | None:
    """S-158-13: a warning when the clone's git common dir, where the item cache sits, is on a
    network or synced file system, whose locks WAL can't trust, as why says; None on a local disk"""
    if why is None:
        return None
    return Row(
        Status.WARN,
        ITEM_CACHE,
        f"{why}: SQLite's WAL locks don't hold there, so the item cache opens with journal_mode=DELETE;"
        " move the clone to a local disk",
    )


def checkout_row(git: Git) -> Row | None:
    """#1632: whether HEAD contains the tip of origin's default branch, as the local origin/HEAD
    names it, since the workflows, the config, and pyproject.toml are read from the working
    tree; git alone, no fetch and no GitHub read. None without an origin remote, which
    work_branch_row reports; an unset origin/HEAD or a count git can't make is a WARN"""
    if not git.ok("remote", "get-url", REMOTE):
        return None
    try:
        tip = git.run("symbolic-ref", "-q", "--short", f"refs/remotes/{REMOTE}/HEAD").strip()
    except ShipmillError:
        detail = (
            f"{REMOTE}/HEAD is unset, so doctor can't tell whether this checkout is behind {REMOTE}'s"
            f" default branch: git remote set-head {REMOTE} --auto"
        )
        return Row(Status.WARN, "checkout", detail)
    try:
        behind = int(git.run("rev-list", "--count", f"HEAD..{tip}").strip())
    except ShipmillError as exc:
        return Row(Status.WARN, "checkout", f"can't count the commits HEAD is behind {tip}: {exc}")
    if behind == 0:
        return Row(Status.PASS, "checkout", f"HEAD contains {tip}, the default branch as last fetched")
    default = tip.removeprefix(f"{REMOTE}/")
    branch = git.run("branch", "--show-current").strip()
    where = f"branch {branch}" if branch else "a detached HEAD"
    detail = (
        f"{where} is {behind} commit{'' if behind == 1 else 's'} behind {tip}, so the rows read from the"
        f" working tree (workflows, {CONFIG_FILE}, pyproject.toml) describe {git.sha()[:7]}, not {tip}:"
        f" git switch {default} && git pull, or run doctor from a worktree of {tip}"
    )
    return Row(Status.WARN, "checkout", detail)


def work_branch_row(git: Git, prefix: str, blocked: Callable[[str], str]) -> Row:
    """Asks origin itself, as prepare does: a shallow, single-branch, or stale clone's
    refs/remotes don't show every branch on origin. prefix starts a work branch's name, and blocked
    says what a branch named as the prefix itself blocks, since git can't hold both"""
    work, blocking = f"{prefix}<tag>", prefix.rstrip("/")
    if not git.ok("remote", "get-url", REMOTE):
        return Row(Status.WARN, "work branch", f"no '{REMOTE}' remote to ask for a branch '{blocking}'")
    try:
        on_origin = git.remote_branch(blocking) is not None
    except ShipmillError as exc:
        return Row(Status.WARN, "work branch", f"can't ask {REMOTE} for a branch '{blocking}': {exc}")
    if on_origin:
        return Row(Status.FAIL, "work branch", blocked(work))
    if git.ok("show-ref", "--verify", "-q", f"refs/heads/{blocking}"):
        detail = f"a local branch '{blocking}' would block the work branch {work} once pushed to {REMOTE}"
        return Row(Status.WARN, "work branch", detail)
    return Row(Status.PASS, "work branch", f"no branch '{blocking}' on {REMOTE} to block {work}")


def default_branch_row(git: Git, branch: str | None, repo: str | None) -> Row | None:
    """#694: GitHub's default branch against the config's branch, asked of origin itself as
    work_branch_row asks, so it adds no gh read; None without a config's branch or an origin
    remote, which work_branch_row reports. A differing default is a WARN, since the landing checks
    follow the config's branch: GitHub's pull requests and links still default to its own"""
    if branch is None or not git.ok("remote", "get-url", REMOTE):
        return None
    try:
        default = git.default_branch()
    except ShipmillError as exc:
        return Row(Status.WARN, "default branch", f"can't ask {REMOTE} for its default branch: {exc}")
    if default == branch:
        return Row(Status.PASS, "default branch", f"GitHub's default branch is the policy's branch {branch}")
    fix = f"gh api -X PATCH repos/{repo or '<owner>/<repo>'} -f default_branch={branch}"
    detail = (
        f"GitHub's default branch {default} is not the policy's branch {branch}, so pull requests open"
        f" against {default} by default; make {branch} the default: {fix}"
    )
    return Row(Status.WARN, "default branch", detail)
