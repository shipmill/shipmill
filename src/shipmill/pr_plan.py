"""Spec 055: the plan is written when the pull request opens (S-055-17).

`shipmill gh pr create`, and `shipmill gh api`'s POST on `repos/<owner>/<repo>/pulls`, as the
App read the body they would send with `domain.items.pull_plan` and the ids its
`direction_ids` reads from the default branch, so a body the merge gate would refuse for its
plan never opens. The gate reads a plan by the same module: nothing here parses a plan or the
direction itself.
"""

import importlib
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from shipmill.app_gh import PR_CREATE, created_body, created_pull_body, other_body, write_command
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.items.pull_plan import plan_problems
from shipmill.domain.items.pull_text import spec_refs
from shipmill.errors import ReleaseError
from shipmill.gitrepo import Git
from shipmill.store.merge_base import DIRECTION, direction_ids
from shipmill.store.pull_branch import default_ref

_GATE = "shipmill.scripts.pr_gate"  # pr_gate.py's logic (spec 148, S-148-9)


def _gate() -> ModuleType:
    """pr_gate.py's logic, imported on first use, as the file was loaded only then: no load from a
    file (S-148-9)"""
    return importlib.import_module(_GATE)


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
