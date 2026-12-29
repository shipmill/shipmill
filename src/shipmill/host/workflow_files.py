"""The workflow files of a repository, each text by its path, from the working tree or at the head of the
branch releases land on, and the package.json scripts their jobs run"""

import json
from collections.abc import Mapping
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.command_kind import Scripts
from shipmill.domain.release.workflow_file import SUFFIXES, WORKFLOWS_DIR, is_workflow
from shipmill.host import checkout
from shipmill.host.git import REMOTE, Git

_EXPRESSION = "${{"


def in_checkout(root: Path) -> Mapping[str, str]:
    """The working tree's"""
    folder = root / WORKFLOWS_DIR
    if not folder.is_dir():
        return {}
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix in SUFFIXES)
    return {path.relative_to(root).as_posix(): _text(path.read_bytes(), path.relative_to(root)) for path in files}


def at(git: Git, rev: str) -> Mapping[str, str]:
    """Those committed at rev, never the working tree's"""
    listed = git.run_bytes("ls-tree", "-z", "--name-only", rev, "--", f"{WORKFLOWS_DIR}/").split(b"\0")
    paths = sorted(_name(raw, rev) for raw in listed if is_workflow(raw.decode(errors="replace")))
    found = {path: _committed(git, rev, path) for path in paths}
    return {path: text for path, text in found.items() if text is not None}


def at_origin_head(root: Path) -> Mapping[str, str]:
    """Those the default branch has, as the last fetch brought it"""
    return at(Git(root), checkout.ORIGIN_HEAD)


def at_landing_head(git: Git) -> Mapping[str, str]:
    """Those at the head of the branch releases land on, which `landing_config.head_config` reads the
    config at"""
    branch = git.landing_branch()
    git.track(branch)
    return at(git, f"refs/remotes/{REMOTE}/{branch}")


def _name(raw: bytes, rev: str) -> str:
    """A workflow's path as git lists it, which git doesn't hold to UTF-8"""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        shown = raw.decode(errors="replace")
        raise ShipmillError(f"{shown} at {rev} has a name that is not UTF-8 ({exc}), so it can't be read") from None


def _committed(git: Git, rev: str, path: str) -> str | None:
    try:
        return git.show(rev, path)
    except UnicodeDecodeError as exc:
        raise _not_utf8(path, exc) from None


def _text(data: bytes, path: Path) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _not_utf8(path.as_posix(), exc) from None


def _not_utf8(path: str, exc: UnicodeDecodeError) -> ShipmillError:
    return ShipmillError(f"{path} is not UTF-8 ({exc}), so its jobs can't be read")


def package_scripts(root: Path, working_directory: str | None) -> Scripts | None:
    """The `scripts` of the package.json in a step's working directory (the root without one);
    None when there is no such file, or the directory is an expression. A package.json that
    isn't JSON, or whose scripts aren't strings, fails naming it"""
    if working_directory is not None and _EXPRESSION in working_directory:
        return None
    path = (root / working_directory if working_directory else root) / "package.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ShipmillError(f"{path} is not JSON ({exc}), so its scripts can't be read") from None
    if not isinstance(data, dict):
        raise ShipmillError(f"{path} is not a JSON object, so its scripts can't be read")
    scripts = data.get("scripts", {})
    if not isinstance(scripts, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in scripts.items()):
        raise ShipmillError(f"{path}: scripts is not an object of strings")
    return scripts
