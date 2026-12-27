"""The folders the plugin's keyed installs are on, and one install removed in its own (spec 039): the
uninstall, the folder's settings files written back byte for byte, and the listing checked after it. It
never writes Claude Code's own record of its installs"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.plugin_clean import Identity, KeyedInstall, Listing, Step, changes
from shipmill.domain.gate.plugin_install import Scope
from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.host.plugin import LIST, Runner


def _required(entry: dict[str, object], key: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str):
        raise ShipmillError(f"claude plugin list --json: an entry's {key} is {value!r}: {entry!r}")
    return value


def _optional(entry: dict[str, object], key: str) -> str | None:
    return None if entry.get(key) is None else _required(entry, key)


def parse(text: str) -> Listing:
    """The listing; anything but an array of objects with a string id and scope is refused"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"claude plugin list --json printed no JSON: {exc}") from None
    if not isinstance(data, list):
        raise ShipmillError("claude plugin list --json: expected a JSON array")
    identities: list[Identity] = []
    keyed: list[KeyedInstall] = []
    user = None
    for entry in data:
        if not isinstance(entry, dict):
            raise ShipmillError(f"claude plugin list --json: an entry is {entry!r}, not an object")
        plugin, scope = _required(entry, "id"), _required(entry, "scope")
        where, version = _optional(entry, "projectPath"), _optional(entry, "version")
        identities.append((plugin, scope, where, version))
        if plugin != PLUGIN:
            continue
        if scope not in set(Scope) or version is None:
            raise ShipmillError(f"claude plugin list --json: {PLUGIN} install {entry!r}")
        if Scope(scope).keyed:
            if where is None:
                raise ShipmillError(
                    f"claude plugin list --json: {PLUGIN} {scope} install has no projectPath: {entry!r}"
                )
            keyed.append(KeyedInstall(Scope(scope), Path(where), version))
        elif scope == Scope.USER:
            user = version
    order = sorted(keyed, key=lambda k: (-len(k.folder.parts), str(k.folder), str(k.scope)))
    return Listing(tuple(identities), tuple(order), user)


CLAUDE_DIR = Path(".claude")
SETTINGS = (CLAUDE_DIR / "settings.json", CLAUDE_DIR / "settings.local.json")  # restored byte for byte
# what an uninstall may leave in a folder created for it: the folder is removed only then
CREATED_ALLOWED = frozenset({CLAUDE_DIR.as_posix(), *(s.as_posix() for s in SETTINGS)})
GITDIR = re.compile(r"^gitdir: (?P<path>.+)$")


def linked_worktree(folder: Path) -> bool:
    """Whether the folder is a linked git worktree: its .git is a file naming a gitdir under
    the main checkout's .git/worktrees/. Claude Code resolves a `claude plugin` command run
    there to the main checkout (#417, #485), so no command reaches an install keyed on it"""
    dot = folder / ".git"
    if not dot.is_file():
        return False
    found = GITDIR.match(dot.read_text(encoding="utf-8").strip())
    return found is not None and Path(found.group("path")).parent.name == "worktrees"


def plan(listing: Listing) -> tuple[Step, ...]:
    """What becomes of each keyed install, as its folder is now"""
    steps = []
    for k in listing.keyed:
        missing = not k.folder.exists()
        there = tuple(s.as_posix() for s in SETTINGS if (k.folder / s).is_file())
        steps.append(Step(k, missing, not missing and linked_worktree(k.folder), there))
    return tuple(steps)


def missing_chain(folder: Path) -> list[Path]:
    """The folder and each missing parent, outermost first: what a removal creates"""
    chain = []
    at = folder
    while not at.exists():
        chain.append(at)
        if at.parent == at:
            break
        at = at.parent
    return list(reversed(chain))


def saved(folder: Path) -> dict[Path, bytes | None]:
    """The bytes of each settings file in the folder, None for one that is absent"""
    return {s: (folder / s).read_bytes() if (folder / s).is_file() else None for s in SETTINGS}


def restore(folder: Path, before: dict[Path, bytes | None], had_dir: bool) -> None:
    """Each settings file written back byte for byte, one the uninstall created deleted, and a
    .claude/ it created removed when that leaves it empty"""
    for name, data in before.items():
        path = folder / name
        if data is not None:
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
        elif path.exists():
            path.unlink()
    claude = folder / CLAUDE_DIR
    if not had_dir and claude.is_dir() and not any(claude.iterdir()):
        claude.rmdir()


def remove_created(created: list[Path]) -> Path | None:
    """S-039-12: every folder created for an uninstall removed again, provided the target holds
    nothing but .claude/ and its settings files and each parent nothing but the folder below
    it; the first folder that holds more is left and returned"""
    target = created[-1]
    for path in sorted(target.rglob("*"), reverse=True):
        name = path.relative_to(target).as_posix()
        kind_ok = path.is_dir() if name == CLAUDE_DIR.as_posix() else path.is_file() and not path.is_symlink()
        if name not in CREATED_ALLOWED or not kind_ok:
            return target
    for settings in SETTINGS:
        (target / settings).unlink(missing_ok=True)
    if (target / CLAUDE_DIR).is_dir():
        (target / CLAUDE_DIR).rmdir()
    for folder in reversed(created):
        if any(folder.iterdir()):
            return folder
        folder.rmdir()
    return None


def remove(step: Step, before: tuple[Identity, ...], run: Runner) -> Path | None:
    """S-039-10 to S-039-12: one keyed install removed in its folder, the folder's settings
    files restored, then the listing checked; a missing folder is created for it and removed
    again. A failed uninstall or an unexpected listing stops the run (exit 2) once the folder
    is restored. What it returns is a created folder that held more than the uninstall wrote, left there"""
    folder = step.install.folder
    created = missing_chain(folder)
    if created:
        folder.mkdir(parents=True)
    had_dir = (folder / CLAUDE_DIR).is_dir()
    kept = saved(folder)
    uninstall = ["claude", "plugin", "uninstall", PLUGIN, "--scope", str(step.install.scope)]
    try:
        run(uninstall, folder)
    except ShipmillError as exc:
        _undo(created, folder, kept, had_dir)
        raise ShipmillError(f"{' '.join(uninstall)} in {folder}: {exc}") from None
    if not created:
        restore(folder, kept, had_dir)
    try:
        after = parse(run(LIST, folder)).identities
    finally:  # a failed read still removes the folders created for the uninstall
        left = remove_created(created) if created else None
    changed = changes(before, step.install.identity, after)
    if changed is not None:
        named = "" if left is None else f"; {left} was created for the uninstall and holds more, left"
        raise ShipmillError(
            f"after {' '.join(uninstall)} in {folder}, claude plugin list --json changed beyond that entry:"
            f" {changed}; stopped, no further uninstall{named}"
        )
    return left


def _undo(created: list[Path], folder: Path, kept: dict[Path, bytes | None], had_dir: bool) -> None:
    if created:
        remove_created(created)
    else:
        restore(folder, kept, had_dir)


def on_path(run: Runner) -> Runner:
    """run, with a program that isn't on PATH (claude, or gh for the latest release) a failed
    command, exit 2, rather than a traceback"""

    def found(cmd: list[str], cwd: Path) -> str:
        try:
            return run(cmd, cwd)
        except FileNotFoundError:
            raise ShipmillError(f"{cmd[0]} is not on PATH; plugin-clean runs {' '.join(cmd[:3])}") from None

    return found


@dataclass(frozen=True, slots=True)
class HostInstalls:
    """This host's installs, `ops.plugin__clean.Installs`: `claude plugin` run through run, a removal in the
    install's own folder and a listing in cwd"""

    run: Runner
    cwd: Path

    def listed(self) -> Listing:
        return parse(on_path(self.run)(LIST, self.cwd))

    def steps(self, listing: Listing) -> tuple[Step, ...]:
        return plan(listing)

    def remove(self, step: Step, before: tuple[Identity, ...]) -> Path | None:
        return remove(step, before, on_path(self.run))
