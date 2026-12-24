"""`spec adopt` (#3441): name the feature issue of a spec pull request the App opened before
`spec open` wrote the `item spec_for=` pair (spec 160).

Such a body names its issue by a plain `Spec for #N` line, which pr_gate.py counts for nothing, so
the pull request can't land though the maintainer approved it. This writes the pair into that body
and nothing else: the thread, the branch and the head stay, so an answer, which covers the head
its question names, and a review, made on a commit, stay valid.

It makes `spec open`'s checks before the write, on the spec files at the pull request's head: the
App, `specs.py check`, `status: approved`, and #N an open issue of the repo refuse; what
`specs.py contradictions` finds against the base is said and refuses nothing, since clearing it
edits the spec, which moves the head and voids the answer this keeps. It writes only into
shipmill's own body: the App opened the pull request, the body carries the agent marker (D-62),
and its `Spec for` lines name one issue of the repo, #N, alone. A person's body gets a reading
instead (`readings record`).
"""

import re
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill import item_marks
from shipmill.errors import ReleaseError
from shipmill.gitrepo import REMOTE, Git
from shipmill.spec_open import (
    GitCheckout,
    Record,
    SpecPath,
    approved_spec,
    check_issue,
    check_specs,
    plain_file,
)

SPECS = "docs/specs/"
# the line `spec open` writes for people, after an optional list bullet, as pr_gate.py read it before spec 160
_LINE = re.compile(r"^\s*(?:[-*]\s+)?Spec for\s+([\w.-]+/[\w.-]+)?#([0-9]+)\b")


@dataclass(frozen=True, slots=True)
class Pull:
    """What GitHub holds of the pull request to adopt: its author's login, its body, whether it
    is open, its head commit, and the branch it merges into"""

    author: str
    body: str
    open: bool
    head: str
    base: str


@dataclass(frozen=True, slots=True)
class Request:
    """`spec adopt`'s arguments: the pull request and --dry-run"""

    pull: int
    dry_run: bool = False

    def __post_init__(self) -> None:
        if self.pull < 1:
            raise ReleaseError(f"the pull request is a number, 1 or more; got {self.pull}")


class Hub(Protocol):
    """The GitHub side of spec adopt; its write goes as `shipmill gh` writes"""

    def record(self, number: int) -> Record | None:
        """The issue or pull request at number; None when the repo has neither"""
        ...

    def pull(self, number: int) -> Pull | None:
        """The pull request at number; None when the repo has none there"""
        ...

    def edit_body(self, number: int, body: str) -> None:
        """Replace the pull request's body"""
        ...


def adopt(
    top: Path,
    repo: str,
    request: Request,
    hub: Hub,
    app: Callable[[], None],
    bot_login: Callable[[], str | None],
    warn: Callable[[str], None],
) -> str:
    """Every check, then the one write; the line saying what it did. app raises, as `shipmill gh`
    would before a write, when the App isn't available, bot_login is the App's login, and warn
    takes what `specs.py contradictions` finds. Any failure before the write raises with nothing written"""
    app()
    number = request.pull
    found = hub.pull(number)
    if found is None:
        raise ReleaseError(f"#{number} is no pull request of {repo}")
    if not found.open:
        raise ReleaseError(f"#{number} in {repo} is not open, so it needs no feature issue to land")
    named = _own(repo, number, found, bot_login())
    if named is not None:
        return f"{repo}#{number} names #{named} by its `item spec_for=` pair already; nothing was written"
    issue = _named_by_line(repo, number, found.body)
    check_issue(repo, issue, hub.record(issue))
    _check_head(top, number, found, warn)
    body = item_marks.with_spec_for(found.body, repo, issue)
    if body is None:
        raise ReleaseError(
            f"#{number}'s body opens with a marker pair that is malformed or no `item` pair, and spec_for counts only "
            "in the first pair; nothing was written"
        )
    if request.dry_run:
        return f"would write into {repo}#{number}'s body:\n{body}"
    if hub.pull(number) != found:  # the checks take a while, and the write replaces the whole body
        raise ReleaseError(f"#{number} changed while it was checked, so nothing was written: run it again")
    hub.edit_body(number, body)
    return f"{repo}#{number} names #{issue} as its feature issue"


def _own(repo: str, number: int, found: Pull, bot: str | None) -> int | None:
    """The issue the pull request's body names by its pair, None for none; exits 2 unless the App
    opened the pull request and its body is shipmill's own (D-62)"""
    if not item_marks.signed(found.body):
        raise ReleaseError(
            f"#{number}'s body carries no agent marker, so it is a person's prose (D-62): read it with "
            f"`readings record {number} --of body --edited <time> spec_for=#<issue>`"
        )
    if bot is None or found.author.lower() != bot.lower():
        raise ReleaseError(
            f"#{number} was opened by {found.author}, not by shipmill's App, and spec adopt writes into the App's own "
            "pull request alone; open the spec's pull request with `spec open`"
        )
    pair = item_marks.spec_for(found.body)
    if pair is None:
        return None
    if pair[0] is not None and pair[0].lower() != repo.lower():
        raise ReleaseError(f"#{number}'s body names {pair[0]}#{pair[1]} by its `item spec_for=` pair already")
    return pair[1]


def _named_by_line(repo: str, number: int, body: str) -> int:
    """The issue of repo the body's `Spec for` lines, none quoted in a fence, name; exits 2 unless
    they name one alone, so the pair says what the maintainer read there"""
    from shipmill.pr_plan import _gate  # pr_gate.py, imported only when a command needs it

    lines = (_LINE.match(line) for line in _gate().unfenced(body))
    names = {(m.group(1) or repo, int(m.group(2))) for m in lines if m is not None}
    if not names:
        raise ReleaseError(
            f"#{number}'s body has no `Spec for #N` line, so nothing says which issue it is for: add the line for its "
            f"open feature issue with `gh pr edit {number} --body-file <file>` through shipmill, then run it again"
        )
    if len(names) > 1 or next(iter(names))[0].lower() != repo.lower():
        listed = ", ".join(sorted(f"{where}#{n}" for where, n in names))
        raise ReleaseError(f"#{number}'s `Spec for` lines name {listed}, not one issue of {repo} alone")
    return next(iter(names))[1]


def _check_head(top: Path, number: int, found: Pull, warn: Callable[[str], None]) -> None:
    """spec open's checks of a spec (S-053-5, and S-099-9 as a warning), on each spec file the pull request adds, in
    a worktree of its head that is removed after"""
    git = Git(top)
    base = f"refs/remotes/{REMOTE}/{found.base}"
    git.run("fetch", "-q", REMOTE, f"+refs/heads/{found.base}:{base}")
    git.run("fetch", "-q", REMOTE, f"refs/pull/{number}/head")
    if not git.ok("cat-file", "-e", f"{found.head}^{{commit}}"):
        raise ReleaseError(f"#{number}'s head {found.head[:7]} isn't what {REMOTE} serves for it; run it again")
    if not git.ok("merge-base", base, found.head):
        raise ReleaseError(
            f"git finds no common commit of #{number}'s head and {REMOTE}/{found.base}; in a shallow clone, run "
            "`git fetch --unshallow` first"
        )
    since = git.run("merge-base", base, found.head).strip()
    added = git.run("diff", "--name-only", "--diff-filter=A", "-M", since, found.head, "--", SPECS).splitlines()
    specs = [SpecPath.parse(path) for path in added if _is_spec(path)]
    if not specs:
        raise ReleaseError(f"#{number} adds no {SPECS}NNN-<slug>.md, so it is no spec pull request")
    with _worktree(git, found.head) as tree:
        check_specs(tree)
        for spec in specs:
            if not plain_file(tree, spec.path):
                raise ReleaseError(f"#{number}'s {spec.path} is no regular file (a symlink doesn't count)")
            approved_spec(tree, spec)
            findings = GitCheckout(tree).contradictions(found.base, spec.path)
            if findings:
                listed = "\n".join(findings)
                warn(
                    f"warning: {spec.path} names what {REMOTE}/{found.base} or the decisions log lacks; it stops "
                    f"nothing here, since a change to the spec needs a new answer:\n{listed}"
                )


def _is_spec(path: str) -> bool:
    """Whether pr_gate.py reads an added file as a spec's (SPEC_PATH)"""
    from shipmill.pr_plan import _gate

    return _gate().SPEC_PATH.fullmatch(path) is not None


@contextmanager
def _worktree(git: Git, commit: str) -> Iterator[Path]:
    """A detached worktree of commit in a temporary folder, no hook run for it"""
    with tempfile.TemporaryDirectory() as folder:
        tree = Path(folder).resolve() / "head"
        git.run("-c", "core.hooksPath=/dev/null", "worktree", "add", "-q", "--detach", str(tree), commit)
        try:
            yield tree
        finally:
            git.run("worktree", "remove", "--force", str(tree))
