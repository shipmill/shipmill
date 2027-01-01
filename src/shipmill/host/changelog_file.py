"""A changelog in a checkout, as the CHANGELOG guard reads it: its lines, what changed in it and in the
changelog fragments since a base, and the checkout's settings"""

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from shipmill import policy
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.changelog_guard import Changes, changes
from shipmill.host.git import Git
from shipmill.policy.table import CONFIG_PATH


@dataclass(frozen=True)
class ChangelogFile:
    path: Path

    @classmethod
    def at(cls, path: Path) -> ChangelogFile:
        """The file at path; refused when there is none"""
        found = path.resolve()
        if not found.is_file():
            raise ShipmillError(f"no such file: {found}")
        return cls(found)

    @cached_property
    def _top(self) -> Path:
        """The checkout's top folder, the file being in one"""
        return Path(Git(self.path.parent).run("rev-parse", "--show-toplevel").rstrip("\n")).resolve()

    @cached_property
    def _git(self) -> Git:
        return Git(self._top)

    @property
    def name(self) -> str:
        """The file's path in the repo"""
        return self.path.relative_to(self._top).as_posix()

    def lines(self) -> list[str]:
        """The file's lines, each with its line end"""
        return self.path.read_text(encoding="utf-8").splitlines(keepends=True)

    def write(self, text: str) -> None:
        self.path.write_text(text, encoding="utf-8")

    def changes(self, base: str) -> Changes:
        return changes(self._git.run("diff", "--no-ext-diff", "--no-color", "-U0", base, "--", self.name))

    def base_lines(self, base: str) -> list[str]:
        """The file's lines at base"""
        return self._git.run("show", f"{base}:{self.name}").splitlines(keepends=True)

    def settings(self) -> policy.Settings | None:
        """The working tree's settings, read as the merge gate reads them; None without a config"""
        path = self._top / CONFIG_PATH
        return policy.judged(path.read_text(encoding="utf-8"), str(CONFIG_PATH)) if path.is_file() else None

    def changed_in(self, folder: str, base: str) -> dict[str, str]:
        """The text of each file under the folder added or changed since base, untracked ones included, by its
        path in the repo; a folder git lists, a nested repository or a submodule, is no file to read"""
        if not (self._top / folder).is_dir():
            raise ShipmillError(f"[changelog] fragments names {folder}, which is not a folder in {self._top}")
        under = ("--", f"{folder}/")
        diff = self._git.run("diff", "--name-only", "-z", "--no-renames", "--diff-filter=AM", base, *under)
        untracked = self._git.run("ls-files", "-z", "--others", "--exclude-standard", *under)
        paths = sorted({path for path in (diff + untracked).split("\0") if path and (self._top / path).is_file()})
        return {path: (self._top / path).read_text(encoding="utf-8", errors="replace") for path in paths}

    def branch(self) -> str:
        """The branch checked out, `HEAD` when none is"""
        return self._git.run("rev-parse", "--abbrev-ref", "HEAD").strip()
