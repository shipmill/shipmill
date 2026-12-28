"""The config upgrades' issues (specs 014 and 047): opened, updated and closed from the gate's tick, as
the App, and by `upgrade --propose` in a release job. What an upgrade is and says is `policy`'s"""

import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import upgrade_fix
from shipmill.domain.gate.proposed import ConfigDigest
from shipmill.domain.gate.sweep_writes import Outcome, Proposals, ProposedUpgrade
from shipmill.domain.items.label_registry import UPGRADE as UPGRADE_LABEL
from shipmill.domain.items.label_registry import UPGRADE_LATER as UPGRADE_LATER_LABEL
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.marks.agent_marker import unmarked
from shipmill.domain.release.version import Version
from shipmill.policy import requires
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy
from shipmill.policy.gate_job import first_line
from shipmill.policy.table import CONFIG_PATH, Table
from shipmill.policy.upgrade import UpgradeId
from shipmill.policy.upgrade_catalogue import CATALOGUE, WITHDRAWN, pending
from shipmill.policy.upgrade_issue import ahead, body, issues_of, marked, offers, renewed, title
from shipmill.policy.workflows_major import Workflows, WorkflowsMajor


class UpgradeIssues(Protocol):
    """The upgrade issues of one repo: the gate's writes go out as the App, by `GhCli`, and a release job's
    by `forge.upgrade_issues`"""

    def labelled_issues(self, label: str) -> list[LabelledIssue]: ...

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> int: ...

    def update_issue(self, number: int, title: str, body: str, labels: Sequence[str] = ()) -> None: ...

    def close_issue(self, number: int, comment: str) -> None: ...

    def remove_label(self, number: int, label: str) -> None: ...


def propose(
    raw: Mapping[str, Any], level: Autonomy, github: UpgradeIssues, fix: str, workflows: WorkflowsMajor | None = None
) -> list[ProposedUpgrade]:
    """Close as completed the open issue of each upgrade the config decided, and the open issue
    of each WITHDRAWN upgrade, naming why; then, unless the
    upgrade autonomy is observe, open or update one issue per offer, taking shipmill-upgrade-later
    off an issue whose upgrade is newer than the version its pair records (before the update
    rewrites the pair). A run never moves an issue backwards (spec 047): it rewrites no issue
    whose pair records a newer version than its catalogue's, reporting it unchanged, and leaves
    out of the result, open and as it is, an issue whose id neither CATALOGUE nor WITHDRAWN knows.
    workflows is what the running shipmill makes of the repo's own workflows, None for one that offers
    nothing there; its issue closes once they pin its major version, and a newer shipmill's stays.
    A failure names the upgrade, and fix says how to grant `issues: write` when GitHub refused it"""
    waiting = [str(u.id) for u in pending(raw)]  # first: a malformed config fails before GitHub is asked
    if workflows is not None and workflows.pending:
        waiting.append(str(workflows.id))
    try:
        issues = github.labelled_issues(UPGRADE_LABEL)
    except ShipmillError as exc:
        named = ", ".join(waiting) or "no pending upgrade"
        raise ShipmillError(f"can't read the {UPGRADE_LABEL} issues ({named}): {exc}") from exc
    done: list[ProposedUpgrade] = []
    for upgrade in CATALOGUE:
        if not upgrade.decided(raw):
            continue
        for issue in issues_of(issues, upgrade)[0]:
            settled = "no longer sets" if upgrade.removes is not None else "sets"
            table = upgrade.section(raw) or {}
            keys = [upgrade.removes] if upgrade.removes is not None else [k for k in upgrade.keys if k in table]
            named = ", ".join(f"`{k}`" for k in keys)  # the keys that decided it, not only the first
            where = f"`[{upgrade.table}]` in `{CONFIG_PATH.as_posix()}` {settled} {named}"
            if upgrade.drops:
                where = f"`{CONFIG_PATH.as_posix()}` has no `[{upgrade.table}]` table"
            text = f"{where}: {upgrade.id} is decided, so this issue is done."
            with _named(upgrade.id, fix):
                github.close_issue(issue.number, text)
            done.append(ProposedUpgrade(str(upgrade.id), issue.number, Outcome.CLOSED))
    if workflows is not None and not workflows.pending:
        for issue in issues_of(issues, workflows)[0]:
            if ahead(workflows, issue):
                continue
            text = (
                f"No workflow here pins a major version of shipmill's below v{workflows.major}: {workflows.id} is"
                " decided, so this issue is done."
            )
            with _named(workflows.id, fix):
                github.close_issue(issue.number, text)
            done.append(ProposedUpgrade(str(workflows.id), issue.number, Outcome.CLOSED))
    for issue in sorted(issues, key=lambda i: i.number):  # S-031-21: an id no catalogue entry has any more
        name = marked(issue)
        if issue.closed or name is None or name not in WITHDRAWN:
            continue
        with _named(name, fix):
            github.close_issue(issue.number, f"shipmill no longer offers {name}: {WITHDRAWN[name]}.")
        done.append(ProposedUpgrade(str(name), issue.number, Outcome.WITHDRAWN))
    if level is Autonomy.OBSERVE:
        return done
    for offer in offers(raw, issues, workflows):
        offered = offer.upgrade
        wanted_title, wanted = title(offered), body(offered, raw)
        with _named(offered.id, fix):
            if offer.issue is None:
                number = github.create_issue(wanted_title, wanted, (UPGRADE_LABEL,))
                done.append(ProposedUpgrade(str(offered.id), number, Outcome.OPENED))
                continue
            issue = next(i for i in issues if i.number == offer.issue)
            if ahead(offered, issue):  # S-047-7: a newer shipmill wrote it; never move it backwards
                done.append(ProposedUpgrade(str(offered.id), issue.number, Outcome.UNCHANGED))
                continue
            renew = renewed(offered, issue)
            if renew:  # first: a failed update after it leaves the old pair to compare again
                github.remove_label(issue.number, UPGRADE_LATER_LABEL)
            stored = unmarked(issue.body.replace("\r\n", "\n")).strip()  # less GhCli's marker (spec 050)
            same = (issue.title, stored) == (wanted_title, wanted.strip())
            if not same:
                github.update_issue(issue.number, wanted_title, wanted)
            outcome = Outcome.RENEWED if renew else Outcome.UNCHANGED if same else Outcome.UPDATED
            done.append(ProposedUpgrade(str(offered.id), issue.number, outcome))
    return done


@contextmanager
def _named(upgrade: UpgradeId, fix: str) -> Iterator[None]:
    """Re-raise a GitHub failure naming the upgrade, with the fix for a refused write"""
    try:
        yield
    except ShipmillError as exc:
        raise ShipmillError(f"upgrade {upgrade}: {exc}; if GitHub refused it (403): {fix}") from exc


@dataclass(frozen=True, slots=True)
class Upgrader[I]:
    """What a sweep's config-upgrade proposal reads and writes with (spec 047), as tests pass
    fakes: the config at the default branch's head (head_config), GitHub writing as the App,
    and GitHub for a dry run's read, which writes nothing and mints no token; and the workflow files at
    that head, read only by a shipmill whose major version a workflow can pin below"""

    config: Callable[[], Mapping[str, Any]]
    as_app: Callable[[I], UpgradeIssues]
    reader: Callable[[], UpgradeIssues]
    workflows: Workflows = dict
    running: Callable[[], Version] = requires.running

    def major(self) -> WorkflowsMajor | None:
        return WorkflowsMajor.of(self.running(), self.workflows)


@dataclass(frozen=True, slots=True)
class SweptUpgrades:
    """What a sweep's proposal did: the decision line's part (S-047-10), and what sweep.json
    keeps, None for a gate without an App and for a dry run, which propose nothing"""

    line: str
    stored: Proposals | None


def sweep_upgrades[I](upgrader: Upgrader[I], identity: I | None, repo: str, dry_run: bool) -> SweptUpgrades:
    """Spec 047: propose() for the config at the default branch's head, at its
    [autonomy] upgrade level, writing as the App; without one (no [agents] app_id, D-14, D-54)
    it reads and writes nothing. A dry run proposes nothing and says what it would, from the
    list `shipmill upgrade --json` prints. A shipmill error is the result's, never the tick's
    (S-047-9, as the prune's is, D-56)"""
    if identity is None:
        return SweptUpgrades("upgrades: none proposed, [agents] sets no app_id", None)
    try:
        raw = upgrader.config()
        level = AutonomyPolicy.parse(Table(raw, str(CONFIG_PATH)).table("autonomy", optional=True)).upgrade
        major = upgrader.major()
        observed = ", [autonomy] upgrade = observe" if level is Autonomy.OBSERVE else ""
        if dry_run:
            waits = pending(raw) or (major is not None and major.pending)
            found = offers(raw, upgrader.reader().labelled_issues(UPGRADE_LABEL), major) if waits else ()
            would = [str(o.upgrade.id) if o.issue is None else f"{o.upgrade.id} (#{o.issue})" for o in found]
            shown = ", ".join(would) if would and level is not Autonomy.OBSERVE else "none"
            return SweptUpgrades(f"upgrades: would propose {shown}{observed}", None)
        done = propose(raw, level, upgrader.as_app(identity), upgrade_fix(repo), major)
    except ShipmillError as exc:
        failed = Proposals(error=first_line(exc))
        return SweptUpgrades(failed.line(), None if dry_run else failed)
    proposals = Proposals(tuple(done))
    return SweptUpgrades(f"{proposals.line()}{observed}", proposals)


def digest_of(raw: Mapping[str, Any], workflows: WorkflowsMajor | None = None) -> ConfigDigest:
    """#2503: the digest of a parsed config, the same for any order of its keys, and of the workflows'
    pins below the running major version, so a tick proposes again once either changed"""
    below = () if workflows is None else tuple(map(str, workflows.below))
    read = [raw, below] if below else raw
    return ConfigDigest.of(json.dumps(read, sort_keys=True, default=str, separators=(",", ":")))


def config_digest[I](upgrader: Upgrader[I], identity: I | None) -> ConfigDigest | None:
    """#2503: the digest of the config an upgrade proposal reads, read once a tick (D-158);
    None without an App, which reads none (D-14), or without a config to read, whose proposal
    fails and says so"""
    if identity is None:
        return None
    try:
        return digest_of(upgrader.config(), upgrader.major())
    except ShipmillError:  # the proposal reads it again and records the failure (S-047-9)
        return None
