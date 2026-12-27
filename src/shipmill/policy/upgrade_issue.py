"""What a config upgrade's issue says, and what the repo's upgrade issues say of the upgrades.

Proposing one opens an issue labelled shipmill-upgrade that the upgrade's pair opens (spec 160,
`config_marks`), kept up to date on later runs. Closing that issue while the config lacks the key is a
decline: the upgrade is never proposed again, nor listed as pending. An issue the maintainer
answered "not now" carries shipmill-upgrade-later, which a run takes off only once the upgrade's
version is newer than the one the issue's pair records (S-014-14). An upgrade shipmill no
longer offers is WITHDRAWN: a run closes its open issue, saying why (S-031-21).

An issue labelled shipmill-upgrade that is shipmill's own and has no upgrade pair, such as one in
the legacy spelling, is unread (spec 160 D3): no run parses it, so it can't say which upgrade it
proposes or declined. While the repo has one, open or closed, no upgrade up to LEGACY_THROUGH is
offered unless an issue of its own already proposes it: none is filed beside it, and the decline
it may record is kept. An upgrade newer than LEGACY_THROUGH no legacy issue can name, so it is
offered as before. Taking the label off such an issue lets the upgrades it held back be offered.

Two shipmill releases may propose on one repo (spec 047), so a run never moves an issue
backwards: it leaves as it is an issue whose pair records a version newer than its own, and one
whose pair names an id it doesn't know and hasn't withdrawn (a newer shipmill's upgrade)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill import UVX
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label_registry import UPGRADE_LATER
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.marks import config_marks
from shipmill.domain.release.version import Version
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.upgrade import Upgrade, UpgradeId, as_toml
from shipmill.policy.upgrade_catalogue import pending
from shipmill.policy.workflows_major import WorkflowsMajor

type Offered = Upgrade | WorkflowsMajor

# Spec 160 D3: the last release whose upgrade issues opened with the legacy line, so the newest
# upgrade an unread issue can propose or have declined
LEGACY_THROUGH = Version.parse("0.336.0")


def marker(upgrade: Offered) -> str:
    """The pair the upgrade's issue opens with: its id, and the release that last changed it"""
    return config_marks.upgrade_pair(config_marks.UpgradeMark(str(upgrade.id), str(upgrade.version)))


def marked(issue: LabelledIssue) -> UpgradeId | None:
    """The upgrade an issue proposes, from the upgrade pair that opens its body; None for an
    issue without one"""
    found = config_marks.upgrade(issue.body)
    return None if found is None else UpgradeId(found.id)


def unread(issue: LabelledIssue) -> bool:
    """Spec 160 D3: an issue (labelled shipmill-upgrade) that is shipmill's own and has no upgrade
    pair, such as one in the legacy spelling: it proposes or declined an upgrade no run reads"""
    return config_marks.unread(issue.body, config_marks.UPGRADE)


def asked(issue: LabelledIssue) -> Version | None:
    """The upgrade's version the issue was last asked about, which its pair records; None for
    a pair without a version shipmill reads"""
    found = config_marks.upgrade(issue.body)
    if found is None:
        return None
    try:
        return Version.parse(found.version)
    except ShipmillError:
        return None


def renewed(upgrade: Offered, issue: LabelledIssue) -> bool:
    """Whether the issue's "not now" lapses: it carries shipmill-upgrade-later, and the upgrade
    is newer, in version order, than the version its pair records. An unreadable version
    keeps the label: the question waits for the next release that changes the upgrade"""
    if UPGRADE_LATER not in issue.labels:
        return False
    version = asked(issue)
    return version is not None and upgrade.version > version


def ahead(upgrade: Offered, issue: LabelledIssue) -> bool:
    """Whether a newer shipmill wrote the issue: its pair records a version newer, in version
    order, than this catalogue's version of the upgrade (spec 047). An unreadable version is not
    newer: the run rewrites the issue with its own pair, as S-014-14 has it"""
    version = asked(issue)
    return version is not None and version > upgrade.version


@dataclass(frozen=True, slots=True)
class Offer:
    """A pending upgrade with no declined proposal, and its open issue when it has one"""

    upgrade: Offered
    issue: int | None


def issues_of(issues: Sequence[LabelledIssue], upgrade: Offered) -> tuple[list[LabelledIssue], list[LabelledIssue]]:
    """The upgrade's open issues and its closed ones, each by number. A closed issue of an older major
    version answers nothing about the next one, so `workflows-major` leaves it out"""
    mine = sorted((i for i in issues if marked(i) == upgrade.id), key=lambda i: i.number)
    closed = [i for i in mine if i.closed]
    if isinstance(upgrade, WorkflowsMajor):
        closed = [i for i in closed if (version := asked(i)) is None or version >= upgrade.version]
    return [i for i in mine if not i.closed], closed


def held_back(upgrade: Offered, issues: Sequence[LabelledIssue]) -> bool:
    """Spec 160 D3: whether an unread issue among issues, open or closed, may be the upgrade's own
    proposal or decline: the upgrade is no newer than LEGACY_THROUGH, the last release that wrote
    the legacy line, so no second issue is filed and a decline is kept"""
    return upgrade.version <= LEGACY_THROUGH and any(unread(i) for i in issues)


def offers(
    raw: Mapping[str, Any], issues: Sequence[LabelledIssue], workflows: WorkflowsMajor | None = None
) -> tuple[Offer, ...]:
    """The pending upgrades, less those declined: an upgrade whose issue was closed, and has
    no open one, while the config lacks its key; and, with no issue of its own, one an unread
    issue holds back (held_back). issues are the shipmill-upgrade issues, open and closed
    (GitHub.labelled_issues); workflows is what the running shipmill makes of the repo's own workflows"""
    found = []
    waiting: list[Offered] = [*pending(raw)]
    if workflows is not None and workflows.pending:
        waiting.append(workflows)
    for upgrade in waiting:
        opened, closed = issues_of(issues, upgrade)
        if opened:
            found.append(Offer(upgrade, opened[0].number))
        elif not closed and not held_back(upgrade, issues):
            found.append(Offer(upgrade, None))
    return tuple(found)


def title(upgrade: Offered) -> str:
    if isinstance(upgrade, WorkflowsMajor):
        return f"shipmill upgrade: call shipmill's v{upgrade.major} workflows"
    return f"shipmill upgrade: turn on {upgrade.id}"


def _takes_out(upgrade: Upgrade) -> bool:
    """Whether the issue's body shows the edit as the lines it takes out: one with no key of its
    own, one that drops a table, or one that reads from the config whether a line takes the
    removed key's place"""
    return upgrade.key is None or upgrade.drops or (upgrade.removes is not None and upgrade.reads is not None)


def _edit_text(upgrade: Upgrade, raw: Mapping[str, Any]) -> str:
    """What the edit does to the config, for the issue's body, ending where the toml block starts"""
    config = CONFIG_PATH.as_posix()
    if upgrade.drops:
        what = "the blank lines under them" if upgrade.keeps_tail else "its lines up to the next table's header"
        dropped = (
            f"It deletes the `[{upgrade.table}]` table from `{config}` (its header, its keys, and {what})"
            " and keeps every other line"
        )
        if upgrade.key is None:
            return f"{dropped}. It adds none."
        moved = upgrade.settings(raw)
        if not moved:
            return f"{dropped}. It adds no line: {upgrade.unmoved(raw)}."
        ((key, value),) = moved.items()
        limit = upgrade.turns_on.format(value=value)
        return (
            f"{dropped}. It moves `{key} = {as_toml(value)}` into `[{upgrade.target}]`, which turns it on, since"
            f" nothing reads `[{upgrade.table}]`'s `{key}` today: {limit}."
        )
    if upgrade.removes is not None and upgrade.reads is not None and upgrade.adds(raw):
        return (
            f"It puts the line below in the place of the `{upgrade.removes}` line of `[{upgrade.table}]` in"
            f" `{config}`, a trailing comment with it, and keeps every other line."
        )
    if _takes_out(upgrade):
        return (
            f"It deletes the `{upgrade.removes}` line from `[{upgrade.table}]` in `{config}`, a trailing comment"
            " with it, keeps every other line, and adds none."
        )
    if upgrade.removes is None:
        created = "".join(f" and creates `{f.path.as_posix()}`" for f in upgrade.files)
        what = "these lines" if upgrade.also else "this line"
        table = " (the table too, when the file has none)" if upgrade.creates else ""
        return f"It adds {what} under `[{upgrade.table}]`{table} in `{config}`{created}:"
    keys = ", ".join(f"`{k}`" for k in (upgrade.key, *upgrade.unless))
    return (
        f"It deletes the `{upgrade.removes}` line from `[{upgrade.table}]` in `{config}`, keeps every other line,"
        f" and, when the table sets none of {keys}, adds this one in its place:"
    )


def _decided_text(upgrade: Upgrade) -> str:
    """When the config has decided the upgrade, for the issue's body"""
    if upgrade.drops:
        return f"`{CONFIG_PATH.as_posix()}` has no `[{upgrade.table}]` table"
    if upgrade.removes is None:
        if upgrade.also:
            keys = ", ".join(f"`{key}`" for key in upgrade.keys)
            return f"`[{upgrade.table}]` sets any of {keys}, to any value"
        return f"`[{upgrade.table}]` sets `{upgrade.key}`, to any value"
    return f"`[{upgrade.table}]` no longer sets `{upgrade.removes}`"


def _diff(upgrade: Upgrade, raw: Mapping[str, Any]) -> list[str]:
    """The edit as a diff block, for the issue's body: each line it takes out, and each it adds
    under its table's header"""
    taken = [f"-{line}" for line in upgrade.removed(raw)]
    shown = taken if upgrade.drops else [f" [{upgrade.table}]", *taken]
    added = upgrade.lines(raw) if upgrade.adds(raw) else ()
    if added:
        header = [f" [{upgrade.target}]"] if upgrade.drops else []  # else the block opens with it
        shown += [*header, *(f"+{line}" for line in added)]
    return ["```diff", *shown, "```"]


def body(upgrade: Offered, raw: Mapping[str, Any] | None = None) -> str:
    """The issue's body; its lines carry the values for raw, the config being upgraded"""
    if isinstance(upgrade, WorkflowsMajor):
        return _workflows_body(upgrade)
    lines = [
        marker(upgrade),
        f"shipmill {upgrade.version} offers **{upgrade.id}**, which needs an opt-in in `{CONFIG_PATH.as_posix()}`."
        " shipmill never turns it on by itself.",
        "",
        f"- What it changes: {upgrade.changes}",
        f"- Why: {upgrade.why}",
        f"- To turn it off later: {upgrade.off}",
        "",
        _edit_text(upgrade, raw or {}),
        "",
        *(
            _diff(upgrade, raw or {})
            if _takes_out(upgrade)
            else ["```toml", f"[{upgrade.table}]", *upgrade.lines(raw or {}), "```"]
        ),
        "",
        *_answers(upgrade, upgrade.declined),
        f"Each release shipmill cuts updates this issue while the upgrade is pending, and closes it once"
        f" {_decided_text(upgrade)}.",
    ]
    return "\n".join(lines) + "\n"


def _answers(upgrade: Offered, declined: str) -> list[str]:
    """How to accept the upgrade and how to decline it, for the issue's body"""
    return [
        "### Accept",
        "",
        "- Answer the question shipmill's agent asks on this issue, or",
        "- Make the change yourself and open a pull request with it:",
        "",
        "```",
        f"{UVX} upgrade --apply {upgrade.id}",
        "```",
        "",
        "### Decline",
        "",
        f"Say so here, or close this issue: shipmill won't propose {upgrade.id} again."
        + (f" {declined}" if declined else ""),
        "",
    ]


def _workflows_body(upgrade: WorkflowsMajor) -> str:
    lines = [
        marker(upgrade),
        f"shipmill {upgrade.version} offers **{upgrade.id}**: this repository's workflows call an older major version"
        " of shipmill's. shipmill never changes them by itself.",
        "",
        f"- What it changes: {upgrade.changes}",
        f"- Why: {upgrade.why}",
        f"- To turn it off later: {upgrade.off}",
        "",
        f"It moves these `uses:` lines to `@v{upgrade.major}`:",
        "",
        *(f"- `{pin.path}`, job `{pin.job}`: `{pin.file}@v{pin.major}`" for pin in upgrade.below),
        "",
        *_answers(upgrade, "The workflows then stay at the major version they pin."),
        f"shipmill updates this issue while the upgrade is pending, and closes it once no workflow pins a major"
        f" version below v{upgrade.major}.",
    ]
    return "\n".join(lines) + "\n"
