"""Spec 055: the plan is written when the pull request opens (S-055-17).

`shipmill gh pr create`, and `shipmill gh api`'s POST on `repos/<owner>/<repo>/pulls`, as the
App read the body they would send with `domain.items.pull_plan` and the ids its
`direction_ids` reads from the default branch, so a body the merge gate would refuse for its
plan never opens. The gate reads a plan by the same module: nothing here parses a plan or the
direction itself.
"""

import importlib
import re
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from shipmill.app_gh import PR_CREATE, created_body, created_pull_body, other_body, write_command
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.items.pull_plan import plan_problems
from shipmill.domain.items.pull_text import spec_refs
from shipmill.errors import ReleaseError
from shipmill.gitrepo import REMOTE, Git
from shipmill.store.merge_base import DIRECTION, direction_ids

DEFAULT_REF = "origin/HEAD"
_GATE = "shipmill.scripts.pr_gate"  # pr_gate.py's logic (spec 148, S-148-9)
_SYMREF = re.compile(r"^ref: refs/heads/(\S+)\tHEAD$", re.MULTILINE)  # `git ls-remote --symref origin HEAD`


def _gate() -> ModuleType:
    """pr_gate.py's logic, imported on first use, as the file was loaded only then: no load from a
    file (S-148-9)"""
    return importlib.import_module(_GATE)


def _commit(git: Git, ref: str) -> bool:
    return git.ok("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")


def default_ref(top: Path, direction: str, what: str) -> str:
    """The ref the default branch is read at: origin/HEAD when set; else origin/<branch>, the
    branch `git ls-remote --symref origin HEAD` names, fetched when the checkout lacks it (a
    checkout made by `git fetch` or actions/checkout sets no origin/HEAD). No gh call, no token;
    git never prompts for credentials. Raises naming what failed, and what, the command it
    refuses, when the branch can't be had"""
    git = Git(top)
    git.env = {"GIT_TERMINAL_PROMPT": "0"}
    if _commit(git, DEFAULT_REF):
        return DEFAULT_REF
    why = f"so whether the default branch holds {direction}, which the body's plan is checked by (spec 055), is unknown"
    try:
        listed = git.run("ls-remote", "--symref", REMOTE, "HEAD")
    except ReleaseError as exc:
        raise ReleaseError(
            f"{what} is refused: {DEFAULT_REF} is not set in {top}, and origin's default branch can't be read: "
            f"{exc}; {why}"
        ) from None
    named = _SYMREF.search(listed)
    if named is None:
        raise ReleaseError(
            f"{what} is refused: {DEFAULT_REF} is not set in {top}, and `git ls-remote --symref origin HEAD` "
            f"names no default branch; {why}"
        )
    branch = named.group(1)
    ref = f"{REMOTE}/{branch}"
    if not _commit(git, ref):
        try:
            git.run("fetch", "--quiet", REMOTE, f"+refs/heads/{branch}:refs/remotes/{ref}")
        except ReleaseError as exc:
            raise ReleaseError(f"{what} is refused: {ref} can't be fetched: {exc}; {why}") from None
    return ref


def hold_plan(top: Path, gh_args: Sequence[str], repo: str) -> None:
    """S-055-17: exit 2, before gh runs, when gh's args (once `marked_args` made them, so the
    body is the one gh gets) open a pull request, by `gh pr create` or by `gh api`'s POST on
    `repos/<owner>/<repo>/pulls` (`created_pull_body`), whose body's plan `plan_problems`
    doesn't accept, by the ids of docs/product.md on the default branch (`default_ref`),
    printing each problem; every other call passes. Not checked: a body with a `Spec for #N`
    line of repo, which needs no plan (spec 053), and a repo whose default branch has no
    docs/product.md, as pr_gate.py doesn't check it. Refused besides: a default branch that
    can't be resolved or fetched, whose direction can't be read, and a flag of `gh pr create`
    by which gh may send another body than the one checked"""
    api = created_pull_body(gh_args)
    if api is not None:
        what, body = api
        flag = None
    elif write_command(gh_args) == PR_CREATE:
        what, body = "gh pr create", created_body(gh_args)
        flag = other_body(gh_args)
    else:
        return
    direction = DIRECTION
    if any(owner is None or owner.lower() == repo.lower() for owner, _ in spec_refs(body)):
        return
    ref = default_ref(top, direction, what)
    git = Git(top)
    if git.show(ref, direction) is None:
        return
    if flag is not None:
        raise ReleaseError(
            f"gh pr create {flag} is refused: gh may send a body from it rather than the one whose plan shipmill gh "
            "checks (spec 055); write the body, with its `## Plan`, to a file and pass --body-file"
        )
    try:
        ids = direction_ids(lambda path: git.show(ref, path))
    except GateError as exc:
        raise ReleaseError(f"{what} is refused: the plan can't be checked: {exc}") from None
    problems = plan_problems(body, ids)
    if problems:
        listed = "\n".join(f"  {problem}" for problem in problems)
        raise ReleaseError(
            f"{what} is refused: the body's plan doesn't hold, and the merge gate would refuse it (spec 055); "
            f"fix the body's `## Plan` and open it again:\n{listed}"
        )
