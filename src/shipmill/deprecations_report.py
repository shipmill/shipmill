"""Spec 047: `shipmill deprecations`, D-63's question for the maintainer's connected repos: does
any of them still rely on a deprecated key or reading? Read-only (D-54).

The repos are this host's gate jobs' (the launchd jobs `shipmill factory` reads), or those
`--repo` and `--fleet` name, with the host's too under `--host`. For each repo it reads
`.github/shipmill.toml` on the default branch through the contents API, with no clone, parses it
as every command does, and runs the deprecations catalogue over it; for each repo relying on an
entry with a migrating upgrade it reads that upgrade's state from the repo's shipmill-upgrade
issues and open pull requests.

Exit 0 when no repo relies on the deprecations asked about, 1 when one does, and 2 when a repo
can't be read (no access, no config on the default branch, a config that fails to parse), naming
each such repo and printing no report: an unread repo is never counted as relying on nothing.
No repos to read exits 2 too."""

import datetime as dt
import json
import time
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from shipmill.deprecations import CATALOGUE, Deprecation
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.worktrees import BranchPull as PullRequest
from shipmill.domain.grammar import OWNER_NAME
from shipmill.domain.grammar import RepoName as RepoName  # R-7: moved into domain.grammar
from shipmill.domain.items.label import NEEDS_DECISION as DECISION_LABEL
from shipmill.domain.items.label_registry import UPGRADE, UPGRADE_LATER
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.forge.gh_call import Execute
from shipmill.forge.labelled_issues import labelled_command, parse_labelled
from shipmill.forge.landing_branch import gh_read
from shipmill.forge.worktree_pulls import open_pulls_command, parse_open_pulls
from shipmill.policy import Policy
from shipmill.policy.table import CONFIG_PATH, loads
from shipmill.policy.upgrade import Upgrade, UpgradeId
from shipmill.policy.upgrade_catalogue import find as find_upgrade
from shipmill.policy.upgrade_issue import held_back, marked, unread

FLEET_KEYS = ("repo", "incident_label")  # the keys of a fleet file's [[repos]] entry, as fleet.py reads it
UPGRADE_BRANCH = "shipmill/upgrade-"  # the branch github-ship-watch opens an upgrade's pull request from, then its id


def unique(repos: Sequence[RepoName]) -> tuple[RepoName, ...]:
    """The repos in order, each once, whatever its case"""
    seen: dict[str, RepoName] = {}
    for repo in repos:
        seen.setdefault(repo.key, repo)
    return tuple(seen.values())


def fleet_repos(path: Path) -> tuple[RepoName, ...]:
    """The repos of github-ship-watch's fleet file, in order, read as fleet.py reads it:
    [[repos]] tables of repo and an optional incident_label, nothing else, no repo twice"""
    if not path.is_file():
        raise ShipmillError(f"{path}: no such fleet file")
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ShipmillError(f"{path}: not TOML: {exc}") from None
    unknown = sorted(set(raw) - {"repos"})
    if unknown:
        raise ShipmillError(f"{path}: unknown key {unknown[0]!r}: a fleet file holds only [[repos]] tables")
    tables = raw.get("repos")
    if not isinstance(tables, list) or not tables:
        raise ShipmillError(f"{path}: no [[repos]]")
    repos = []
    for index, table in enumerate(tables):
        where = f"{path}: repos[{index}]"
        if not isinstance(table, dict):
            raise ShipmillError(f"{where} is not a table")
        extra = sorted(set(table) - set(FLEET_KEYS))
        if extra:
            raise ShipmillError(f"{where} has an unknown key {extra[0]!r}: only repo and incident_label")
        if "repo" not in table:
            raise ShipmillError(f"{where} has no repo")
        repo = table["repo"]
        if not isinstance(repo, str) or not OWNER_NAME.fullmatch(repo):
            raise ShipmillError(f"{where}: repo {repo!r} is not in owner/name form")
        label = table.get("incident_label")
        if label is not None and (not isinstance(label, str) or not label.strip()):
            raise ShipmillError(f"{where}: incident_label must be a non-empty string")
        repos.append(RepoName(repo))
    if len(unique(repos)) != len(repos):
        twice = next(r for i, r in enumerate(repos) if r.key in {s.key for s in repos[:i]})
        raise ShipmillError(f"{path}: lists {twice} twice")
    return tuple(repos)


class StateKind(StrEnum):
    PULL_OPEN = "pull request open"
    LATER = "not now"
    ASKED = "asked, waiting"
    ISSUE_OPEN = "issue open"
    DECLINED = "declined"
    UNREAD = "unread issue"  # spec 160 D3: an unread shipmill-upgrade issue may propose or have declined it
    NOT_PROPOSED = "not proposed"


@dataclass(frozen=True, slots=True)
class UpgradeState:
    """Where a relying repo stands with the deprecation's migrating upgrade: its kind, the
    upgrade's issue it was read from (None: none), and its open pull request's number"""

    kind: StateKind
    issue: int | None = None
    pull: int | None = None

    def text(self) -> str:
        if self.kind is StateKind.PULL_OPEN:
            return f"pull request #{self.pull} open"
        if self.kind is StateKind.ISSUE_OPEN:
            return f"issue #{self.issue} open"
        if self.kind is StateKind.UNREAD:
            return f"unread issue #{self.issue}"
        return str(self.kind)


NOT_PROPOSED = UpgradeState(StateKind.NOT_PROPOSED)


def upgrade_state(
    upgrade: Upgrade, raw: Mapping[str, Any], issues: Sequence[LabelledIssue], pulls: Sequence[PullRequest]
) -> UpgradeState:
    """The upgrade's state in a repo, from its config (raw), its shipmill-upgrade issues, open and
    closed, and its open pull requests: a pull request open from the upgrade's branch; else the
    first open issue the upgrade's pair opens, labelled shipmill-upgrade-later (not now) or
    needs-decision (asked, waiting), or neither (open); else a closed one while the config hasn't
    decided the upgrade, which is a decline; else, while an unread issue holds the upgrade back
    (spec 160 D3, `upgrades.held_back`), that issue, the newest; else not proposed"""
    mine = sorted((i for i in issues if marked(i) == upgrade.id), key=lambda i: i.number)
    opened = [i for i in mine if not i.closed]
    first = opened[0].number if opened else None
    branch = f"{UPGRADE_BRANCH}{upgrade.id}"
    pull = min((p.number for p in pulls if p.head == branch), default=None)
    if pull is not None:
        return UpgradeState(StateKind.PULL_OPEN, first, pull)
    if opened:
        labels = opened[0].labels
        if UPGRADE_LATER in labels:
            return UpgradeState(StateKind.LATER, first)
        if DECISION_LABEL in labels:
            return UpgradeState(StateKind.ASKED, first)
        return UpgradeState(StateKind.ISSUE_OPEN, first)
    closed = [i for i in mine if i.closed]
    if closed and not upgrade.decided(raw):
        return UpgradeState(StateKind.DECLINED, closed[-1].number)
    if not mine and held_back(upgrade, issues):
        return UpgradeState(StateKind.UNREAD, max(i.number for i in issues if unread(i)))
    return NOT_PROPOSED


class Reads(Protocol):
    """What the report reads of each repo on GitHub, as tests pass fakes; each read that fails
    raises ReleaseError"""

    def config(self, repo: RepoName) -> str:
        """.github/shipmill.toml's text on the default branch"""
        ...

    def upgrade_issues(self, repo: RepoName) -> Sequence[LabelledIssue]:
        """The shipmill-upgrade issues, open and closed"""
        ...

    def open_pulls(self, repo: RepoName) -> Sequence[PullRequest]: ...


class GhReads:
    """Reads through gh, each naming the repo with -R or its path; a transient failure is run once more"""

    def __init__(self, run: Execute, pause: Callable[[float], None] = time.sleep) -> None:
        self._run, self._pause = run, pause

    def config(self, repo: RepoName) -> str:
        path = f"repos/{repo}/contents/{CONFIG_PATH.as_posix()}"  # no ref: the default branch's
        cmd = ["gh", "api", "-H", "Accept: application/vnd.github.raw+json", path]
        return gh_read(cmd, self._run, f"gh api {path}", self._pause)

    def upgrade_issues(self, repo: RepoName) -> Sequence[LabelledIssue]:
        cmd = ["gh", *labelled_command(UPGRADE), "-R", str(repo)]
        return parse_labelled(gh_read(cmd, self._run, "gh issue list", self._pause))

    def open_pulls(self, repo: RepoName) -> Sequence[PullRequest]:
        cmd = ["gh", *open_pulls_command(), "-R", str(repo)]
        return parse_open_pulls(gh_read(cmd, self._run, "gh pr list", self._pause))


@dataclass(frozen=True, slots=True)
class Relying:
    repo: RepoName
    state: UpgradeState

    def record(self) -> dict[str, object]:
        return {"repo": str(self.repo), "upgrade_state": self.state.text(), "issue": self.state.issue}


@dataclass(frozen=True, slots=True)
class Block:
    """A deprecation and the repos relying on it, in the order they were read"""

    deprecation: Deprecation
    relying: tuple[Relying, ...]

    def record(self) -> dict[str, object]:
        d = self.deprecation
        return {
            "id": str(d.id),
            "replacement": d.replacement,
            "upgrade": None if d.upgrade is None else str(d.upgrade),
            "relied_on_by": [r.record() for r in self.relying],
        }


@dataclass(frozen=True, slots=True)
class Report:
    repos: tuple[RepoName, ...]
    blocks: tuple[Block, ...]

    @property
    def code(self) -> int:
        """0 when no repo relies on a deprecation asked about, 1 when one does"""
        return 1 if any(b.relying for b in self.blocks) else 0

    def text(self, today: dt.date) -> str:
        """A line naming the date and the repos read, which a decision cites, then one block per deprecation"""
        count = len(self.repos)
        named = ", ".join(map(str, self.repos))
        lines = [f"{count} repo{'s' if count != 1 else ''} read on {today.isoformat()}: {named}"]
        for block in self.blocks:
            d = block.deprecation
            upgrade = "none" if d.upgrade is None else str(d.upgrade)
            lines.append(f"{d.id}: {d.subject}, replaced by {d.replacement}; upgrade: {upgrade}")
            lines += [f"  {r.repo}: {r.state.text()}" for r in block.relying]
            if not block.relying:
                lines.append(f"  none of {count} repos")
        return "\n".join(lines) + "\n"

    def json(self) -> str:
        record = {"repos": [str(r) for r in self.repos], "deprecations": [b.record() for b in self.blocks]}
        return json.dumps(record, indent=2) + "\n"


def _states(
    repo: RepoName, raw: Mapping[str, Any], relied: Sequence[Deprecation], reads: Reads
) -> dict[UpgradeId, UpgradeState]:
    """The state of each relied-on deprecation's migrating upgrade; GitHub is read only when one has an upgrade"""
    wanted = list(dict.fromkeys(d.upgrade for d in relied if d.upgrade is not None))
    if not wanted:
        return {}
    issues, pulls = reads.upgrade_issues(repo), reads.open_pulls(repo)
    return {u: upgrade_state(find_upgrade(u), raw, issues, pulls) for u in wanted}


def report(repos: Sequence[RepoName], asked: Sequence[Deprecation], reads: Reads) -> Report:
    """Read every repo, then report each deprecation asked about. A repo that can't be read, or
    whose config doesn't parse, raises one error naming every such repo after all were tried"""
    repos = unique(repos)
    if not repos:
        raise ShipmillError("no repos to read: no gate job on this host, and no --repo or --fleet")
    found: dict[RepoName, tuple[tuple[Deprecation, ...], dict[UpgradeId, UpgradeState]]] = {}
    unread: list[str] = []
    for repo in repos:
        where = f"{CONFIG_PATH.as_posix()} of {repo}"
        try:
            raw = loads(reads.config(repo), where)
            policy = Policy.parse(raw, where)
            relied = tuple(d for d in asked if d.relies(policy))
            found[repo] = (relied, _states(repo, raw, relied, reads))
        except ShipmillError as exc:
            unread.append(f"{repo}: {exc}")
    if unread:
        lines = "\n".join(f"  {line}" for line in unread)
        raise ShipmillError(
            f"can't read {len(unread)} of {len(repos)} repos, and an unread repo never counts as relying on"
            f" nothing:\n{lines}"
        )
    blocks = []
    for deprecation in asked:
        relying = []
        for repo in repos:
            relied, states = found[repo]
            if deprecation in relied:
                upgrade = deprecation.upgrade
                relying.append(Relying(repo, NOT_PROPOSED if upgrade is None else states[upgrade]))
        blocks.append(Block(deprecation, tuple(relying)))
    return Report(repos, tuple(blocks))


def asked_about(deprecation: Deprecation | None) -> tuple[Deprecation, ...]:
    """The one deprecation <id> names, else the whole catalogue in its order"""
    return CATALOGUE if deprecation is None else (deprecation,)
