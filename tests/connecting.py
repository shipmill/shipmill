"""`shipmill init`, `app-create`, `app-install` and `launchd` run in this process with stand-ins for what they
reach: the exit code, a refusal raised, and the answer printed as text on stdout, or as JSON with `--json`.
Any other command has no stand-ins here"""

import datetime as dt
import plistlib
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill import commands
from shipmill.commands import app__create, app__install, entry, launchd
from shipmill.commands import init as init_command
from shipmill.policy.callers import major_tag
from shipmill.views import View

from .upgrading import with_git

PLACES: dict[str, tuple[Any, Any]] = {
    "app__create": (app__create.run, app__create.Place),
    "app__install": (app__install.run, app__install.Place),
    "launchd": (launchd.run, launchd.Place),
}


GOLDEN = Path(__file__).parent / "golden" / "release.yml"


def golden() -> str:
    """The Release workflow `init` writes, as `tests/golden/release.yml` holds it, on the major tag this
    shipmill pins (S-175-20)"""
    return GOLDEN.read_text(encoding="utf-8").replace("@v0", f"@{major_tag()}")


def main(argv: Sequence[str], *github: Any, **seams: Any) -> int:
    """seams: `init.run`'s own, else fields of the command's `Place`"""
    found = commands.find(argv)
    if found is None or found.module not in ("init", *PLACES):
        raise AssertionError(f"no stand-ins for {argv}")
    shown = found.rest if "--json" in found.rest else (*found.rest, "--text")
    if found.module == "init":
        with_git(Path(shown[shown.index("--repo") + 1]))
        answer = init_command.run(shown, **seams)
    else:
        run, place = PLACES[found.module]
        answer = run(shown, place(**seams))
    return entry.written(" ".join(found.words), answer, shown, sys.stdout, View.of)


@dataclass(frozen=True)
class Wrote:
    """What `init` wrote, by full path"""

    written: tuple[Path, ...]


def _wrote(root: Path, *argv: str, force: bool, today: dt.date | None = None) -> tuple[Path, ...]:
    with_git(root)
    asked = ["--repo", str(root), *argv, *(["--force"] if force else [])]
    day: Callable[[], dt.date] = init_command.today if today is None else lambda: today
    return tuple(root / path for path in init_command.run(asked, day).written)


def init(root: Path, ci: str, force: bool) -> Wrote:
    return Wrote(_wrote(root, "--ci", ci, force=force))


def init_caller(root: Path, ci: str, force: bool, today: dt.date) -> tuple[Path, ...]:
    return _wrote(root, "--caller", "--ci", ci, force=force, today=today)


def init_operate(root: Path, force: bool) -> tuple[Path, ...]:
    return _wrote(root, "--operate", force=force)


def init_downstream(root: Path, force: bool) -> tuple[Path, ...]:
    return _wrote(root, "--downstream", force=force)


def programs(folder: Path) -> str:
    """A PATH folder holding the programs a gate job runs"""
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("claude", "gh", "git", "uvx"):
        (folder / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (folder / name).chmod(0o755)
    return str(folder)


def printed_job(folder: Path, repo: str, *argv: str) -> dict[str, Any]:
    """The plist `launchd <repo> <argv> --print` gives in a checkout of the repo, nothing installed"""
    gate = folder / "gate"
    if not gate.exists():
        gate.mkdir(parents=True)
        with_git(gate)
        origin = f"https://github.com/{repo}.git"
        subprocess.run(["git", "-C", str(gate), "remote", "add", "origin", origin], check=True)
    place = launchd.Place(
        environ={"PATH": programs(folder / "bin")}, home=folder, jobs=no_jobs, skip=lambda folder: False
    )
    found = launchd.run(["--repo", str(gate), repo, *argv, "--print"], place)
    assert isinstance(found, launchd.JobPrinted)
    document: dict[str, Any] = plistlib.loads(found.document.encode())
    return document


def no_jobs() -> Any:
    raise AssertionError("launchd was asked")
