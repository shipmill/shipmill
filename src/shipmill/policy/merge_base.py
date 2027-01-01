"""What the merge gate reads of a repo's config at its merge base: one parse of the text and the few
settings a verdict takes from it, each checked as it is read. An unknown key, or a section the gate
takes nothing from, stops no merge: `load`, which refuses the whole config for either, would hold
every pull request into the branch, the one that fixes the config included. A mistyped name that would lose
a guard unseen does stop it, by D-234's rule: a near miss of [agents], [environments] or the maintainer role"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import INCIDENT
from shipmill.policy.agents import refuse_lost_maintainer
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.settings import KEYS
from shipmill.policy.table import CONFIG_PATH, lost_table, raw

_LEVELS = [level.value for level in Autonomy]
GUARDS = ("agents", "environments")
"""The tables whose loss would drop a hold unseen: the zones' questions, and an open incident's"""
FIX = "correct it in {where}; the merge gate reads this too, so the maintainer merges the fix by hand"
_DISPATCHED = ("dispatch", "after_publish")
"""The keys of a lane that name the workflows shipmill dispatches for a tag"""


@dataclass(frozen=True, slots=True)
class BaseSettings:
    """The settings a verdict takes from its base; the defaults are a repo's with no config"""

    agents: bool = False
    """The config has [agents]: `zone classify` names the zones (spec 030)"""
    maintainers: frozenset[str] = frozenset()
    """The users `[agents.roles] maintainer` lists, lowercased; with none, a login with admin on the
    repo is the maintainer (spec 055)"""
    window: bool = False
    """The config has [land.window], which `window` reads and checks (spec 056)"""
    revert: Autonomy = Autonomy.OBSERVE
    """[autonomy] revert (spec 079)"""
    environments: tuple[str, ...] = ()
    """The [environments], whose latest deploys an incident holds (#1481)"""
    incident_label: str = INCIDENT
    """[operate] incident_label, read only of a config with environments"""
    hotfix_lane: bool = False
    """The config has [lanes.hotfix]: a pull request into release/X.Y is a hotfix"""
    fragments: str | None = None
    """The [changelog] fragments folder (spec 013), whose files every pull request may add (spec 085)"""
    text: Mapping[str, Any] = field(default_factory=dict, repr=False)
    where: str = ""

    def release_workflows(self) -> frozenset[str]:
        """The workflow files shipmill dispatches on a tag, so a run of one tests or deploys the tag and
        not the branch: each lane's `dispatch` and `after_publish` (#1485) and each environment's `workflow`
        (#2198). Read when a failed check asks, so a malformed lane stops no other verdict"""
        return release_workflows(self.text, self.where)

    def app_id(self) -> int | None:
        """[agents] app_id, the App whose bot login `script pr-gate` takes when it runs without --bot-login
        (#3960); None without it. Read when that run asks, so a malformed one stops no other verdict"""
        agents = _section(self.text, "agents", self.where) or {}
        value = agents.get("app_id")
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            raise ShipmillError(f"{self.where} sets [agents] app_id to {value!r}, not a number")
        return value


def read(text: str, where: str) -> BaseSettings:
    """The settings of the config's text, where naming the file and its ref. A `ShipmillError` names the
    first setting it can't read"""
    top = raw(text, where)
    if lost := lost_table(top, KEYS, GUARDS):
        raise ShipmillError(f"{where}: {lost} {FIX.format(where=CONFIG_PATH)}")
    agents = _section(top, "agents", where)
    maintainers = _maintainers(agents, where)
    land = top.get("land")
    revert = _revert(top, where)
    environments = tuple(_environments(top, where))
    label = _incident_label(top, where) if environments else INCIDENT
    lanes = top.get("lanes")
    return BaseSettings(
        agents is not None,
        maintainers,
        isinstance(land, dict) and "window" in land,
        revert,
        environments,
        label,
        isinstance(lanes, dict) and "hotfix" in lanes,
        _fragments(top),
        top,
        where,
    )


def release_workflows(top: Mapping[str, Any], where: str) -> frozenset[str]:
    """`BaseSettings.release_workflows` of a parsed config, for a reader of these names alone"""
    lanes = _section(top, "lanes", where) or {}
    found: set[str] = set()
    for name, lane in lanes.items():
        if not isinstance(lane, dict):
            raise ShipmillError(f"{where}: lanes.{name} is not a table")
        for key in _DISPATCHED:
            files = lane.get(key, [])
            if not isinstance(files, list) or not all(isinstance(file, str) for file in files):
                raise ShipmillError(f"{where}: lanes.{name} {key} is not an array of workflow files: {files!r}")
            found.update(files)
    for name, environment in _environments(top, where).items():
        file = environment.get("workflow")
        if file is not None and not isinstance(file, str):
            raise ShipmillError(f"{where}: environments.{name} workflow is not a workflow file: {file!r}")
        found.update(() if file is None else (file,))
    return frozenset(found)


def _section(top: Mapping[str, Any], name: str, where: str) -> dict[str, Any] | None:
    table = top.get(name)
    if table is not None and not isinstance(table, dict):
        raise ShipmillError(f"{where}: {name} is not a table")
    return table


def _maintainers(agents: Mapping[str, Any] | None, where: str) -> frozenset[str]:
    """A team names no user here"""
    roles = None if agents is None else agents.get("roles")
    if roles is not None and not isinstance(roles, dict):
        raise ShipmillError(f"{where}: [agents.roles] is not a table")
    for name in roles or ():
        try:
            refuse_lost_maintainer(name)
        except ShipmillError as exc:
            raise ShipmillError(f"{where}: {exc} {FIX.format(where=CONFIG_PATH)}") from None
    fillers = None if roles is None else roles.get("maintainer")
    if fillers is None:
        return frozenset()
    if not isinstance(fillers, list) or not all(isinstance(filler, str) for filler in fillers):
        raise ShipmillError(f"{where}: [agents.roles] maintainer is not an array of logins and @org/team entries")
    return frozenset(filler.lower() for filler in fillers if not filler.startswith("@"))


def _revert(top: Mapping[str, Any], where: str) -> Autonomy:
    level = (_section(top, "autonomy", where) or {}).get("revert", Autonomy.OBSERVE.value)
    if level not in _LEVELS:
        raise ShipmillError(f"{where}: [autonomy] revert must be one of {_LEVELS}, got {level!r}")
    return Autonomy(level)


def _environments(top: Mapping[str, Any], where: str) -> dict[str, dict[str, Any]]:
    tables = _section(top, "environments", where) or {}
    for name, table in tables.items():
        if not isinstance(table, dict):
            raise ShipmillError(f"{where}: environments.{name} is not a table")
        source, bake = table.get("from"), table.get("bake_minutes", 0)
        if not (source is None or isinstance(source, str)) or isinstance(bake, bool) or not isinstance(bake, int):
            raise ShipmillError(f"{where}: environments.{name} has a malformed from or bake_minutes")
    return tables


def _incident_label(top: Mapping[str, Any], where: str) -> str:
    table = top.get("operate", {})
    label = table.get("incident_label", INCIDENT) if isinstance(table, dict) else None
    if not isinstance(label, str) or not label:
        raise ShipmillError(f"{where}: [operate] incident_label must be a non-empty string")
    return label


def _fragments(top: Mapping[str, Any]) -> str | None:
    """None too for a value that names no folder relative to the repo's root, so no file is covered by it:
    the safe side"""
    changelog = top.get("changelog")
    folder = changelog.get("fragments") if isinstance(changelog, dict) else None
    if not isinstance(folder, str) or not folder or folder == ".":
        return None
    path = PurePosixPath(folder)
    return None if path.is_absolute() or ".." in path.parts or path.as_posix() != folder else folder
