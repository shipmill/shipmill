"""`shipmill upgrade` (specs 014, 175): the upgrades a shipmill offers this repository, one applied to the
checkout with nothing committed, or each proposed as an issue. It reads the config's own tables, so it
runs on a config every other command refuses for a removed key: it is what takes that key out"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Protocol

from shipmill import cli_command, ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.sweep_writes import ProposedUpgrade
from shipmill.domain.items.change import Change
from shipmill.domain.items.label_registry import UPGRADE
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.release.caller import CALLER
from shipmill.domain.release.version import Version
from shipmill.forge.labelled_issues import labelled_command, parse_labelled
from shipmill.forge.landing_branch import gh_read
from shipmill.forge.upgrade_issues import JobUpgradeIssues
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.host import checkout, land_job, workflow_files
from shipmill.host.disk import mounts
from shipmill.host.origin_head import kept_folder
from shipmill.host.tree import WorkingTree
from shipmill.ops.upgrade_apply import apply, raise_workflows
from shipmill.ops.upgrade_issue import UpgradeIssues, propose
from shipmill.policy import requires
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.settings import KEYS, judged
from shipmill.policy.table import CONFIG_PATH, Table, loads
from shipmill.policy.upgrade import Upgrade, UpgradeId
from shipmill.policy.upgrade_catalogue import find, pending
from shipmill.policy.upgrade_issue import Offer, offers
from shipmill.policy.workflows_major import WORKFLOWS_MAJOR, WorkflowsMajor
from shipmill.store.follow import follow

NAME = "upgrade"
HELP = "the config upgrades this shipmill offers: list them, apply one, or propose each as an issue"
ERRORS_AS_LINES = True  # land.yml puts what it prints in the run's summary

type Issues = Callable[[Path], Sequence[LabelledIssue]]
"""The shipmill-upgrade issues of the checkout's repository, open and closed"""


class JobIssues(UpgradeIssues, Protocol):
    """The upgrade issues as `--propose` writes them, with what each write changed"""

    @property
    def wrote(self) -> Sequence[Change]: ...


@dataclass(frozen=True, slots=True)
class Upgrades(ops.Result):
    """`upgrades`: each pending upgrade as `upgrade --apply` would make it, whether its edit `adds` its
    lines here, the command that makes it (`apply`), and the number of its open issue, null where it has
    none; a declined one is left out"""

    upgrades: tuple[Mapping[str, Any], ...]


@dataclass(frozen=True, slots=True)
class UpgradeApplied(ops.Result):
    """What one upgrade's edit changed in the checkout"""

    id: str
    config: str | None  # the config's path; null for an upgrade that leaves it as it is
    line: str | None
    lines: tuple[str, ...]
    into: str | None  # the table the lines went in
    table: str | None  # the table the edit is about
    removed: str | None  # the key it took out
    dropped: str | None  # the whole table it took out
    removed_lines: tuple[str, ...]  # as the file wrote them
    created: tuple[str, ...]
    kept: tuple[str, ...]
    workflows: tuple[str, ...]  # the workflow files `workflows-major` wrote
    refused: tuple[Mapping[str, str], ...]  # S-052-11: as the edit leaves the config


@dataclass(frozen=True, slots=True)
class Proposed:
    id: str
    issue: int
    outcome: str


@dataclass(frozen=True, slots=True)
class UpgradesProposed(ops.Result):
    level: Autonomy
    proposed: tuple[Proposed, ...]


def raw_config(top: Path) -> Mapping[str, Any]:
    """The working tree's config as its file writes it, `requires` checked"""
    text = checkout.config_text(top)
    if text is None:
        raise ShipmillError(
            f"no release policy at {top / CONFIG_PATH}", "run it in the repo's checkout, or pass --repo PATH"
        )
    return loads(text, str(top / CONFIG_PATH))


def listed(top: Path) -> Sequence[LabelledIssue]:
    repo = checkout.origin(top)
    if repo is None:
        raise ShipmillError(f"{top} has no GitHub origin, so its {UPGRADE} issues can't be read")
    return parse_labelled(gh_read(["gh", *labelled_command(UPGRADE), "-R", repo], None, "gh issue list"))


def read(top: Path, major: WorkflowsMajor | None, issues: Issues = listed) -> Upgrades:
    """GitHub is read only when an upgrade is pending, to leave out the declined ones"""
    raw = raw_config(top)
    waits = pending(raw) or (major is not None and major.pending)
    found = offers(raw, issues(top), major) if waits else ()
    return Upgrades(NAME, tuple(_record(offer, raw) for offer in found))


def _record(offer: Offer, raw: Mapping[str, Any]) -> Mapping[str, Any]:
    upgrade = offer.upgrade
    found = {"issue": offer.issue, "apply": f"{cli_command()} {NAME} --apply {upgrade.id}"}
    if isinstance(upgrade, WorkflowsMajor):
        return {**upgrade.record(), "adds": False, **found}
    return {**upgrade.record(raw), "adds": upgrade.adds(raw), **found}


def applied(top: Path, upgrade: Upgrade) -> UpgradeApplied:
    """The keys the edited config still sets that no shipmill reads are read before the edit is written, so a
    config they can't be read of is left as it was"""
    refused: list[RefusedKey] = []

    def check(text: str) -> None:
        refused.extend(judged(text, str(CONFIG_PATH), tables=KEYS).refused)

    done = apply(WorkingTree(top), upgrade, check)
    edited = done.edited
    lines = edited.lines if edited.added else ()
    return UpgradeApplied(
        NAME,
        id=str(upgrade.id),
        config=CONFIG_PATH.as_posix(),
        line="\n".join(lines) if edited.added else None,
        lines=lines,
        into=upgrade.target,
        table=upgrade.table,
        removed=upgrade.removes,
        dropped=upgrade.table if upgrade.drops else None,
        removed_lines=edited.removed,
        created=tuple(path.as_posix() for path in done.created),
        kept=tuple(path.as_posix() for path in done.kept),
        workflows=(),
        refused=tuple(key.record() for key in refused),
    )


def moved(top: Path, major: WorkflowsMajor | None) -> UpgradeApplied:
    """`workflows-major` applied"""
    wrote = raise_workflows(WorkingTree(top), major, workflow_files.in_checkout(top), land_job.text)
    return UpgradeApplied(
        NAME,
        id=str(WORKFLOWS_MAJOR),
        config=None,
        line=None,
        lines=(),
        into=None,
        table=None,
        removed=None,
        dropped=None,
        removed_lines=(),
        created=(),
        kept=(),
        workflows=tuple(path.as_posix() for path in wrote),
        refused=(),
    )


def in_job(top: Path) -> JobIssues:
    """The issues written with the workflow's own token; refused outside a GitHub Actions job"""
    return JobUpgradeIssues(WorkflowWriter(top, NAME))


def proposed(top: Path, major: WorkflowsMajor | None, github: JobIssues) -> UpgradesProposed:
    """Each pending upgrade's issue opened or brought up to date, and the item cache with it, after a
    failure too: the writes before it went through"""
    raw = raw_config(top)
    level = AutonomyPolicy.parse(Table(raw, str(CONFIG_PATH)).table("autonomy", optional=True)).upgrade
    fix = f"grant `issues: write` to the job in {CALLER} that calls shipmill's land.yml"
    try:
        done = propose(raw, level, github, fix, major)
    finally:
        wrote = tuple(github.wrote)
        follow(
            lambda: kept_folder(top),
            mounts,
            f"shipmill {NAME}",
            tuple(dict.fromkeys(c.ref for c in wrote)),
            wrote,
            lambda: None,
        )
    return UpgradesProposed(NAME, level, tuple(_proposed(one) for one in done))


def _proposed(one: ProposedUpgrade) -> Proposed:
    return Proposed(one.id, one.issue, str(one.outcome))


def run(
    argv: Sequence[str],
    issues: Issues = listed,
    job: Callable[[Path], JobIssues] = in_job,
    running: Callable[[], Version] = requires.running,
) -> Upgrades | UpgradeApplied | UpgradesProposed:
    parser = arguments(
        NAME, "List the pending upgrades, apply one to the checkout, or propose each as a shipmill-upgrade issue."
    )
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--apply", metavar="ID", help="make the upgrade's edit in the checkout; commit nothing")
    how.add_argument(
        "--propose",
        action="store_true",
        help="in the release workflow's land job: open or update one issue per pending upgrade, with the job's token",
    )
    args = parser.parse_args(argv)
    top = checkout.top(args.repo)
    offered = partial(WorkflowsMajor.of, running(), partial(workflow_files.in_checkout, top))
    if args.apply is not None:
        wanted = UpgradeId(args.apply)
        return moved(top, offered()) if wanted == WORKFLOWS_MAJOR else applied(top, find(wanted))
    if args.propose:
        return proposed(top, offered(), job(top))
    return read(top, offered(), issues)
