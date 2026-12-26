"""Spec 169 slice 19 (S-169-30): what the watch reads of a checkout's folders and files: the project Claude
Code keys an install on, a repository's worktrees, the gate's checkout and its state folder, and the
workflow files. Lifted from `state/watch.py`. git runs with the environment
the caller gives (`environ`), the place's in a read of another repo.
"""

import shlex
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_host import GATE_CHECKOUT, GATES
from shipmill.domain.gate.watch_questions import DIRECTION
from shipmill.domain.grammar import CALLS_RELEASE, GIT_ABSENT, OPERATE_USES, PROJECT_NAME, PROJECT_TABLE, SCHEDULE_KEY

type Environ = Mapping[str, str]

SPECS_FOLDER = "docs/specs"  # the spec reader's folder, read at origin/<branch>
SYMLINK_MODE = 0o120000  # a tree entry's git mode for a symlink, whose blob text is its target, not the file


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


def watched(root: Path) -> tuple[str, ...]:
    """The workflows whose runs the change check reads, by file name: the release workflow, as
    watch_state.py's bot_workflow finds it, and each workflow that calls operate.yml"""
    workflows = root / ".github" / "workflows"
    if not workflows.is_dir():
        return ()
    found = []
    caller = workflows / "release.yml"
    if caller.is_file() and CALLS_RELEASE.search(caller.read_text(encoding="utf-8")):
        found.append(caller.name)
    elif (workflows / "release-bot.yml").is_file():
        found.append("release-bot.yml")
    for path in sorted([*workflows.glob("*.yml"), *workflows.glob("*.yaml")]):
        if OPERATE_USES.search(path.read_text(encoding="utf-8")):
            found.append(path.name)
    return tuple(found)


def package_name(repo_dir: Path) -> str | None:
    pyproject = repo_dir / "pyproject.toml"
    if not pyproject.is_file():
        return None
    project = PROJECT_TABLE.search(pyproject.read_text())
    name = PROJECT_NAME.search(project.group(1)) if project else None
    return name.group(1) if name else None


# -- the direction and the specs at the landing branch ----------------------------------------


def direction_present(repo_dir: Path, branch: str, environ: Environ) -> bool:
    """Whether origin/<branch> holds docs/product.md: `git cat-file -e`, whose exit 128 with
    git's "path ... does not exist in" (or "exists on disk, but not in") says it is absent.
    Any other failure, such as a ref git can't resolve, stops the watch"""
    cmd = ["git", "cat-file", "-e", f"origin/{branch}:{DIRECTION.as_posix()}"]
    env = {**environ, "LC_ALL": "C"}  # git's message in English
    proc = subprocess.run(cmd, cwd=repo_dir, capture_output=True, text=True, check=False, env=env)
    if proc.returncode == 0:
        return True
    if proc.returncode == 128 and GIT_ABSENT.match(proc.stderr.strip()):
        return False
    raise WatchRefused(f"{' '.join(cmd)}: exit {proc.returncode}: {proc.stderr.strip()}")


def git_bytes(cmd: list[str], repo_dir: Path, environ: Environ, stdin: bytes = b"") -> bytes:
    """A git command's output as bytes; a failed one stops the watch"""
    proc = subprocess.run(cmd, cwd=repo_dir, input=stdin, capture_output=True, check=False, env=dict(environ))
    if proc.returncode != 0:
        said = proc.stderr.decode("utf-8", errors="replace").strip()
        raise WatchRefused(f"{shlex.join(cmd)}: {said}")
    return proc.stdout


def branch_specs(repo_dir: Path, branch: str, environ: Environ, named: Callable[[str], bool]) -> list[tuple[str, str]]:
    """Each spec at origin/<branch>, the fetched branch and never the working tree, with its
    text: the plain files of docs/specs/ whose name is a spec's (named), in one git ls-tree and one git
    cat-file --batch. No folder, no spec; a ref git can't resolve, or any other git failure, stops the
    watch"""
    listed = git_bytes(["git", "ls-tree", "-z", f"origin/{branch}", "--", f"{SPECS_FOLDER}/"], repo_dir, environ)
    blobs: list[tuple[str, str]] = []
    for entry in listed.decode("utf-8").split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        mode, kind, sha = meta.split(" ")
        if kind == "blob" and int(mode, 8) != SYMLINK_MODE and named(path.rpartition("/")[2]):
            blobs.append((path, sha))
    if not blobs:
        return []
    asked = "".join(f"{sha}\n" for _, sha in blobs).encode()
    out = git_bytes(["git", "cat-file", "--batch"], repo_dir, environ, asked)
    found: list[tuple[str, str]] = []
    at = 0
    for path, sha in blobs:
        end = out.index(b"\n", at)
        header = out[at:end].decode("utf-8").split(" ")
        if len(header) != 3 or header[0] != sha or header[1] != "blob":
            raise WatchRefused(f"git cat-file --batch printed {out[at:end][:200]!r} for {path}")
        size = int(header[2])
        found.append((path, out[end + 1 : end + 1 + size].decode("utf-8")))
        at = end + 1 + size + 1  # the blob ends with a newline of git's own
    return found


def adding_commit(repo_dir: Path, branch: str, path: str, environ: Environ) -> str | None:
    """The newest commit of origin/<branch> that added path, None when none did. A shallow
    clone is refused: its boundary commit reads as adding every file, so the pull request read would be
    the wrong one"""
    asked = ["git", "rev-parse", "--is-shallow-repository"]
    if git_bytes(asked, repo_dir, environ).decode("utf-8").strip() == "true":
        raise WatchRefused(
            f"{repo_dir} is a shallow clone, so the pull request that added {path} can't be"
            f" read: run `git -C {repo_dir} fetch --unshallow origin` first (spec 053)"
        )
    cmd = ["git", "log", "-n", "1", "--diff-filter=A", "--format=%H", f"origin/{branch}", "--", path]
    return git_bytes(cmd, repo_dir, environ).decode("utf-8").strip() or None
