"""What `plugin-clean` reads and says (spec 039): the listing of every install, the keyed ones of the
shipmill plugin, what becomes of each, and what a listing after a removal may show"""

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.plugin_install import Scope, unloaded_fix
from shipmill.domain.gate.watch_plugin import USER_INSTALL, USER_UPDATE
from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.domain.release.version import Version

# One entry of `claude plugin list --json`, any plugin and scope, by the fields a removal may not
# change: id, scope, projectPath, version
Identity = tuple[str, str, str | None, str | None]


@dataclass(frozen=True, slots=True)
class KeyedInstall:
    """A project- or local-scope install of the plugin: its scope, the folder it is keyed on as
    the listing names it, and its version"""

    scope: Scope
    folder: Path
    version: str

    @property
    def identity(self) -> Identity:
        return (PLUGIN, str(self.scope), str(self.folder), self.version)


@dataclass(frozen=True, slots=True)
class Listing:
    """`claude plugin list --json`, parsed: every entry's identity, the plugin's keyed
    installs, and its user install's version (None without one)"""

    identities: tuple[Identity, ...]
    keyed: tuple[KeyedInstall, ...]
    user: str | None


@dataclass(frozen=True, slots=True)
class Step:
    """One keyed install and what plugin-clean does with it: remove it (in a folder on disk,
    or in one created for the uninstall when it is missing), or leave it to the person
    (manual: a linked worktree)"""

    install: KeyedInstall
    missing: bool
    manual: bool
    restores: tuple[str, ...] = ()  # the folder's settings files, as they are there now

    def note(self) -> str:
        if self.manual:
            return f"a linked worktree: {unloaded_fix(self.install.folder)}"
        if self.missing:
            return "missing: created for the uninstall, then removed"
        if not self.restores:
            return "restores .claude/ as it was: no settings file there"
        return f"restores {' and '.join(self.restores)}"


def after_line(listing: Listing, latest: Version) -> str | None:
    """S-039-14: the user install's update when it lags the latest release; S-039-9's install
    when the host has none and keyed ones to remove"""
    if listing.user is None:
        if not listing.keyed:
            return None
        return f"first: {USER_INSTALL}; without it, removing these leaves their folders with no install"
    if Version.parse(listing.user) < latest:
        return f"then: {USER_UPDATE}"
    return None


def changes(before: tuple[Identity, ...], target: Identity, after: tuple[Identity, ...]) -> str | None:
    """S-039-11: what the listing after a removal shows beyond the target entry gone: None
    when that is all"""
    expected = Counter(before)
    expected[target] -= 1
    found = Counter(after)
    if found == +expected:
        return None
    said = []
    if found[target] > 0:
        said.append("it is still listed")
    gone = +(expected - found)
    new = +(found - expected)
    if target in new:
        del new[target]
    said += [f"gone: {json.dumps(list(i))}" for i in gone.elements()]
    said += [f"new or changed: {json.dumps(list(i))}" for i in new.elements()]
    return "; ".join(said)


def without(identities: Sequence[Identity], target: Identity) -> tuple[Identity, ...]:
    """The listing's entries with one of target gone"""
    out = list(identities)
    out.remove(target)
    return tuple(out)
