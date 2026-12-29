"""Whether a change's tests prove it, read from its history (spec 076): which paths are test files, the files a
plan's `Tests changed:` line exempts, and the checks of a fix and of a refactor over `History`, the change's
commits and the runs of its test command"""

import fnmatch
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.spec_text import proof_script
from shipmill.domain.grammar import path_glob
from shipmill.domain.items import plan_section
from shipmill.domain.items.plan_section import PlanField

TEST_DIRS = frozenset({"tests", "test", "__tests__", "spec"})
TEST_MODULE = "test_*.py"
TEST_NAMES = (TEST_MODULE, "*_test.py", "conftest.py", "*.test.*", "*.spec.*", "*_test.go", "*_test.rs")
SOURCE_ROOT = "src"
"""The folder a src layout keeps its packages in, where `test_*.py` outside a test folder names a module of the
package, not a test (#3263)"""
_ENTRY = re.compile(r"`([^`]+)`(?::(.*))?")
# `none` as the line's first word, alone or followed by prose; `none.py` or `nonesuch` is not it
_NONE = re.compile(r"none(?:$|[\s;,:()-]|\.(?!\w))", re.IGNORECASE)
# a backticked span after `none` may be an entry, with or without its reason: read the line as entries
_ENTRY_SHAPE = re.compile(r"`[^`]+`")


class Kind(StrEnum):
    """What the change is"""

    FIX = "fix"
    REFACTOR = "refactor"


class ProofVerdict(StrEnum):
    """NO_TEST: a fix that touches no test file. BASELINE_RED: a refactor whose base fails its own tests"""

    PROVEN = "PROVEN"
    NO_TEST = "NO_TEST"
    UNPROVEN = "UNPROVEN"
    BASELINE_RED = "BASELINE_RED"


@dataclass(frozen=True, slots=True)
class ProofCheck:
    """One check: whether it holds, why, and the last lines of a run that failed or passed unexpectedly"""

    name: str
    ok: bool
    detail: str
    output: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Proof:
    """The verdict, a fix's first commit, the change's test files, and each check made"""

    verdict: ProofVerdict
    first_commit: str | None
    test_files: tuple[str, ...]
    checks: tuple[ProofCheck, ...]


@dataclass(frozen=True, slots=True)
class Change:
    """A file's change: status (A, M, D, R, C, T), old and new path"""

    status: str
    old: str
    new: str


@dataclass(frozen=True, slots=True)
class ProofRun:
    """A run's exit code and its last lines"""

    code: int
    tail: tuple[str, ...]


class History(Protocol):
    """The change's commits, and its test command run on a commit's tree"""

    def changed(self, commit: str) -> Sequence[Change]:
        """The files the commit changed against its first parent"""
        ...

    def between(self, old: str, new: str) -> Sequence[Change]:
        """The files changed from one commit to another"""
        ...

    def removed(self, commit: str, path: str) -> int | None:
        """The lines of path the commit removed or changed; None for a binary file"""
        ...

    def run(self, commit: str, tests: Sequence[str]) -> ProofRun:
        """The command on the commit's tree, `{tests}` in it standing for these files"""
        ...


class Tests:
    """Which paths are test files: the defaults, or only the globs when given, each read as spec 061 reads a path"""

    def __init__(self, globs: Sequence[str] = ()) -> None:
        self._globs = tuple(path_glob(glob) for glob in globs)

    def __call__(self, path: str) -> bool:
        if self._globs:
            return any(glob.fullmatch(path) for glob in self._globs)
        *dirs, name = path.split("/")
        if any(d in TEST_DIRS for d in dirs):
            return True
        if proof_script(path) or (SOURCE_ROOT in dirs and fnmatch.fnmatchcase(name, TEST_MODULE)):
            return False
        return any(fnmatch.fnmatchcase(name, p) for p in TEST_NAMES)


def tests_changed(body: str) -> dict[str, str]:
    """The files the plan's `Tests changed:` line names, each with its reason"""
    plan = plan_section.plan(body)
    lines = () if plan is None else plan.values(PlanField.TESTS_CHANGED)
    if len(lines) > 1:
        raise ShipmillError(
            f"the plan has {len(lines)} `Tests changed:` lines; join their entries on one, separated by `;`"
        )
    exempt: dict[str, str] = {}
    if not lines or not lines[0].strip():
        return exempt
    value = lines[0].strip()
    if _NONE.match(value) and not _ENTRY_SHAPE.search(value):
        return exempt
    for entry in (part.strip() for part in value.split(";")):
        found = _ENTRY.fullmatch(entry)
        if found is None:
            raise ShipmillError(
                f"`Tests changed:` entry {entry!r} is not a backticked path and its reason; "
                "write it as `path`: reason, entries separated by `;`, or the line as `none` when no "
                "existing test file changed"
            )
        reason = (found.group(2) or "").strip()
        if not reason:
            raise ShipmillError(
                f"`Tests changed:` names `{found.group(1)}` with no reason; follow it with `: ` and why the change "
                "had to edit it"
            )
        exempt[found.group(1)] = reason
    return exempt


def touched(change: Sequence[Change]) -> set[str]:
    return {path for c in change for path in (c.old, c.new)}


def _verdict(checks: Sequence[ProofCheck]) -> ProofVerdict:
    return ProofVerdict.PROVEN if all(check.ok for check in checks) else ProofVerdict.UNPROVEN


def fix(commits: Sequence[str], history: History, tests: Tests, exempt: Mapping[str, str]) -> Proof:
    """Whether the first commit's tests fail without the fix and pass with it: that commit changes test files
    alone, the command fails on its tree and passes on the head's, and no later commit takes a line out of
    them"""
    per_commit = [(commit, history.changed(commit)) for commit in commits]
    first, first_change = per_commit[0]
    short = first[:7]
    if not any(tests(path) for _, change in per_commit for path in touched(change)):
        return Proof(ProofVerdict.NO_TEST, first, (), ())
    files = sorted({c.new for c in first_change if c.status != "D" and tests(c.new)})
    checks: list[ProofCheck] = []

    others = sorted(path for path in touched(first_change) if not tests(path))
    if not first_change:
        checks.append(
            ProofCheck("first-commit-tests-only", False, f"{short} changes no file; commit the failing test first")
        )
    elif others:
        checks.append(
            ProofCheck(
                "first-commit-tests-only", False, f"{short} changes files that aren't test files: {', '.join(others)}"
            )
        )
    else:
        checks.append(
            ProofCheck("first-commit-tests-only", True, f"{short} changes only test files: {', '.join(files)}")
        )

    named = ", ".join(files) if files else "no test file"
    before = history.run(first, files)
    if before.code != 0:
        detail = f"{short} ({named}): the command exits {before.code} on the first commit's tree"
        checks.append(ProofCheck("fails-before", True, detail, before.tail))
    else:
        detail = f"{short} ({named}): the command exits 0 on the first commit's tree; the test doesn't fail first"
        checks.append(ProofCheck("fails-before", False, detail, before.tail))

    head = commits[-1]
    after = history.run(head, files)
    if after.code == 0:
        checks.append(ProofCheck("passes-after", True, f"{head[:7]} ({named}): the command exits 0 on the head's tree"))
    else:
        detail = f"{head[:7]} ({named}): the command exits {after.code} on the head's tree"
        checks.append(ProofCheck("passes-after", False, detail, after.tail))

    first_files = touched(first_change)
    broken: list[str] = []
    exempted: set[str] = set()
    for commit, change in per_commit[1:]:
        for c in change:
            if c.old not in first_files:
                continue
            if c.status == "D":
                what = f"{commit[:7]} deletes {c.old}"
            elif c.status == "R":
                what = f"{commit[:7]} renames {c.old} to {c.new}"
            elif c.status in "MT":
                removed = history.removed(commit, c.old)
                if removed == 0:
                    continue
                what = f"{commit[:7]} removes or changes {'lines' if removed is None else removed} of {c.old}"
            else:
                continue
            if c.old in exempt:
                exempted.add(c.old)
            else:
                broken.append(what)
    if broken:
        checks.append(ProofCheck("tests-kept", False, "; ".join(broken)))
    else:
        detail = "later commits only add lines to the first commit's files"
        if exempted:
            detail += "; exempt on Tests changed: " + ", ".join(f"{p} ({exempt[p]})" for p in sorted(exempted))
        checks.append(ProofCheck("tests-kept", True, detail))
    return Proof(_verdict(checks), first, tuple(files), tuple(checks))


def refactor(base: str, commits: Sequence[str], history: History, tests: Tests, exempt: Mapping[str, str]) -> Proof:
    """Whether the change leaves the merge base's tests as they are, over a base whose tests pass"""
    head = commits[-1]
    whole = history.between(base, head)
    files = sorted({c.new for c in whole if c.status != "D" and tests(c.new)})
    baseline = history.run(base, ())
    if baseline.code != 0:
        detail = f"{base[:7]}: the command exits {baseline.code} on the merge base's tree"
        return Proof(
            ProofVerdict.BASELINE_RED, None, tuple(files), (ProofCheck("baseline-green", False, detail, baseline.tail),)
        )
    checks = [ProofCheck("baseline-green", True, f"{base[:7]}: the command exits 0 on the merge base's tree")]

    per_commit = [(commit, touched(history.changed(commit))) for commit in commits]
    broken: list[str] = []
    exempted: list[str] = []
    for c in whole:
        if c.status not in "MDRT" or not tests(c.old):
            continue
        if c.old in exempt:
            exempted.append(c.old)
            continue
        verb = {"M": "modifies", "T": "modifies", "D": "deletes", "R": "renames"}[c.status]
        by = ", ".join(commit[:7] for commit, paths in per_commit if c.old in paths) or head[:7]
        broken.append(f"{by} {verb} {c.old}")
    if broken:
        checks.append(ProofCheck("tests-unchanged", False, "; ".join(broken)))
    else:
        detail = "the change modifies, deletes, or renames no test file of the merge base"
        if exempted:
            detail += "; exempt on Tests changed: " + ", ".join(f"{p} ({exempt[p]})" for p in sorted(exempted))
        checks.append(ProofCheck("tests-unchanged", True, detail))
    return Proof(_verdict(checks), None, tuple(files), tuple(checks))
