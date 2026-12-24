"""`shipmill script shipped` (spec 021, D-69, S-169-20): the closed issues a release fixed, for a person or
a layer outside shipmill's core. It writes nothing and reads no settings: shipmill posts no notice on a
fixed issue (#921).

It walks `git log <prev-tag>..<tag>` in the checkout, and for a stable tag its own range too, and takes
each issue a commit message names by a closing keyword at the start of a line (`domain.items.closing`,
S-169-20), or a merged pull request of those commits closes: GitHub's links in the repo, or a keyword in
its title outside code (D-96). With --environment the tag succeeded deploying there and prev-tag is what
the environment ran before, so only that range is read and the stage is the environment's name."""

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.closing import named_issues
from shipmill.domain.release.shipped import STAGES, stage_of
from shipmill.forge import gh_call
from shipmill.forge.shipped_reads import Gh, commits, fetched, issues_of, pulls_of, release_commits
from shipmill.policy.environments import environment_name

NAME = "script shipped"
HELP = "the closed issues a release fixed, each with the commits and pull requests that named it (D-69)"


@dataclass(frozen=True, slots=True)
class NamedIssue:
    """An issue the release's commits close: its tag and stage, and the commits and pull requests that
    named it, as "abc1234" and "PR #12", sorted"""

    number: int
    tag: str
    stage: str
    source: tuple[str, ...]
    title: str


@dataclass(frozen=True, slots=True)
class Shipped(ops.Result):
    """A release's fixed issues, those it names that are still open, and a note per number with no issue
    or pull request behind it (#368)"""

    tag: str
    stage: str
    fixed: tuple[NamedIssue, ...]
    open: tuple[NamedIssue, ...]
    notes: tuple[str, ...]


def read(
    repo: RepoName, prev: str, tag: str, root: Path, environment: str | None = None, gh: Gh = gh_call.run
) -> Shipped:
    """The issues the commits of prev..tag close, in the checkout at root"""
    git = fetched(root)
    found = release_commits(git, prev, tag) if environment is None else commits(git, f"{prev}..{tag}")
    named = named_issues(repo.value, found, pulls_of(repo, [commit.sha for commit in found], gh))
    return report(repo, named, tag, environment or stage_of(tag), gh)


def report(repo: RepoName, named: dict[int, tuple[str, ...]], tag: str, stage: str, gh: Gh = gh_call.run) -> Shipped:
    """The named issues by their state, a pull request's number left out"""
    fixed: list[NamedIssue] = []
    still_open: list[NamedIssue] = []
    notes: list[str] = []
    for number, issue in issues_of(repo, list(named), gh).items():
        source = named[number]
        if issue is None:
            # one bad reference must not stop the report after it (#368)
            notes.append(f"#{number} [{', '.join(source)}] is no issue or pull request of {repo}, skipped")
        elif "/pull/" not in issue["url"]:
            held = fixed if issue["state"] == "CLOSED" else still_open
            held.append(NamedIssue(number, tag, stage, source, issue["title"]))
    return Shipped(NAME, tag, stage, tuple(fixed), tuple(still_open), tuple(notes))


def deployed_to(value: str) -> str:
    """--environment: an environment's name as the config allows it, and not a release stage's, which
    would read as the release's own"""
    if value in STAGES or not environment_name(value):
        raise argparse.ArgumentTypeError(f"not an environment's name: {value!r}")
    return value


def run(argv: Sequence[str], gh: Gh = gh_call.run) -> Shipped:
    parser = arguments(NAME, f"Print {HELP}. It never comments on them.")
    parser.add_argument("released", metavar="owner/name", help="the repo the release is of")
    parser.add_argument("prev_tag", metavar="prev-tag")
    parser.add_argument("tag")
    parser.add_argument("--repo-dir", type=Path, help="the local checkout (default: --repo's)")
    parser.add_argument(
        "--environment",
        metavar="NAME",
        type=deployed_to,
        help="the fixes a successful deployment of the tag brought to this environment, which ran prev-tag before",
    )
    args = parser.parse_args(argv)
    try:
        repo = RepoName(args.released)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    return read(repo, args.prev_tag, args.tag, args.repo_dir or args.repo, args.environment, gh)
