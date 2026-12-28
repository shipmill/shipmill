"""Write a release into a checkout: the stamp a release commit carries (version files, version lines, and
for a stable release its CHANGELOG section), and the sync that brings a stable release made off main back
into main's CHANGELOG. Every edit is worked out before the first is written, so a refusal of the CHANGELOG
or of a version line writes none of them"""

import datetime as dt
from collections.abc import Sequence
from typing import Protocol

from shipmill import policy as config
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release import version_text
from shipmill.domain.release.changelog import Changelog, Entry
from shipmill.domain.release.fragments import Fragment, entries
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Version
from shipmill.domain.release.version_text import LOCK, PYPROJECT
from shipmill.policy.release import VersionFiles
from shipmill.policy.settings import Settings


class Files(Protocol):
    """The checkout a release is stamped into; a path is relative to its root"""

    def has(self, path: str) -> bool: ...

    def text(self, path: str) -> str: ...

    def write(self, path: str, text: str) -> None: ...

    def delete(self, path: str) -> None: ...

    def text_at(self, rev: str, path: str) -> str: ...

    def fragments(self) -> list[Fragment]: ...

    def stamped_fragments(self) -> list[Fragment]:
        """The fragments a stable stamp releases: none at a base older than the folder (D-27)"""
        ...

    def added_by(self, merge: str) -> list[Fragment]: ...

    def removed_by(self, merge: str) -> list[Fragment]: ...

    def apply(self, merge: str, kept_off: Sequence[str]) -> None: ...

    def run_after_stamp(self, argv: Sequence[str]) -> None: ...


class _Edits:
    """The edits of one stamp, held until all of them are known"""

    def __init__(self, files: Files) -> None:
        self._files = files
        self._texts: dict[str, str] = {}
        self._gone: list[str] = []

    def text(self, path: str) -> str:
        """The file as the edits so far leave it"""
        return self._texts[path] if path in self._texts else self._files.text(path)

    def write(self, path: str, text: str) -> None:
        self._texts[path] = text

    def delete(self, path: str) -> None:
        self._gone.append(path)

    def make(self) -> None:
        for path, text in self._texts.items():
            self._files.write(path, text)
        for path in self._gone:
            self._files.delete(path)


def project_of(text: str) -> tuple[str, Version]:
    """The project's name and version, of its pyproject.toml's text"""
    table = config.raw(text, PYPROJECT).get("project", {})
    if "version" not in table:
        raise ShipmillError("pyproject.toml has no static [project] version for version_files = 'pyproject'")
    if "name" not in table:
        raise ShipmillError("pyproject.toml has no [project] name")
    return str(table["name"]), Version.parse(str(table["version"]))


def _point(edits: _Edits, files: Files, policy: Settings, version: Version, date: dt.date) -> list[str]:
    """Point the version files and version lines at version"""
    changed = []
    if policy.version_files is VersionFiles.PYPROJECT:
        text = edits.text(PYPROJECT)
        name, current = project_of(text)
        if current != version:
            edits.write(PYPROJECT, version_text.in_pyproject(text, current, version))
            changed.append(PYPROJECT)
            if files.has(LOCK):
                edits.write(LOCK, version_text.in_lock(edits.text(LOCK), name, version))
                changed.append(LOCK)
    values = {
        "name": policy.name,
        "version": str(version),
        "semver": version.semver,
        "minor": version.series,
        "date": date.isoformat(),
    }
    for line in policy.version_lines:
        if not files.has(line.file):
            raise ShipmillError(f"version_lines names {line.file}, which doesn't exist")
        new = line.replace.format(**values)
        edits.write(line.file, version_text.replace_once(edits.text(line.file), line.pattern, new, line.file))
        changed.append(line.file)
    return changed


def write_version(files: Files, policy: Settings, version: Version, date: dt.date) -> list[str]:
    """Point the version files and version lines at version; the files changed"""
    edits = _Edits(files)
    changed = _point(edits, files, policy, version, date)
    edits.make()
    return changed


def hotfix_entries(files: Files, policy: Settings, merges: Sequence[str]) -> list[Entry]:
    """The entries each merge added under main's Unreleased, then those it added to the
    fragments it changed (spec 013): a fragment it only renamed adds nothing"""

    def pending(rev: str, fragments: Sequence[Fragment]) -> list[Entry]:
        return Changelog(files.text_at(rev, policy.changelog), policy.style).pending(entries(fragments))

    found: list[Entry] = []
    for merge in merges:
        before = set(pending(f"{merge}^1", files.removed_by(merge)))
        added = [e for e in pending(merge, files.added_by(merge)) if e not in before]
        if not added:
            also = "" if policy.fragments is None else f" or fragment in {policy.fragments}"
            raise ShipmillError(f"{merge[:12]} adds no CHANGELOG entry{also}: a hotfix ships entries it can name")
        found.extend(e for e in added if e not in found)
    return found


def stamp(
    files: Files, policy: Settings, lane: Lane, version: Version, date: dt.date, merges: Sequence[str] = ()
) -> list[str]:
    """Stamp the checkout (at the release's base) as version; the files changed. A hotfix's merges are
    applied first, without their CHANGELOG and fragments"""
    log = policy.changelog  # read on every lane: with releases off, the refusal names [changelog] first (#856)
    changed: list[str] = []
    edits = _Edits(files)
    released: list[Entry] = []
    if lane is Lane.HOTFIX:
        released = hotfix_entries(files, policy, merges)
        kept_off = [log, *([] if policy.fragments is None else [policy.fragments])]
        for merge in merges:
            files.apply(merge, kept_off)
        changed.append("(merged changes)")
    if lane in (Lane.STABLE, Lane.HOTFIX):
        changelog = Changelog(files.text(log), policy.style)
        found: list[Fragment] = []
        if lane is Lane.STABLE:
            found = files.stamped_fragments()
            # Unreleased, the fragments, and the version's rc sections (D-25, spec 013)
            released = changelog.promoted(version, entries(found))
        text = changelog.release(version, date, released, from_unreleased=lane is Lane.STABLE, fragments=entries(found))
        edits.write(log, text)
        changed.append(log)
        held = set(released)
        for fragment in found:
            if any(e in held for e in fragment.entries):
                edits.delete(fragment.path)
                changed.append(fragment.path)
    changed += _point(edits, files, policy, version, date)
    _finish(edits, files, policy)
    return changed


def sync(files: Files, policy: Settings, version: Version, released: str, date: dt.date, newest: bool) -> list[str]:
    """Bring a stable release cut off main into main's checkout: move its entries from
    Unreleased into its section, delete the fragments whose every entry it holds (spec 013),
    and when it is the newest stable, point the version at it. released is the CHANGELOG as
    the release commit has it; the files changed"""
    section = Changelog(released, policy.style).section_entries(version)
    edits = _Edits(files)
    main = Changelog(files.text(policy.changelog), policy.style)
    found = files.fragments()
    text = main.release(version, date, section, from_unreleased=True, fragments=entries(found))
    edits.write(policy.changelog, text)
    changed = [policy.changelog]
    held = set(section)
    for fragment in found:
        # a fragment with an entry the section lacks stays: that entry is still pending
        if all(e in held for e in fragment.entries):
            edits.delete(fragment.path)
            changed.append(fragment.path)
    if newest:
        changed += _point(edits, files, policy, version, date)
    _finish(edits, files, policy)
    return changed


def _finish(edits: _Edits, files: Files, policy: Settings) -> None:
    """Write the edits, then run the policy's after_stamp commands on them"""
    edits.make()
    for argv in policy.after_stamp:
        files.run_after_stamp(argv)
