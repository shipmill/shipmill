"""The shipmill plugin's installs on this host, as `claude plugin list --json` names them (specs 031 and
039), and the gate's re-exec on the version its sessions load (D-164, #2497). shipmill never changes an
install here (S-031-22)"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import SWITCH_FLOOR, Switch
from shipmill.domain.gate.plugin_install import GateCli, Installed, Scope, effective
from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.domain.release.version import Version
from shipmill.policy.requires import Requires

LIST = ["claude", "plugin", "list", "--json"]
Runner = Callable[[list[str], Path], str]  # (command, cwd) -> its stdout; ShipmillError when it fails


def listed_installs(text: str) -> list[Installed]:
    """Every install of the plugin from `claude plugin list --json`, at any scope, each keyed
    install's folder resolved. Anything but the documented shape is refused"""
    try:
        entries = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"claude plugin list --json printed no JSON: {exc}") from None
    if not isinstance(entries, list):
        raise ShipmillError("claude plugin list --json: expected a JSON array")
    found = []
    for e in entries:
        if not isinstance(e, dict):
            raise ShipmillError(f"claude plugin list --json: an install is {e!r}, not an object")
        if e.get("id") != PLUGIN:
            continue
        scope, version = e.get("scope"), e.get("version")
        if not isinstance(scope, str) or scope not in set(Scope) or not isinstance(version, str):
            raise ShipmillError(f"claude plugin list --json: {PLUGIN} install {e!r}")
        where = e.get("projectPath")
        folder = None
        if Scope(scope).keyed:
            if not isinstance(where, str):
                raise ShipmillError(f"claude plugin list --json: {PLUGIN} {scope} install has no projectPath: {e!r}")
            folder = Path(where).resolve()
        files = e.get("installPath")
        if files is not None and not isinstance(files, str):
            raise ShipmillError(f"claude plugin list --json: {PLUGIN} {scope} install's installPath is {files!r}")
        found.append(Installed(Scope(scope), folder, Version.parse(version), None if files is None else Path(files)))
    return found


def session_project(checkout: Path, common_dir: str) -> Path:
    """The project Claude Code loads a session in the checkout as: a linked worktree's main
    checkout, given `git rev-parse --path-format=absolute --git-common-dir`; the checkout itself
    otherwise (a main checkout's common dir is its own .git)"""
    common = Path(common_dir.strip())
    return common.parent.resolve() if common.name == ".git" else checkout.resolve()


@dataclass(frozen=True, slots=True)
class PluginHost:
    """What the gate reads the plugin with: the commands (`claude plugin`, the marketplace's `gh
    api` read), its own CLI, and the config's requires; home, the folder Claude Code keeps its
    cache under, where an install the listing names no installPath for has its files (#2219).
    No launch reads PyPI (D-164, #2497)"""

    run: Runner
    cli: GateCli
    bound: Callable[[], Requires | None]
    home: Path = field(default_factory=Path.home)


# The environment marker of a re-executed gate: the version it re-executed from. A gate that
# starts with it set never re-executes again, so a release that reads another plugin version
# can't loop
SWITCHED = "SHIPMILL_GATE_SWITCHED"
Exec = Callable[[list[str], dict[str, str]], None]  # replaces the process with argv and env; never returns


def plugin_version(checkout: Path, project: Path, run: Runner) -> Version | None:
    """The version of the install a session in the checkout (Claude Code's project `project`)
    loads, read with `claude plugin list --json` alone: no GitHub read; None when none applies.
    A failed read raises ShipmillError"""
    found = effective(listed_installs(run(LIST, checkout)), project)
    return None if found is None else found.version


def switch(
    argv: list[str],
    env: dict[str, str],
    source: Version,
    target: Callable[[], Version | None],
    probe: Callable[[list[str]], str],
    execute: Exec,
) -> Switch | None:
    """#2497: run the gate on the plugin's version. A gate started with SWITCHED set came from
    that version and reads as switched, never re-executing again. Otherwise, when the version a
    session in the checkout loads (target; None, or a ShipmillError reading it, keeps the gate as
    it is, the tick reporting the read as before) differs from source, the running one, it asks
    `uvx shipmill==<target> --version` first, so a release uvx can't install (the index
    unreachable, a version it won't resolve) is reported and the tick runs on source; then it
    replaces the process with `uvx shipmill==<target>` and argv, with SWITCHED naming source.
    A target below SWITCH_FLOOR gets no probe and no re-exec: the tick runs on source and says
    why. probe runs a command and returns its stdout, raising ShipmillError when it fails"""
    came = env.get(SWITCHED)
    if came is not None:
        try:
            return Switch(Version.parse(came), source)
        except ShipmillError as exc:
            raise ShipmillError(f"{SWITCHED}={came!r} names no version: {exc}") from None
    try:
        wanted = target()
    except ShipmillError, OSError:  # the plugin read reports it, as a failed plugin read does today
        return None
    if wanted is None or wanted == source:
        return None
    if wanted < SWITCH_FLOOR:
        return Switch(
            source,
            wanted,
            f"{wanted} is below {SWITCH_FLOOR}, the first release that reads tick.json leniently,"
            " so it could refuse the tick.json this one writes",
        )
    pinned = f"shipmill=={wanted}"
    try:
        said = probe(["uvx", pinned, "--version"]).strip()
    except (ShipmillError, OSError) as exc:
        return Switch(source, wanted, str(exc).splitlines()[0] if str(exc) else type(exc).__name__)
    if said != f"shipmill {wanted}":
        return Switch(source, wanted, f"uvx {pinned} --version printed {said[:200]!r}, not shipmill {wanted}")
    try:
        execute(["uvx", pinned, *argv], {**env, SWITCHED: str(source)})
    except OSError as exc:
        return Switch(source, wanted, f"exec uvx {pinned}: {exc}")
    raise ShipmillError(f"the re-exec as uvx {pinned} returned")  # execute never returns
