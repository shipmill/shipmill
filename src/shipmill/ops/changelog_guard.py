"""The CHANGELOG guard (`script changelog-guard`): `check` finds an entry a rebase left in a released
section, or one that belongs in a changelog fragment (spec 013); `move` puts it back under Unreleased and
`union` keeps both sides of a conflict"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill import policy
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.changelog import fragment_entries
from shipmill.domain.release.changelog_guard import (
    Changes,
    breaking_problems,
    fragment_mentions,
    heading_problems,
    is_test_file,
    moved,
    released_removals,
    unreleased_range,
)
from shipmill.domain.release.changelog_guard import union as united
from shipmill.domain.release.version import Part
from shipmill.ops.result import Result
from shipmill.policy.release import BumpFrom, Style

NAME = "script changelog-guard"
README = "README.md"
"""Keeps the fragments' folder in git; never a fragment"""

SUFFIX = ".md"
BRANCH_FRAGMENT = re.compile(r"^\d+-[A-Za-z0-9._-]+$")
"""A branch's last part that names a fragment"""
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
"""git's empty tree: what changed in a folder since it is every file the folder holds"""


class Changelog(Protocol):
    """The changelog in its checkout"""

    @property
    def name(self) -> str: ...

    def lines(self) -> list[str]: ...

    def write(self, text: str) -> None: ...

    def changes(self, base: str) -> Changes: ...

    def base_lines(self, base: str) -> list[str]: ...

    def settings(self) -> policy.Settings | None: ...

    def changed_in(self, folder: str, base: str) -> Mapping[str, str]: ...

    def branch(self) -> str: ...


@dataclass(frozen=True, slots=True)
class Guarded(Result):
    """What the guard did or found, a line each. `done` is False when `check` found a problem, and when
    `move` or `union` had nothing to do"""

    done: bool
    said: tuple[str, ...]


def majors_of(settings: policy.Settings | None) -> tuple[str, ...]:
    """The headings [bump] major lists, in its order; none in dash style, where a heading is no category"""
    if settings is None or settings.bump_config is None or settings.bump_config.source is not BumpFrom.HEADINGS:
        return ()
    if settings.changelog_config is not None and settings.changelog_config.style is Style.DASH:
        return ()
    return tuple(heading for heading, part in settings.bump_config.headings.items() if part is Part.MAJOR)


def fragment_problems(path: str, text: str, folder: str, style: Style, majors: Sequence[str]) -> list[str]:
    """Why a file of the fragments' folder is no fragment, or doesn't read, or holds a Breaking entry under a
    heading majors doesn't list (D-78)"""
    name = path.removeprefix(f"{folder}/")
    if "/" in name:
        return [f"{path}: a fragment sits right in {folder}, not in a subfolder"]
    if not name.endswith(SUFFIX) or name == SUFFIX:
        return [f"{path}: not a fragment; a file in {folder} is a <name>{SUFFIX} or {README}"]
    try:
        fragment_entries(text, style, path)
    except ShipmillError as exc:
        return [str(exc)]
    lines = text.splitlines()
    return breaking_problems(lines, 1, len(lines) + 1, path, majors) if majors else []


def fragment_to_write(branch: str, folder: str) -> str:
    """The fragment an entry added under Unreleased belongs in: named after the branch when it reads as
    <issue>-<slug>, else the convention"""
    last = branch.rsplit("/", 1)[-1]
    return f"{folder}/{last if BRANCH_FRAGMENT.match(last) else '<issue>-<slug>'}{SUFFIX}"


def tests_naming_fragments(log: Changelog, folder: str, base: str) -> list[str]:
    """A line for each fragment path a test file added or changed since base names, the fragment being in the
    tree (#3962): the stable release folds the fragments before its CI runs, so the test fails only there"""
    in_tree = sorted(
        path
        for path in log.changed_in(folder, EMPTY_TREE)
        if "/" not in path.removeprefix(f"{folder}/") and path.endswith(SUFFIX) and path != f"{folder}/{README}"
    )
    if not in_tree:
        return []
    tests = {p: text for p, text in log.changed_in(".", base).items() if is_test_file(p) and p not in in_tree}
    return [line for path, text in sorted(tests.items()) for line in fragment_mentions(path, text, in_tree, folder)]


def check(log: Changelog, base: str, *, allow_released_edits: bool = False) -> Guarded:
    """Each problem of what changed since base, or one line saying there is none"""
    lines = log.lines()
    start, end = unreleased_range(lines)
    changed = log.changes(base)
    has_unreleased, edited = released_removals(log.base_lines(base), changed.removed)
    first = start + 1 if has_unreleased else start
    outside = [n for n in changed.added if not first <= n < end]
    found = [f"added outside Unreleased, line {n}: {lines[n - 1].rstrip()}" for n in outside]
    if not allow_released_edits:
        found += [f"removed from a released section, {base} line {n}" for n in edited]
    found += heading_problems(lines, start, end)
    settings = log.settings()
    majors = majors_of(settings)
    config = None if settings is None else settings.changelog_config
    if config is None or config.fragments is None:
        found += breaking_problems(lines, start + 1, end, log.name, majors) if majors else []
        clean = f"ok: {len(changed.added)} added line(s), all under Unreleased (lines {start}-{end - 1})"
    else:
        folder = config.fragments
        under = [n for n in changed.added if start < n < end and lines[n - 1].strip()]
        found += [f"added under Unreleased, line {n}: {lines[n - 1].rstrip()}" for n in under]
        if under:
            found.append(
                "[changelog] fragments is set: move the entry into a new fragment,"
                f" {fragment_to_write(log.branch(), folder)}, and leave the CHANGELOG alone"
            )
        fragments = {p: text for p, text in log.changed_in(folder, base).items() if p != f"{folder}/{README}"}
        for path, text in fragments.items():
            found += fragment_problems(path, text, folder, config.style, majors)
        found += tests_naming_fragments(log, folder, base)
        clean = (
            f"ok: no entry added under Unreleased; {len(fragments)} fragment(s) added or changed in {folder},"
            " each reads"
        )
    return Guarded(f"{NAME} check", not found, tuple(found) or (clean,))


def move(log: Changelog, base: str) -> Guarded:
    """The entries added since base in a released section, moved under Unreleased"""
    edit = moved(log.lines(), log.base_lines(base), log.changes(base), base)
    if edit is None:
        return Guarded(f"{NAME} move", False, ("nothing to move: every added line is under Unreleased",))
    log.write(edit.text)
    return Guarded(f"{NAME} move", True, (edit.said,))


def union(log: Changelog) -> Guarded:
    """The file's conflict blocks, each resolved by keeping both sides"""
    edit = united(log.lines())
    if edit is None:
        return Guarded(f"{NAME} union", False, ("no conflict blocks",))
    log.write(edit.text)
    return Guarded(f"{NAME} union", True, (edit.said,))
