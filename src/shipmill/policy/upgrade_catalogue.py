"""The config upgrades this shipmill offers and those it withdrew (spec 014). A new one is an `Upgrade`
added to `CATALOGUE`"""

from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.version import Version
from shipmill.policy.agents import Author
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy, StageKind
from shipmill.policy.release import Style
from shipmill.policy.table import CONFIG_PATH, Table
from shipmill.policy.upgrade import OwnedFile, Upgrade, UpgradeId
from shipmill.policy.workflows_major import WORKFLOWS_MAJOR


class Credit(StrEnum):
    """[agents] credit, removed: whom a merge through `shipmill gh` named in Co-authored-by (spec 049)"""

    OFF = "off"  # nobody: every merge is written as GitHub writes it
    DECIDER = "decider"  # the trusted people a record shows decided the change


def credit_of(table: Table) -> Credit | None:
    """[agents] credit: None when absent, which read as "off"; any other value, or one that
    isn't a string, exits 2"""
    if "credit" not in table.raw:
        return None
    value = table.raw["credit"]
    if not isinstance(value, str) or value not in {c.value for c in Credit}:
        raise ShipmillError(f'{CONFIG_PATH}: [agents] credit must be "off" (the default) or "decider", got {value!r}')
    return Credit(value)


def _agent_defaults(raw: Mapping[str, Any]) -> tuple[str | bool | int, ...]:
    """triage, fix, and land at their defaults, the levels a config that sets none of them has"""
    default = AutonomyPolicy()
    return (default.triage.value, default.fix.value, default.land.value)


def _author_for_credit(raw: Mapping[str, Any]) -> tuple[str | bool | int, ...] | None:
    """[agents] author = "app" when it says what the config's credit asked for, else None. No merge reads
    credit now; credit = "decider" named a merge's deciders only where the App writes (app_id) and author
    is unset (S-051-3, S-051-4), and any other config merges the same without it"""
    agents = raw.get(AGENTS_TABLE)
    if agents is None:
        return (Author.APP.value,)
    credit = credit_of(Table(agents, f"[{AGENTS_TABLE}]"))
    if credit is Credit.OFF or "author" in agents or "app_id" not in agents:
        return None
    return (Author.APP.value,)


AGENTS_TABLE = "agents"
FRAGMENTS = "changelog.d"
# A fragment's example, in each CHANGELOG style: keep-a-changelog's category heading and entry,
# or dash style's titled entry block
KEEP_A_CHANGELOG_EXAMPLE = "### Fixed\n\n- Worktrees: a branch whose tip was a merged PR's head landed (#244)\n"
DASH_EXAMPLE = "### Worktrees: a branch whose tip was a merged PR's head landed (#244)\n\nIt lands no more.\n"


def fragments_readme(example: str) -> str:
    """The fragments folder's README.md, which keeps the folder in git and is never a fragment"""
    return f"""\
# Changelog fragments

Each pull request adds its changelog entry here as its own file instead of editing
`CHANGELOG.md`, so two pull requests never conflict on it. A stable release writes the
fragments into its section of `CHANGELOG.md` and deletes them; this README stays.

Name a fragment `<issue>-<slug>.md`, such as `{FRAGMENTS}/244-merged-pr-head-landed.md`, and
write what the pull request would have added under Unreleased, in the CHANGELOG's style:

```markdown
{example}```
"""


FRAGMENTS_README = fragments_readme(KEEP_A_CHANGELOG_EXAMPLE)


def fragments_readme_text(style: Style) -> str:
    """The fragments folder's README.md, its example in the CHANGELOG's style (spec 013)"""
    return fragments_readme(KEEP_A_CHANGELOG_EXAMPLE if style is Style.KEEP_A_CHANGELOG else DASH_EXAMPLE)


def _config_readme(raw: Mapping[str, Any]) -> str:
    """The README in the config's [changelog] style, as shipmill init writes it; keep-a-changelog
    for a config that names no style"""
    changelog = raw.get("changelog", {})
    if not isinstance(changelog, dict):
        raise ShipmillError(f"{CONFIG_PATH}: changelog must be a table, got {changelog!r}")
    style = changelog.get("style", Style.KEEP_A_CHANGELOG.value)
    known = [s.value for s in Style]
    if style not in known:
        raise ShipmillError(f"{CONFIG_PATH}: [changelog] style must be one of {', '.join(known)}; got {style!r}")
    return fragments_readme_text(Style(style))


STRICT_READS = Version.parse("0.387.0")  # the release that adds the six upgrades of spec 169, slice 2
_STRICT_WHY = "shipmill's commands stop on a config that sets it, naming it (S-175-27)"


def _kept(what: str) -> str:
    """What declining the upgrade that takes a removed key or table out means"""
    return (
        f"`{what}` stays, and shipmill's commands stop on the config with exit 2, naming it, so a decline means"
        " deleting it by hand."
    )


CATALOGUE: tuple[Upgrade, ...] = (
    Upgrade(
        id=UpgradeId("changelog-fragments"),
        version=Version.parse("0.37.0"),
        table="changelog",
        key="fragments",
        value=FRAGMENTS,
        needs_table=True,  # every config releasing has [changelog]; one with releases off may leave it out (#856)
        changes=f"each pull request adds its changelog entry as a file in {FRAGMENTS}/ instead of editing CHANGELOG.md",
        why="pull requests stop conflicting on CHANGELOG.md; a stable release writes the fragments into its section",
        off="delete fragments from [changelog] once no fragment is pending",
        files=(OwnedFile(Path(FRAGMENTS) / "README.md", _config_readme),),
    ),
    Upgrade(
        id=UpgradeId("stable-every-batch"),
        version=Version.parse("0.53.0"),
        table="lanes.stable",
        key="quiet_minutes",
        value=30,
        needs_table=True,
        changes=(
            "stable releases ship every batch of merges whose CI passed, instead of an rc three days old that"
            " nobody ran; a breaking change still waits for the maintainer's hand start; the rc lane stays for"
            " people who pin pre-releases and can be deleted along with promote_from when no milestone gates"
            " the stable lane"
        ),
        why="a time soak checks nothing: in those days nobody runs the rc and shipmill reads no telemetry (spec 029)",
        off="none: shipmill refuses min_soak_days (S-029-9)",
        removes="min_soak_days",
        # a trigger beside milestone would release before the milestone is done
        unless=("schedule", "milestone"),
        declined=("shipmill refuses `min_soak_days`, so a decline means deleting it from `[lanes.stable]` by hand."),
    ),
    Upgrade(
        id=UpgradeId("agent-autonomy"),
        version=Version.parse("0.78.0"),  # the release that adds it (spec 014); 0.77.0 shipped without it
        table="autonomy",
        key=StageKind.TRIAGE.value,
        also=(StageKind.FIX.value, StageKind.LAND.value),
        value=Autonomy.ACT.value,
        reads=_agent_defaults,
        needs_table=False,
        when=AGENTS_TABLE,
        creates=True,
        changes=(
            "[autonomy] sets triage, fix, and land, the stages agent sessions run, to the levels they have today,"
            " their defaults: triage and fix act, and land proposes"
        ),
        why=(
            "how far a session goes is then a level someone chose, not a default (spec 040), and doctor stops"
            " warning of a prompt whose words set none"
        ),
        off='set each key to "observe", "propose", or "act" in [autonomy]',
        declined="the three keep their defaults, and doctor keeps warning while the prompt says to merge.",
    ),
    Upgrade(
        id=UpgradeId("drop-agents-prs"),
        version=Version.parse("0.113.0"),  # the release that adds it (spec 047)
        table=AGENTS_TABLE,
        needs_table=True,
        removes="prs",
        changes=(
            "[agents] prs goes, which the gate ignores since spec 040: [autonomy] land decides whether open"
            " pull requests are its work, so no session changes what it does"
        ),
        why=_STRICT_WHY,
        off="none: nothing reads prs",
        declined=_kept("[agents] prs"),
    ),
    Upgrade(
        id=UpgradeId("drop-roadmap"),
        version=Version.parse("0.113.0"),  # the release that adds it (spec 047)
        table="roadmap",
        needs_table=True,
        drops=True,
        key="wip",
        into=AGENTS_TABLE,
        turns_on="triage keeps at most {value} issues in progress at once",
        changes=(
            "the [roadmap] table goes, which nothing reads since D-32; a wip it sets moves to [agents], where"
            " triage reads it, when [agents] sets none"
        ),
        why=_STRICT_WHY,
        off="delete wip from [agents] to turn the limit off; nothing reads [roadmap]",
        declined=_kept("[roadmap]"),
    ),
    # The six keys `policy.load` refuses that had no upgrade (spec 166 section 6, S-169-10)
    Upgrade(
        id=UpgradeId("drop-notices"),
        version=STRICT_READS,
        table="notices",
        needs_table=True,
        drops=True,
        keeps_tail=True,
        changes="the [notices] table goes, which nothing reads: shipmill posts no notice on a fixed issue (D-69)",
        why=_STRICT_WHY,
        off="none: nothing reads [notices]",
        declined=_kept("[notices]"),
    ),
    Upgrade(
        id=UpgradeId("drop-agents-plugin-update"),
        version=STRICT_READS,
        table=AGENTS_TABLE,
        needs_table=True,
        removes="plugin_update",
        changes=(
            "[agents] plugin_update goes, which shipmill refuses and drops whatever its value: gate sessions load"
            " the installed plugin (spec 031)"
        ),
        why=_STRICT_WHY,
        off="none: shipmill refuses plugin_update",
        declined=_kept("[agents] plugin_update"),
    ),
    Upgrade(
        id=UpgradeId("drop-agents-credit"),
        version=STRICT_READS,
        table=AGENTS_TABLE,
        key="author",
        reads=_author_for_credit,
        needs_table=True,
        removes="credit",
        changes=(
            '[agents] credit goes, which no merge reads: credit = "decider" becomes author = "app", so a merge names'
            ' its deciders in Co-authored-by again; no line takes its place with credit = "off", with author set,'
            " or without app_id, and merges stay as they are there"
        ),
        why=_STRICT_WHY,
        off='delete author from [agents], and a merge names no decider; credit = "off" was the default',
        declined=_kept("[agents] credit"),
    ),
    Upgrade(
        id=UpgradeId("drop-agents-notify"),
        version=STRICT_READS,
        table=AGENTS_TABLE,
        needs_table=True,
        removes="notify",
        changes="[agents] notify goes, which nothing reads: the gate sends no desktop notification (D-161)",
        why=_STRICT_WHY,
        off="none: nothing reads notify",
        declined=_kept("[agents] notify"),
    ),
    Upgrade(
        id=UpgradeId("drop-agents-remind-hours"),
        version=STRICT_READS,
        table=AGENTS_TABLE,
        needs_table=True,
        removes="remind_hours",
        changes=(
            "[agents] remind_hours goes, which nothing reads: the gate sends no desktop notification to repeat (D-161)"
        ),
        why=_STRICT_WHY,
        off="none: nothing reads remind_hours",
        declined=_kept("[agents] remind_hours"),
    ),
    Upgrade(
        id=UpgradeId("drop-agents-state-labels"),
        version=STRICT_READS,
        table=AGENTS_TABLE,
        needs_table=True,
        removes="state_labels",
        changes="[agents] state_labels goes, which nothing reads: shipmill writes and reads no state labels (D-154)",
        why=_STRICT_WHY,
        off="none: nothing reads state_labels",
        declined=_kept("[agents] state_labels"),
    ),
)


# Upgrades shipmill no longer offers, each with why: a run closes the open issue that proposes
# one, since its id names nothing `upgrade --apply` knows
WITHDRAWN: Mapping[UpgradeId, str] = {
    # S-031-21: withdrawn; the key it added is refused since (S-031-22)
    UpgradeId("plugin-update"): (
        "gate sessions load the installed plugin and report its lag (spec 031), so `[agents] plugin_update`"
        " was removed and the gate changes no install"
    ),
}


def find(upgrade_id: UpgradeId) -> Upgrade:
    """The config upgrade of the id; an unknown id is refused naming every one there is"""
    found = next((upgrade for upgrade in CATALOGUE if upgrade.id == upgrade_id), None)
    if found is None:
        known = ", ".join(str(known) for known in (*(u.id for u in CATALOGUE), WORKFLOWS_MAJOR))
        raise ShipmillError(f"unknown upgrade {upgrade_id}; known: {known}")
    return found


def pending(raw: Mapping[str, Any]) -> tuple[Upgrade, ...]:
    """The upgrades that apply to the config and that it hasn't decided"""
    return tuple(u for u in CATALOGUE if u.applies(raw) and not u.decided(raw))


def removed_keys() -> frozenset[tuple[str, str]]:
    """The keys shipmill took out, each after its table as a config writes the header, "" for a top-level one:
    those an upgrade of the catalogue deletes (D-249). Any other key no parser declares is one no release knew"""
    keys = ((f"[{u.table}]", u.removes) for u in CATALOGUE if u.removes is not None)
    return frozenset([*keys, *(("", u.table) for u in CATALOGUE if u.drops)])
