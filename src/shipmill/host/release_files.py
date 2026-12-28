"""The checkout a release is stamped into: its files, its fragments, what a merge changed, and the repo's
own commands"""

import subprocess
from collections.abc import Sequence

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.fragments import Fragment
from shipmill.domain.release.milestone_goal import NOT_SPECS, SPEC_FILE, SPECS
from shipmill.host import fragments
from shipmill.host.git import Git
from shipmill.policy.settings import Settings


class ReleaseFiles:
    def __init__(self, git: Git, policy: Settings) -> None:
        self._git = git
        self._policy = policy

    def has(self, path: str) -> bool:
        return (self._git.root / path).is_file()

    def text(self, path: str) -> str:
        """The file's text; refused when there is none"""
        if not self.has(path):
            raise ShipmillError(f"no {path} in {self._git.root}")
        return (self._git.root / path).read_text(encoding="utf-8")

    def write(self, path: str, text: str) -> None:
        (self._git.root / path).write_text(text, encoding="utf-8")

    def delete(self, path: str) -> None:
        (self._git.root / path).unlink()

    def text_at(self, rev: str, path: str) -> str:
        """The file's text at rev; refused when rev has none"""
        found = self._git.show(rev, path)
        if found is None:
            raise ShipmillError(f"no {path} at {rev}")
        return found

    def fragments_at(self, rev: str) -> list[Fragment]:
        """The changelog fragments at rev, read through git, never the checkout (spec 013)"""
        return fragments.at_revision(self._git, self._policy, rev)

    def specs_at(self, rev: str) -> list[tuple[str, str]]:
        """Each spec file's name and text in docs/specs at rev, by name; none when rev has no such
        folder. A file not named NNN-<slug>.md is no spec: the spec checker reports it, and a
        repository that keeps other notes there plans as before (S-022-7)"""
        source = fragments.AtRevision(self._git, rev)
        if not source.has(SPECS):
            return []
        names = sorted(n for n in source.files(SPECS) if n not in NOT_SPECS and SPEC_FILE.match(n))
        return [(n, source.text(f"{SPECS}/{n}")) for n in names]

    def fragments(self) -> list[Fragment]:
        return fragments.in_checkout(self._git.root, self._policy)

    def stamped_fragments(self) -> list[Fragment]:
        return fragments.in_stamped_checkout(self._git, self._policy)

    def added_by(self, merge: str) -> list[Fragment]:
        return fragments.added_by(self._git, self._policy, merge)

    def removed_by(self, merge: str) -> list[Fragment]:
        return fragments.removed_by(self._git, self._policy, merge)

    def apply(self, merge: str, kept_off: Sequence[str]) -> None:
        """Apply merge's change, except under the paths of kept_off, to the files and the index"""
        excluded = [f":(exclude){path}" for path in kept_off]
        patch = self._git.run_bytes("diff", "--binary", f"{merge}^1", merge, "--", ".", *excluded)
        if patch.strip() and (problem := self._git.apply(patch)):
            raise ShipmillError(f"{merge[:12]} does not apply to the release branch: {problem}")

    def run_after_stamp(self, argv: Sequence[str]) -> None:
        proc = subprocess.run(argv, cwd=self._git.root, capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            said = (proc.stderr or proc.stdout).strip()
            raise ShipmillError(f"after_stamp {' '.join(argv)!r} exited {proc.returncode}: {said}")
