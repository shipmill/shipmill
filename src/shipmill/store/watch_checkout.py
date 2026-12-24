"""Spec 169 slice 19 (S-169-30): what the watch reads of a checkout's folders and files: the project Claude
Code keys an install on, a repository's worktrees, the gate's checkout and its state folder, and the
workflow files. Lifted from `state/watch.py`, which imports each name back. git runs with the environment
the caller gives (`environ`), the place's in a read of another repo.
"""

import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_host import GATE_CHECKOUT, GATES
from shipmill.domain.grammar import CALLS_RELEASE, OPERATE_USES, PROJECT_NAME, PROJECT_TABLE, SCHEDULE_KEY

type Environ = Mapping[str, str]


def main_checkout(folder: Path, common_dir: str) -> Path:
    """The project Claude Code keys a folder's local and project installs on: a linked git
    worktree's main checkout, given `git rev-parse --git-common-dir` (#198); the folder itself
    otherwise"""
    common = Path(common_dir.strip())
    return common.parent if common.name == ".git" else folder


def project_folder(folder: Path, environ: Environ) -> Path:
    """main_checkout() of a folder on disk; a missing folder, or one outside git, is its own"""
    if not folder.is_dir():
        return folder
    cmd = ["git", "-C", str(folder), "rev-parse", "--path-format=absolute", "--git-common-dir"]
    # LC_ALL=C: the "not a git repository" check reads git's message, which a localized git translates
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env={**environ, "LC_ALL": "C"})
    if proc.returncode != 0 and "not a git repository" in proc.stderr:
        return folder
    if proc.returncode != 0:
        raise WatchRefused(f"git rev-parse in {folder}: {proc.stderr.strip()}")
    return main_checkout(folder, proc.stdout)


def gate_home(repo: str, home: Path) -> Path:
    """The gate's checkout for owner/name where shipmill-setup puts it (#1156)"""
    owner, _, name = repo.partition("/")
    return home / GATES / owner / name


def plugin_folders(
    repo_dir: Path, workdir: Path | None, outside: Path | None, environ: Environ
) -> tuple[list[Path], list[Path]]:
    """The projects Claude Code loads for the checkout and the gate's working directory, and
    the gate's checkouts, keyed apart from them (#233): the conventional tmp/shipmill-gate,
    outside (gate_home, #1156) when it is a folder, the working directory, and the checkout
    itself when either is a linked worktree. A conventional checkout that is a clone of its
    own is a project too, whose installs its sessions load"""
    main = project_folder(repo_dir, environ)
    folders, gates = [main], [main / GATE_CHECKOUT]
    if outside is not None and outside.is_dir():
        gates.append(outside)
    for conventional in gates:
        if conventional.is_dir() and project_folder(conventional, environ) == conventional:  # a clone of its own
            folders.append(conventional)
    for folder in [repo_dir] if workdir is None else [repo_dir, workdir]:
        project = project_folder(folder, environ)
        if project not in folders:
            folders.append(project)
        if folder != project and folder not in gates:
            gates.append(folder)
    return folders, gates


def repo_worktrees(folder: Path, environ: Environ) -> list[Path]:
    """The checkouts of folder's repository, as `git worktree list --porcelain` lists them: its
    main checkout and each linked worktree, one gone from disk included until git prunes it;
    none for a missing folder or one outside git"""
    if not folder.is_dir():
        return []
    cmd = ["git", "-C", str(folder), "worktree", "list", "--porcelain"]
    # LC_ALL=C: the "not a git repository" check reads git's message, which a localized git translates
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env={**environ, "LC_ALL": "C"})
    if proc.returncode != 0 and "not a git repository" in proc.stderr:
        return []
    if proc.returncode != 0:
        raise WatchRefused(f"git worktree list in {folder}: {proc.stderr.strip()}")
    return [Path(line[len("worktree ") :]) for line in proc.stdout.splitlines() if line.startswith("worktree ")]


def repo_folders(folders: Sequence[Path], gates: Sequence[Path], environ: Environ) -> list[Path]:
    """#764: the folders a repo's report counts keyed installs on: plugin_folders' projects and
    gate checkouts, and every checkout of their repositories (the main checkout's linked
    worktrees among them), symlinks resolved"""
    found: list[Path] = []
    for folder in [*folders, *gates, *(t for f in folders for t in repo_worktrees(f, environ))]:
        resolved = folder.resolve()
        if resolved not in found:
            found.append(resolved)
    return found


def gate_folder(repo_dir: Path, workdir: str | None, outside: Path | None, environ: Environ) -> Path:
    """The folder the gate starts its sessions in: launchd's working directory, else outside
    (gate_home, where shipmill-setup puts it since #1156) when it exists, else the
    tmp/shipmill-gate beside the main checkout of a gate set up before it when that exists,
    else the checkout"""
    if workdir is not None:
        return Path(workdir)
    if outside is not None and outside.is_dir():
        return outside
    beside = project_folder(repo_dir, environ) / GATE_CHECKOUT
    return beside if beside.is_dir() else repo_dir


def gate_state(folder: Path, environ: Environ) -> Path | None:
    """The gate's state directory for its folder, `<git rev-parse --git-common-dir>/shipmill`
    as shipmill's gate.state_dir reads it; None for a missing folder or one outside git, where
    no gate keeps one"""
    if not folder.is_dir():
        return None
    cmd = ["git", "-C", str(folder), "rev-parse", "--path-format=absolute", "--git-common-dir"]
    # LC_ALL=C: the "not a git repository" check reads git's message, which a localized git translates
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env={**environ, "LC_ALL": "C"})
    if proc.returncode != 0 and "not a git repository" in proc.stderr:
        return None
    if proc.returncode != 0:
        raise WatchRefused(f"git rev-parse in {folder}: {proc.stderr.strip()}")
    return Path(proc.stdout.strip()) / "shipmill"


# -- the workflow files and the package ------------------------------------------------------


def called_bot(repo_dir: Path, policy: Path, off: Callable[[], bool]) -> tuple[str, bool] | None:
    """bot_workflow's answer for a repo with a config, whose mode is read, with off, only when no
    release workflow is there"""
    workflows = repo_dir / ".github" / "workflows"
    caller = workflows / "release.yml"
    if caller.is_file() and CALLS_RELEASE.search(caller.read_text()):
        return "release.yml", True
    if (workflows / "release-bot.yml").is_file():
        return "release-bot.yml", False
    if off():
        return None
    raise WatchRefused(f"{policy} exists but neither release.yml nor release-bot.yml calls a bot")


def operate_caller(repo_dir: Path) -> tuple[str, bool] | None:
    """The workflow that calls shipmill's operate.yml and whether it runs on a schedule, or None"""
    workflows = repo_dir / ".github" / "workflows"
    if not workflows.is_dir():
        return None
    for path in sorted([*workflows.glob("*.yml"), *workflows.glob("*.yaml")]):
        text = path.read_text()
        if OPERATE_USES.search(text):
            return path.name, SCHEDULE_KEY.search(text) is not None
    return None


def package_name(repo_dir: Path) -> str | None:
    pyproject = repo_dir / "pyproject.toml"
    if not pyproject.is_file():
        return None
    project = PROJECT_TABLE.search(pyproject.read_text())
    name = PROJECT_NAME.search(project.group(1)) if project else None
    return name.group(1) if name else None
