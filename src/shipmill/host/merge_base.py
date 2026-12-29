"""What the merge gate judges a pull request against, read from its checkout at the default branch and
never from the working tree or the pull request: the direction's ids, every REVIEW.md, and the config's
settings (`policy.merge_base`), each read once per ref. It runs git and never GitHub"""

import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TextIO

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.protected import REVIEW, Protected, areas_over
from shipmill.host.git import is_network, run_git_text
from shipmill.policy import direction, merge_base, table
from shipmill.policy.merge_base import BaseSettings

DIRECTION = direction.DIRECTION.as_posix()
CONFIG = table.CONFIG_PATH.as_posix()
MEND = (
    "`{cli} product check` lists each; the maintainer merges the fix by hand, since the gate passes no pull "
    "request until the default branch holds it"
)


def git(checkout: str, *args: str) -> str:
    """git's output; a failure stops the gate"""
    proc = _git(checkout, args)
    if proc.returncode != 0:
        raise GateError(f"git {args[0]} in {checkout} failed: {proc.stderr.strip()}")
    return proc.stdout


def quiet(checkout: str, *args: str) -> str | None:
    """A git call whose failure is an answer (no such ref, not a checkout): its output or None"""
    proc = _git(checkout, args)
    return proc.stdout.strip() if proc.returncode == 0 else None


def _git(checkout: str, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    if is_network(args):
        return run_git_text(("-C", checkout), args)
    return subprocess.run(["git", "-C", checkout, *args], capture_output=True, text=True, encoding="utf-8", check=False)


@dataclass(frozen=True)
class Base:
    """What the default branch holds. ids is None without docs/product.md, ref None where there is
    nothing to read: the gate then judges CI alone, as before spec 024"""

    ids: frozenset[str] | None = None
    reviews: Mapping[str, str] = field(default_factory=dict)
    """Each REVIEW.md's path with its text"""
    ref: str | None = None
    settings: BaseSettings = BaseSettings()

    def protected(self, files: Iterable[str]) -> list[Protected]:
        return areas_over(self.reviews, files)

    def release_workflows(self) -> frozenset[str]:
        try:
            return self.settings.release_workflows()
        except ShipmillError as exc:
            raise GateError(str(exc)) from None


NO_BASE = Base()


class Bases:
    """The bases of one run. Outside a git checkout, or in a checkout of another repo than -R names, there
    is nothing to read"""

    def __init__(self, checkout: str | None, repo: str | None, cwd: str = ".", err: TextIO | None = None) -> None:
        """Without --checkout, cwd: the gate's own by default; err, where its note goes"""
        self.checkout = checkout or cwd
        self.read: dict[str, Base] = {}
        self.inside = quiet(self.checkout, "rev-parse", "--is-inside-work-tree") == "true"
        if not self.inside and checkout is not None:
            raise GateError(f"--checkout {checkout} is not a git checkout")
        if self.inside and repo and not same_repo(quiet(self.checkout, "remote", "get-url", "origin") or "", repo):
            print(
                f"note: {self.checkout} is not a checkout of {repo}; REVIEW.md and the direction unread",
                file=err or sys.stderr,
            )
            self.inside = False
        self.default = (
            quiet(self.checkout, "symbolic-ref", "--short", "refs/remotes/origin/HEAD") if self.inside else None
        )

    def base(self, base_branch: str) -> Base:
        """origin/HEAD, or the PR's own base branch at origin when origin/HEAD isn't set"""
        if not self.inside:
            return NO_BASE
        ref = self.default or f"origin/{base_branch}"
        if ref not in self.read:
            if quiet(self.checkout, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") is None:
                raise GateError(
                    f"neither origin/HEAD nor {ref} is in {self.checkout}: run `git -C {self.checkout} fetch origin`"
                )
            self.read[ref] = read_base(self.checkout, ref)
        return self.read[ref]


def same_repo(url: str, repo: str) -> bool:
    """Whether origin's URL names -R's [HOST/]OWNER/NAME; GitHub's names ignore case"""
    named = url.lower().rstrip("/").removesuffix(".git").replace(":", "/").split("/")[-2:]
    return named == repo.lower().strip("/").split("/")[-2:]


def read_base(checkout: str, ref: str) -> Base:
    names = {name for name in git(checkout, "ls-tree", "-r", "-z", "--name-only", ref).split("\0") if name}

    def text(path: str) -> str | None:
        return git(checkout, "show", f"{ref}:{path}") if path in names else None

    reviews = {name: text(name) or "" for name in sorted(names) if name.rsplit("/", 1)[-1] == REVIEW}
    ids = direction_ids(text) if DIRECTION in names else None
    config = text(CONFIG)
    try:
        settings = BaseSettings() if config is None else merge_base.read(config, f"{CONFIG} at {ref}")
    except ShipmillError as exc:
        raise GateError(str(exc)) from None
    return Base(ids, reviews, ref, settings)


def direction_ids(text: Callable[[str], str | None]) -> frozenset[str]:
    """Every item id docs/product.md lists, moved sections followed; a direction that breaks a rule of
    `shipmill product check` stops the gate, each break named by its file and line with what to write.
    No pull request passes the gate meanwhile, the one that mends the direction included"""
    reading = direction.read(text)
    if reading.direction is None:
        breaks = "; ".join(str(problem) for problem in reading.problems)
        raise GateError(f"{breaks}; {MEND.format(cli=cli_command())}")
    return frozenset(str(item.id) for item in reading.direction.all_items())


def release_workflows(text: str, where: str) -> frozenset[str]:
    """The workflows a config's text names for a tag (`BaseSettings.release_workflows`), for `script
    base-red`, which reads the config at a commit from GitHub"""
    try:
        return merge_base.release_workflows(table.raw(text, where), where)
    except ShipmillError as exc:
        raise GateError(str(exc)) from None
