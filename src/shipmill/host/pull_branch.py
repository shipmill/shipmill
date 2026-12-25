"""What a pull request is opened from: the checkout's branch, and its default branch with the direction
on it. It runs git and never GitHub"""

import functools
import re
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SPEC_FILE
from shipmill.host.git import REMOTE, Git
from shipmill.host.merge_base import DIRECTION, direction_ids

DEFAULT_REF = "origin/HEAD"
_SYMREF = re.compile(r"^ref: refs/heads/(\S+)\tHEAD$", re.MULTILINE)  # `git ls-remote --symref origin HEAD`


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
    except ShipmillError as exc:
        raise ShipmillError(
            f"{what} is refused: {DEFAULT_REF} is not set in {top}, and origin's default branch can't be read: "
            f"{exc}; {why}"
        ) from None
    named = _SYMREF.search(listed)
    if named is None:
        raise ShipmillError(
            f"{what} is refused: {DEFAULT_REF} is not set in {top}, and `git ls-remote --symref origin HEAD` "
            f"names no default branch; {why}"
        )
    branch = named.group(1)
    ref = f"{REMOTE}/{branch}"
    if not _commit(git, ref):
        try:
            git.run("fetch", "--quiet", REMOTE, f"+refs/heads/{branch}:refs/remotes/{ref}")
        except ShipmillError as exc:
            raise ShipmillError(f"{what} is refused: {ref} can't be fetched: {exc}; {why}") from None
    return ref


class PullBranch:
    """The branches of the checkout at top, read for the command named what"""

    def __init__(self, top: Path, what: str) -> None:
        self._top = top
        self._what = what
        self._git = Git(top)
        self._ref = functools.cache(lambda: default_ref(top, DIRECTION, what))

    def default_branch(self) -> str:
        """The default branch's name; refused when it can't be resolved or fetched"""
        ref = self._ref()
        named = self._git.run("rev-parse", "--abbrev-ref", ref).strip() if ref == DEFAULT_REF else ref
        branch = named.removeprefix(f"{REMOTE}/")
        if not branch or branch == named:
            raise ShipmillError(f"{self._what} is refused: {ref} names no branch of {REMOTE} ({named!r})")
        return branch

    def current_branch(self) -> str:
        """The checkout's branch; refused on a detached head"""
        branch = self._git.run("branch", "--show-current").strip()
        if not branch:
            raise ShipmillError(
                f"{self._what} is refused: the checkout at {self._top} is on no branch (a detached head); "
                "switch to the pull request's branch, or pass --head"
            )
        return branch

    def direction_ids(self) -> frozenset[str] | None:
        """The ids the default branch's direction lists, None where it has none; a direction that breaks
        a rule raises `GateError`"""
        ref = self._ref()
        if self._git.show(ref, DIRECTION) is None:
            return None
        return direction_ids(lambda path: self._git.show(ref, path))

    def specs_added(self, head: str, base: str | None) -> tuple[str, ...]:
        """The spec files head adds over base, the default branch when None. None are named for a branch
        this checkout has neither here nor from its origin, such as a fork's: the merge gate reads those"""
        onto = self._ref() if base is None else f"{REMOTE}/{base}"
        tip = next((ref for ref in (f"refs/heads/{head}", f"{REMOTE}/{head}") if _commit(self._git, ref)), None)
        if tip is None or not _commit(self._git, onto) or not self._git.ok("merge-base", onto, tip):
            return ()
        asked = ("--no-renames", "--diff-filter=A", "--name-only", "-z", f"{onto}...{tip}", "--", "docs/specs")
        names = self._git.run("diff", *asked).split("\0")
        return tuple(name for name in names if SPEC_FILE.fullmatch(name))
