"""The code a spec is held against (spec 099): a commit's files read through git, never the working tree, and
the spec's own copy there"""

import subprocess
from collections.abc import Mapping, Sequence
from functools import cached_property
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import decision_log, spec_format, spec_names
from shipmill.domain.gate.decision_log import Superseded
from shipmill.domain.gate.spec_format import Spec
from shipmill.host.decision_file import DecisionFile
from shipmill.host.git import Git
from shipmill.host.spec_folder import read_text
from shipmill.policy import table

PYPROJECT = "pyproject.toml"


class CommitCode:
    """The files of the commit a ref names, in the checkout at root: `spec_names.Code`"""

    def __init__(self, root: Path, base: str) -> None:
        self._root = root
        self._git = Git(root)
        self.base = base
        self.commit = commit_of(self._git, base)

    @cached_property
    def modes(self) -> Mapping[str, str]:
        listed = self._git.run("ls-tree", "-r", "--full-tree", "-z", self.commit).split("\0")
        entries = (entry.split("\t", 1) for entry in listed if entry)
        return {path: meta.split()[0] for meta, path in entries}

    @cached_property
    def scripts(self) -> Mapping[str, str]:
        text = self.text(PYPROJECT)
        if text is None:
            return {}
        project = table.raw(text, f"{PYPROJECT} at {self.base}").get("project", {})
        return {str(name): str(entry) for name, entry in project.get("scripts", {}).items()}

    def text(self, path: str) -> str | None:
        if path not in self.modes:
            return None
        try:
            return self._git.run("show", f"{self.commit}:{path}")
        except UnicodeDecodeError as exc:
            raise ShipmillError(f"{path} at {self.base} is not UTF-8 text: {exc}") from None

    def holding(self, literals: Sequence[str], sources: Sequence[str]) -> tuple[str, ...]:
        top = [f":(top,literal){source}" for source in sources]  # from the top, as ls-tree --full-tree lists them
        words = [word for literal in literals for word in ("-e", literal)]
        done = subprocess.run(
            ["git", "-C", str(self._root), "grep", "-l", "-z", "--full-name", "-F", *words, self.commit, "--", *top],
            capture_output=True,
            check=False,
        )
        if done.returncode not in (0, 1):
            said = done.stderr.decode(errors="replace").strip() or f"exit {done.returncode}"
            raise ShipmillError(f"git grep at {self.base}: {said}")
        names = done.stdout.decode(errors="replace").split("\0")
        return tuple(name.removeprefix(f"{self.commit}:") for name in names if name)


def commit_of(git: Git, ref: str) -> str:
    """The commit a ref names"""
    if not ref or ref.startswith("-") or not git.ok("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"):
        raise ShipmillError(f"unknown commit {ref!r}")
    return git.sha(ref)


def repo_path(root: Path, path: Path) -> str | None:
    """A path relative to the top of the repo the checkout at root is in; None outside it"""
    top = Path(Git(root).run("rev-parse", "--show-toplevel").strip()).resolve()
    found = (root / path).resolve()
    return found.relative_to(top).as_posix() if found.is_relative_to(top) else None


def approved_text(root: Path, path: Path, base: str) -> str:
    """The spec's text as merged at base; one base lacks, or a working copy that differs from it, is
    refused (#2343)"""
    rel = repo_path(root, path)
    if rel is None:
        raise ShipmillError(f"{path.as_posix()} is outside the git repository; split reads the spec at {base}")
    text = CommitCode(root, base).text(rel)
    if text is None:
        raise ShipmillError(f"{rel} is not at {base}; only a spec merged there is split")
    if read_text(root / path, path) != text:
        raise ShipmillError(
            f"{rel} differs from its copy at {base}; split reads the approved text there, "
            "so revert the working copy's edits or land them through a pull request first"
        )
    return text


def log_states(root: Path, given: Path | None) -> tuple[str, Mapping[int, Superseded | None]] | None:
    """The working tree's decisions log, so a D-n a spec's pull request adds counts: its path and what
    superseded each; None without a log"""
    log = DecisionFile.found(root, given)
    return None if log is None else (log.path.as_posix(), decision_log.states(log.text()))


def contradictions(
    root: Path, path: Path, base: str, decisions: Path | None = None, *, new_only: bool = False, text: str | None = None
) -> tuple[spec_names.Finding, ...]:
    """What the spec names that base's code or the decisions log lacks, by line. With new_only, only what its
    copy at base doesn't also yield (S-099-14); text is the spec's in place of the file's"""
    if not (root / path).is_file():
        raise ShipmillError(f"no spec file {path.as_posix()}")
    spec = _parsed(path, read_text(root / path, path) if text is None else text, "")
    code = CommitCode(root, base)
    rel = repo_path(root, path)
    landed = code.text(rel) if new_only and rel is not None else None
    carried = None if landed is None else _parsed(path, landed, f" at {base}")
    return spec_names.contradictions(spec, rel, spec_names.Names(code), log_states(root, decisions), carried)


def _parsed(path: Path, text: str, where: str) -> Spec:
    spec, problems = spec_format.parse(path, text)
    if spec is None:
        raise ShipmillError(f"{problems[0]}{where}")
    return spec
