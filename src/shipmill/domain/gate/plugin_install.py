"""The installs of the shipmill plugin on a host and which one a session loads (specs 031 and 039, D-35,
D-44), with the fix of each that lags or shadows, the gate's own CLI, and what PyPI answers for a release.
`host.plugin` reads the installs, `forge.plugin_release` the latest release"""

import enum
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_plugin import USER_INSTALL, USER_UPDATE
from shipmill.domain.gate.watch_release import PLUGIN, SHIPMILL_REPO
from shipmill.domain.release.version import Version

# where Claude Code keeps each version of the plugin's files, under the home folder (docs/install.md)
CACHE = Path(".claude") / "plugins" / "cache" / "shipmill" / "shipmill"
# Claude Code's record of every install, which shipmill reads through `claude plugin list` and
# never writes (spec 031): an install keyed on a linked worktree is removed there by hand
INSTALLED = "~/.claude/plugins/installed_plugins.json"
PYPI_PROJECT = "https://pypi.org/pypi/{name}/{version}/json"  # a release's JSON on PyPI, 404 until it is uploaded
PYPI = PYPI_PROJECT.replace("{name}", "shipmill")


class Scope(enum.StrEnum):
    """The scopes `claude plugin list --json` gives a marketplace install"""

    LOCAL = "local"
    PROJECT = "project"
    USER = "user"
    MANAGED = "managed"

    @property
    def keyed(self) -> bool:
        """Claude Code keys a local or project install on a folder, its projectPath"""
        return self in (Scope.LOCAL, Scope.PROJECT)


# The install a session loads (D-35): the one at the most specific scope the plugin is
# installed at for the session's project, local, then project, then user, then managed. This
# is the order Claude Code's plugin docs give for `claude plugin update` without --scope
# ("the most specific scope it's installed at for your current project"), and the order its
# settings precedence gives enabledPlugins (local over project over user). A session's project
# is its folder, except in a linked git worktree, where it is the worktree's main checkout:
# `claude plugin details` in the gate's linked worktree showed the main checkout's install
# (#198), and a local-scope update run there changed the main checkout's install, not the
# one keyed on the worktree (#417). So an install keyed on a linked worktree's
# own folder is never the one its sessions load, and an install keyed on an enclosing folder
# that isn't the main checkout doesn't apply either.
PRECEDENCE = (Scope.LOCAL, Scope.PROJECT, Scope.USER, Scope.MANAGED)


@dataclass(frozen=True, slots=True)
class Installed:
    """One install of the plugin: its scope, the folder it is keyed on (None at user and
    managed scope), its version, and the folder its files are in when the listing names it
    (installPath; None when it doesn't)"""

    scope: Scope
    folder: Path | None
    version: Version
    path: Path | None = None

    def files(self, home: Path) -> Path:
        """The folder holding the install's files, whose hooks/ a session runs: the listing's
        installPath, else Claude Code's cache folder for its version under home"""
        if self.path is not None:
            return self.path
        return home / CACHE / str(self.version)

    def where(self) -> str:
        return f"{self.scope} scope" if self.folder is None else f"{self.scope} scope, keyed on {self.folder}"


def effective(installs: Sequence[Installed], project: Path) -> Installed | None:
    """The install a session in the project loads, by PRECEDENCE; None when none applies. Two
    installs at the scope that decides are refused, never guessed between"""
    for scope in PRECEDENCE:
        found = [i for i in installs if i.scope is scope and (i.folder is None or i.folder == project)]
        if len(found) > 1:
            raise ShipmillError(f"claude plugin list --json lists {PLUGIN} twice at {scope} scope for {project}")
        if found:
            return found[0]
    return None


def clean_command(version: Version | str) -> str:
    """S-039-4: the fix for the project- and local-scope installs, the dry run of plugin-clean,
    pinned to a shipmill that has the command (spec 031)"""
    return f"uvx shipmill=={version} plugin-clean"


def shadow_fix(installs: Sequence[Installed], version: Version | str) -> str:
    """S-039-4, S-039-5: plugin-clean's dry run; on a host with no user install, that install
    first, since removing the keyed ones would leave their folders with none"""
    clean = clean_command(version)
    if any(i.scope is Scope.USER for i in installs):
        return clean
    return f"{USER_INSTALL} && {clean}"


def update_command(install: Installed, installs: Sequence[Installed], version: Version) -> str:
    """The fix for one install (spec 039): the user install's single update, with no folder
    (github-ship-watch's plugin_fix gives the same); a project- or local-scope install is
    removed with plugin-clean, pinned to version, the running shipmill, rather than updated in its folder"""
    if install.folder is None:
        return USER_UPDATE
    return shadow_fix(installs, version)


REPORTED = (Scope.LOCAL, Scope.PROJECT, Scope.USER)  # the scopes a person updates an install at


def unloaded_fix(folder: Path) -> str:
    """S-031-16: the fix for an install keyed on a linked worktree: no `claude plugin` command
    run there reaches it, and shipmill never edits Claude Code's file"""
    return f'delete the entry with "projectPath": "{folder}" under "{PLUGIN}" in {INSTALLED}'


@dataclass(frozen=True, slots=True)
class Lag:
    """S-031-13: an install that applies to the gate's checkout, older than the latest release,
    with the command that updates it"""

    install: Installed
    latest: Version
    fix: str

    def line(self) -> str:
        return (
            f"plugin: {PLUGIN} {self.install.version} ({self.install.where()}) lags the latest release"
            f" {self.latest}; the session starts; update it: {self.fix}"
        )


@dataclass(frozen=True, slots=True)
class Shadow:
    """S-039-7: a project- or local-scope install that applies to the gate's checkout, at any
    version: it shadows the user install there, and plugin-clean removes it"""

    install: Installed
    fix: str

    def line(self) -> str:
        return (
            f"plugin: {PLUGIN} {self.install.version} ({self.install.where()}) is a {self.install.scope}-scope"
            f" install, which shadows the user install in its folder; the session starts; fix: {self.fix}"
        )


@dataclass(frozen=True, slots=True)
class GateCli:
    """S-031-17: the gate's own shipmill and how to bring it to the latest release. floating
    is the source of a launchd job on the floating `@v0` git tag, which never lags but is a
    git tag, not the release PyPI serves (#597; when it moves depends on the repo's
    after_publish, D-50); None for any other install"""

    version: Version
    fix: str
    floating: str | None = None

    def lags(self, latest: Version) -> bool:
        return self.version < latest

    def owes(self, latest: Version) -> bool:
        """Whether doctor, status, and the tick report it: a CLI that lags, or a job on @v0"""
        return self.lags(latest) or self.floating is not None

    def line(self, latest: Version) -> str:
        if self.floating is not None and not self.lags(latest):
            return (
                f"the gate's launchd job runs shipmill from {self.floating}, a git tag rather than the release"
                f" PyPI serves; move it to shipmill@latest: {self.fix}"
            )
        return f"the gate's CLI, shipmill {self.version}, lags the latest release {latest}: {self.fix}"


@dataclass(frozen=True, slots=True)
class PyPI:
    """S-031-24: PyPI's answer for the version sessions load: its HTTP status, or why none came"""

    version: Version
    status: int | None
    error: str | None = None

    @property
    def url(self) -> str:
        return PYPI.format(version=self.version)

    @property
    def waits(self) -> bool:
        """404: the release's tag moved before publish uploaded it, so its pinned CLI can't run yet"""
        return self.status == 404

    def lines(self) -> list[str]:
        if self.status == 200 or self.waits:
            return []
        if self.status is None:
            return [f"plugin {self.version}: PyPI didn't answer ({self.error}); the session starts anyway"]
        return [f"plugin {self.version}: PyPI answered {self.status} for {self.url}; the session starts anyway"]


def publish_fix(version: Version) -> str:
    """#569: the fix for a version PyPI doesn't serve: its publish run, else a new one"""
    tag = f"v{version}"
    return (
        f"check the publish.yml run for {tag}: gh run list --repo {SHIPMILL_REPO} --workflow publish.yml;"
        f" if none passed, publish it: gh workflow run publish.yml --repo {SHIPMILL_REPO} -f tag={tag}"
    )
