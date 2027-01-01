"""`state setup`'s rows of the plugin, the user's own skills, the labels, the repository's setting and the
gate's checkout"""

from collections.abc import Callable, Sequence
from pathlib import Path

from shipmill.commands._state_setup.row import Row, State
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_release import PLUGIN, SHIPMILL_REPO
from shipmill.domain.gate.watch_row import SHIPMILL_VERSION, WatchRow
from shipmill.policy.agents import Plugin
from shipmill.policy.plugin_settings import FILE, PluginSettings
from shipmill.policy.wanted_labels import WantedLabel

INSTALL = f"claude plugin marketplace add {SHIPMILL_REPO} && claude plugin install {PLUGIN} --scope user"
PRECEDENCE = ("local", "project", "user")  # the most specific install that applies is the one named

type Watched = Sequence[WatchRow]
"""The host's rows as `state watch` makes them, with the fields of what each detail says (#3818)"""


def watch_said(row: WatchRow) -> str:
    """A watch row as a setup row says it: its subject and detail"""
    return f"{row.subject}: {row.detail}"


def host_install(plugins: object, project: Path) -> tuple[str, str] | None:
    """The scope and version of the install that applies to the project, from `claude plugin list --json`'s
    answer; None when none does"""
    if not isinstance(plugins, list):
        raise ShipmillError("claude plugin list --json: expected a JSON array")
    found: dict[str, str] = {}
    for entry in plugins:
        if not isinstance(entry, dict) or entry.get("id") != PLUGIN:
            continue
        scope, version, where = entry.get("scope"), entry.get("version"), entry.get("projectPath")
        if not isinstance(scope, str) or not isinstance(version, str) or not isinstance(where, str | None):
            raise ShipmillError(f"claude plugin list --json: {PLUGIN} install {entry!r}")
        if where is None if scope == "user" else where is not None and Path(where) == project:
            found.setdefault(scope, version)
    return next(((scope, found[scope]) for scope in PRECEDENCE if scope in found), None)


def plugin_rows(
    mode: Plugin, settings: PluginSettings, plugins: Callable[[], object], project: Path, watched: Watched
) -> list[Row]:
    """Where the plugin loads, as [agents] plugin says it should (spec 033). An install that is behind, or
    that shadows the person's own, takes the place of an OK (spec 039). plugins is the installs' listing,
    None when claude isn't on PATH, read only where the person's install counts"""
    if settings.enabled is False:
        return [Row(State.PLUGIN_DISABLED, f"{FILE} disables {PLUGIN} on purpose")]
    if mode is Plugin.REPO:
        if settings.enabled is None:
            return [Row(State.PLUGIN_MISSING, f"{FILE} doesn't enable {PLUGIN}")]
        said = f"{FILE} enables {PLUGIN}"
    elif settings.enabled:
        said = (
            f"{FILE} enables {PLUGIN}, so every contributor's Claude Code is offered it, but [agents] plugin"
            f' is "host" (the default): --fix removes "{PLUGIN}" from enabledPlugins (and the "shipmill" entry'
            ' from extraKnownMarketplaces when no other plugin uses it), or set plugin = "repo" in [agents] to'
            " keep it"
        )
        return [Row(State.PLUGIN_COMMITTED, said)]
    elif (listed := plugins()) is None:
        said = "claude isn't on PATH, installs not read"
    else:
        install = host_install(listed, project)
        if install is None:
            return [Row(State.PLUGIN_MISSING, f"no install of {PLUGIN} applies to {project}: {INSTALL}")]
        scope, version = install
        said = f"{PLUGIN} {version} is installed at {scope} scope{'' if scope == 'user' else f' for {project}'}"
    return outdated_rows(watched) or [Row(State.PLUGIN_OK, said)]


def outdated_rows(watched: Watched) -> list[Row]:
    """The installs that are behind the latest release, the one a gate session loads among them, then those
    keyed on a folder, which shadow the person's own. The one a session loads comes from the version row's
    fields, never its detail's words (#3818)"""
    rows = [Row(State.PLUGIN_OUTDATED, watch_said(row)) for row in watched if row.state == "SHIPMILL_OUTDATED"]
    for row in watched:
        if row.state == SHIPMILL_VERSION and row.loads is not None and row.behind:
            scope, version = row.loads
            loads = f"{scope} {version} ({row.session}), older than {row.latest}"
            rows.append(Row(State.PLUGIN_OUTDATED, f"gate: a session loads {loads}"))
    shadows = [Row(State.PLUGIN_SHADOWING, watch_said(row)) for row in watched if row.state == State.PLUGIN_SHADOWING]
    return rows + shadows


def skill_rows(watched: Watched) -> list[Row]:
    """A row per user skill that answers in place of the plugin's (#236)"""
    none = "no link or copy in ~/.claude/skills or ~/.agents/skills shadows a shipmill skill"
    shadowed = [Row(State.SKILL_SHADOWED, watch_said(row)) for row in watched if row.state == State.SKILL_SHADOWED]
    return shadowed or [Row(State.SKILLS_OK, none)]


def labels_row(wanted: Sequence[WantedLabel], missing: Sequence[WantedLabel]) -> Row:
    if missing:
        return Row(State.LABELS_MISSING, ", ".join(str(label.name) for label in missing))
    return Row(State.LABELS_OK, f"{', '.join(str(label.name) for label in wanted)} exist")


def branch_row(deletes: bool) -> Row:
    if deletes:
        return Row(State.BRANCH_DELETE_ON, "GitHub deletes a pull request's branch when it merges")
    return Row(State.BRANCH_DELETE_OFF, "merged branches stay on GitHub and stacked PRs aren't retargeted")


def gate_rows(repo: str, main: Path, folder: Path | None, home: Path) -> list[Row]:
    """A warning when the gate's launchd job runs in folder under the main checkout's tmp/, which a cleanup
    deletes (#1155); home is where setup puts the gate's checkout now (#1156)"""
    if folder is None or not folder.resolve().is_relative_to((main / "tmp").resolve()):
        return []
    said = (
        f"the gate's checkout {folder} is under the repo's tmp/, which a cleanup of tmp/ deletes, and launchd"
        f" then fails every tick (#1155); move {repo}'s to {home} with shipmill-setup's Move the gate step"
    )
    return [Row(State.GATE_IN_TMP, said, warning=True)]
