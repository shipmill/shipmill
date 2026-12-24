"""What `review history` reads of the checkout's git (spec 073): the commits on the default branch
that changed a pull request's files, and the postmortems changed beside them"""

import datetime as dt
import os
import subprocess
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SHORT_OID
from shipmill.domain.items.area_history import Logged, PostmortemFile, Span

POSTMORTEMS = "docs/postmortems"
# paths matched literally and printed unquoted
LITERAL = {
    "GIT_LITERAL_PATHSPECS": "1",
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "core.quotePath",
    "GIT_CONFIG_VALUE_0": "false",
}


def _git(root: Path, args: Sequence[str], extra: Mapping[str, str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, env={**os.environ, **extra}, check=False
    )


@dataclass(frozen=True, slots=True)
class AreaLog:
    """The git history of the checkout whose top folder is root"""

    root: Path

    @classmethod
    def of(cls, folder: Path) -> AreaLog:
        """The checkout folder is in; one that is no folder, or no checkout, is refused"""
        if not folder.is_dir():
            raise ShipmillError(f"--repo {folder} is not a folder")
        found = _git(folder, ("rev-parse", "--show-toplevel"), {})
        if found.returncode != 0:
            raise ShipmillError(
                f"review history runs in the repo's checkout, and git can't read {folder}: `git -C {folder} status`"
            )
        return cls(Path(found.stdout.decode().strip()))

    def _ok(self, *args: str) -> bool:
        return _git(self.root, args, LITERAL).returncode == 0

    def _run(self, *args: str) -> str:
        found = _git(self.root, args, LITERAL)
        if found.returncode != 0:
            raise ShipmillError(f"git {' '.join(args)} failed: {found.stderr.decode(errors='replace').strip()}")
        return found.stdout.decode()

    def commit(self, named: str) -> tuple[str, dt.datetime] | None:
        """A commit by its SHA, 7 digits or more: its full SHA and committer date; None when the
        checkout holds none, or named is no SHA"""
        if not SHORT_OID.fullmatch(named) or not self._ok("rev-parse", "--verify", "--quiet", f"{named}^{{commit}}"):
            return None
        sha = self._run("rev-parse", "--verify", f"{named}^{{commit}}").strip()
        return sha, dt.datetime.fromisoformat(self._run("show", "-s", "--format=%cI", sha).strip())

    def _tracking(self, default: str) -> str:
        tracking = f"refs/remotes/origin/{default}"
        if not self._ok("rev-parse", "--verify", "--quiet", f"{tracking}^{{commit}}"):
            raise ShipmillError(
                f"the checkout {self.root} has no origin/{default}: `git -C {self.root} fetch origin {default}` first"
            )
        return tracking

    def _records(self, default: str, span: Span, *args: str) -> Iterator[str]:
        """The records, each opened by U+001E, that git log prints of the span"""
        since, until = f"--since={span.start.isoformat()}", f"--until={span.end.isoformat()}"
        out = self._run("log", self._tracking(default), "--name-only", since, until, *args)
        return (record for record in out.split("\x1e") if record.strip())

    def commits(self, default: str, files: Sequence[str], span: Span) -> list[Logged]:
        """The commits on origin/<default> in the span that changed one of files, newest first, each
        with the files of those it changed. History is read in full, so a merge commit of a pull
        request shows beside its own commits; a path is matched literally"""
        read = ("--full-history", "--diff-merges=first-parent", "--format=%x1e%H%x1f%cI%x1f%B%x1f", "--", *files)
        wanted = set(files)
        found = []
        for record in self._records(default, span, *read):
            parts = record.split("\x1f")
            if len(parts) != 4:
                raise ShipmillError(f"git log of origin/{default} printed a record it can't read: {record[:200]!r}")
            sha, when, message, names = parts
            date = dt.datetime.fromisoformat(when)
            shared = tuple(dict.fromkeys(name for name in names.splitlines() if name in wanted))
            if shared and span.holds(date):
                found.append(Logged(sha, date, message.strip(), shared))
        return sorted(found, key=lambda commit: commit.date, reverse=True)

    def postmortems(self, default: str, span: Span) -> list[PostmortemFile]:
        """S-073-3: each file under docs/postmortems/ a commit on origin/<default> changed in the
        span, dated by its newest such commit, with its text at the span's end; a file gone by then
        is left out"""
        changed: dict[str, dt.datetime] = {}
        for record in self._records(default, span, "--format=%x1e%cI", "--", f"{POSTMORTEMS}/"):
            when, *paths = record.strip().splitlines()
            date = dt.datetime.fromisoformat(when.strip())
            for path in paths:
                newer = path not in changed or changed[path] < date
                if span.holds(date) and path.startswith(f"{POSTMORTEMS}/") and newer:
                    changed[path] = date
        at = span.before or self._tracking(default)
        held = [(path, date) for path, date in changed.items() if self._ok("cat-file", "-e", f"{at}:{path}")]
        return [PostmortemFile(path, date, self._run("show", f"{at}:{path}")) for path, date in held]
