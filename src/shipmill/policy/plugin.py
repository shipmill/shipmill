"""What the gate reports of the install its sessions load (spec 031, D-44): each that lags the latest
release or shadows the user install, one keyed on its linked worktree, its own CLI, and a config whose
`requires` that install doesn't meet, each with its fix. Of them only the
lack of an install holds a session, a headless one (#3739)"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.plugin_install import (
    PRECEDENCE,
    REPORTED,
    GateCli,
    Installed,
    Lag,
    Shadow,
    effective,
    unloaded_fix,
    update_command,
)
from shipmill.domain.gate.watch_plugin import USER_UPDATE
from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.domain.release.version import Version
from shipmill.policy.requires import FILE as CONFIG_FILE
from shipmill.policy.requires import Requires, running


def install_record(install: Installed, fix: str) -> dict[str, object]:
    folder = None if install.folder is None else str(install.folder)
    return {"scope": str(install.scope), "folder": folder, "version": str(install.version), "fix": fix}


@dataclass(frozen=True, slots=True)
class Loaded:
    """Spec 031: the install a session in the gate's checkout would load (None: none applies)
    against the latest release (None when it wasn't read); each install that applies and lags
    it, each install keyed on the gate's linked worktree, which no session loads, the gate's
    CLI when it lags, and the config's requires when the version sessions load doesn't meet
    it, with its fix; or the failure that stopped the read. Of them only the
    lack of an install holds a session, and only a headless one (#3739)"""

    project: Path
    install: Installed | None
    latest: Version | None
    lags: tuple[Lag, ...] = ()
    unloaded: tuple[Installed, ...] = ()
    cli: GateCli | None = None
    bound: Requires | None = None
    bound_fix: str | None = None
    error: str | None = None
    shadowing: tuple[Shadow, ...] = ()

    def none_for(self) -> str | None:
        return str(self.project) if self.install is None and self.error is None else None

    def lines(self) -> list[str]:
        """The tick's lines: a failed read, no install that applies, then each finding with its
        fix; a current user install says nothing"""
        if self.error is not None:
            return [f"plugin check failed, the session starts anyway: {self.error}"]
        lines = []
        if self.install is None:
            lines.append(f"plugin: no {PLUGIN} install applies to {self.project}; the session loads no shipmill skills")
        lines += [shadow.line() for shadow in self.shadowing]
        lines += [lag.line() for lag in self.lags]
        lines += [
            f"plugin: {PLUGIN} {i.version} ({i.where()}) is keyed on the gate's linked worktree, which no session"
            f" loads; {unloaded_fix(i.folder)}"
            for i in self.unloaded
            if i.folder is not None
        ]
        if self.cli is not None and self.latest is not None:
            lines.append(self.cli.line(self.latest))
        if self.bound is not None and self.install is not None:
            lines.append(
                f"plugin: {CONFIG_FILE} requires shipmill {self.bound}, but sessions here load {PLUGIN}"
                f" {self.install.version} ({self.install.where()}), whose shipmill commands refuse the config;"
                f" the session starts; fix: {self.bound_fix}"
            )
        return lines

    def record(self) -> dict[str, object]:
        install = self.install
        return {
            "project": str(self.project),
            "scope": None if install is None else str(install.scope),
            "folder": None if install is None or install.folder is None else str(install.folder),
            "version": None if install is None else str(install.version),
            "latest": None if self.latest is None else str(self.latest),
            "lags": [install_record(lag.install, lag.fix) for lag in self.lags],
            "shadowing": [install_record(s.install, s.fix) for s in self.shadowing],
            "unloaded": [install_record(i, unloaded_fix(i.folder)) for i in self.unloaded if i.folder is not None],
            "cli": None if self.cli is None else {"version": str(self.cli.version), "fix": self.cli.fix},
            "requires": None if self.bound is None else {"bound": str(self.bound), "fix": self.bound_fix},
            "error": self.error,
        }


def requires_fix(bound: Requires, latest: Version) -> str:
    """S-031-19: update the user install when the latest release meets the bound (S-039-2: a
    keyed install sessions load is the shadowing line's), else release one that does; or lower
    the bound"""
    lower = f"or lower requires in {CONFIG_FILE}"
    if bound.met(latest):
        return f"{USER_UPDATE}; {lower}"
    return f"release shipmill {bound.floor[0]}.{bound.floor[1]}.{bound.floor[2]} or later, {lower}"


def judged(
    installs: Sequence[Installed],
    project: Path,
    here: Path,
    latest: Version,
    cli: GateCli | None,
    bound: Requires | None,
) -> Loaded:
    """Spec 031: the install a session of the project would load, and what lags latest. here is the gate's
    checkout, resolved, as Claude Code records it. Two installs at the scope that decides are refused"""
    found = effective(installs, project)
    applies = sorted(
        (i for i in installs if i.scope in REPORTED and (i.folder is None or i.folder == project)),
        key=lambda i: PRECEDENCE.index(i.scope),
    )
    # S-039-7: a keyed install that applies is reported at any version, with plugin-clean's fix;
    # only the user install is updated
    shadowing = tuple(Shadow(i, update_command(i, installs, running())) for i in applies if i.scope.keyed)
    lags = tuple(Lag(i, latest, USER_UPDATE) for i in applies if not i.scope.keyed and i.version < latest)
    unloaded = () if here == project else tuple(i for i in installs if i.folder == here)
    unmet = bound if bound is not None and found is not None and not bound.met(found.version) else None
    fix = None if unmet is None else requires_fix(unmet, latest)
    lagging = cli if cli is not None and cli.owes(latest) else None
    return Loaded(project, found, latest, lags, unloaded, lagging, unmet, fix, shadowing=shadowing)
