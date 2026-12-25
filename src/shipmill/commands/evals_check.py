"""`shipmill evals check` (S-025-1, S-025-16, S-169-35): whether the agents' eval suite, `evals/`,
is well formed, without a model, so a malformed case shows on the pull request that adds it.
`evals/cases.toml` lists each case with what shipmill needs beyond the runner's format:

    [[case]]
    path = "github-issue-triage/feature-maintainer-filed"
    skill = "github-issue-triage"
    kind = "verdict"
    source = "shipmill/shipmill#380"
    commit = "f8c08ec"

A malformed `cases.toml` is refused; every other fault is a violation naming the case and the
rule it breaks. It reads no settings and no GitHub, and refuses a folder in no checkout"""

import subprocess
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.commands._evals.suite import (
    CASE,
    DETERMINISTIC,
    GRADERS,
    PROMPT,
    SUITE,
    CasePath,
    Settings,
    Unread,
    is_issue,
    is_name,
    is_sha,
    settings,
)
from shipmill.domain.errors import ShipmillError
from shipmill.store import checkout

NAME = "evals check"
HELP = "whether the agents' eval suite, evals/, is well formed, without a model (spec 025)"

MANIFEST = SUITE / "cases.toml"
NOT_CASES = frozenset({"results", "mocks", "bin"})  # the runner's output, its mocks, the gh stub
MAX_TURNS = 40
MAX_TIMEOUT_SECONDS = 900
FIELDS = ("path", "skill", "kind", "source", "commit")

type Resolves = Callable[[str], bool]
"""Whether a commit sha names a commit in the repository"""


class Kind(StrEnum):
    VERDICT = "verdict"
    DECISION = "decision"
    FINDING = "finding"
    FIX = "fix"


GATE: Mapping[Kind, int] = {Kind.VERDICT: 8, Kind.DECISION: 4, Kind.FINDING: 4, Kind.FIX: 4}
"""The first suite's counts: until the suite holds them, the gate is off and the evals pull
request job reports its comparison and exits 0 (S-025-16)"""


class Outcome(StrEnum):
    WELL_FORMED = "well formed"
    EMPTY = "empty"
    """No case under evals/ yet, so CI runs the check before the suite exists"""
    BROKEN = "broken"
    SHORT = "short"
    """With `--gate`: well formed, or empty, and short of the gate's counts"""


@dataclass(frozen=True, slots=True)
class Violation:
    """A rule a case of the suite breaks, or cases.toml itself: its path from the repository's root"""

    path: str
    rule: str


@dataclass(frozen=True, slots=True)
class Entry:
    """One [[case]] of cases.toml, its values as written; `read` judges them"""

    path: CasePath
    skill: str
    kind: str
    source: str
    commit: str


@dataclass(frozen=True, slots=True)
class Count:
    """The suite's cases of a kind, and how many the gate needs"""

    kind: Kind
    has: int
    needs: int


@dataclass(frozen=True, slots=True)
class EvalsCheck(ops.Result):
    """The suite's outcome, how many cases it lists, its counts against the gate's (None without
    `--gate`), and each rule a case breaks"""

    outcome: Outcome
    cases: int
    gate: tuple[Count, ...] | None
    violations: tuple[Violation, ...]


@dataclass(frozen=True, slots=True)
class CaseFolder:
    """A case's files in a checkout"""

    root: Path
    case: CasePath

    @property
    def folder(self) -> Path:
        return self.root / self.case.folder

    @property
    def exists(self) -> bool:
        return is_case(self.folder)

    def settings(self) -> Settings:
        """What its files say; `Unread` naming the one shipmill can't read"""
        folder = self.folder / GRADERS
        graders = {}
        for file in sorted(folder.glob("*.md")) if folder.is_dir() else ():
            name = f"{GRADERS}/{file.name}"
            if not file.is_file():  # a FIFO or /dev/zero would block or never end the read
                raise Unread(f"{name} is not a regular file")
            graders[name] = _text(file)
        prompt, case = self.folder / PROMPT, self.folder / CASE
        return settings(_text(prompt) if prompt.is_file() else None, _text(case) if case.is_file() else None, graders)


def is_case(folder: Path) -> bool:
    """Whether the runner reads folder as a case"""
    return (folder / PROMPT).is_file() or (folder / CASE).is_file()


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise Unread(f"{path.name} is not UTF-8") from None


def commits_of(root: Path) -> Resolves:
    """Whether a sha names a commit of the repository at root, as its git says"""

    def resolves(sha: str) -> bool:
        asked = ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"]
        return subprocess.run(asked, capture_output=True, check=False).returncode == 0

    return resolves


def read(root: Path, gate: bool = False, resolves: Resolves | None = None) -> EvalsCheck:
    """The suite judged. It is empty with no evals/ yet, or with only the shared tools there
    (bin/, graders/, scaffold.sh) and neither a case directory nor a cases.toml; raises
    ShipmillError on a malformed cases.toml"""
    suite = root / SUITE
    found = set(_cases(suite, PurePosixPath())) if suite.is_dir() else set()
    manifest = root / MANIFEST
    entries: tuple[Entry, ...] = ()
    violations: list[Violation] = []
    if manifest.is_file():
        entries = manifest_of(manifest)
    elif found:
        violations.append(Violation(str(MANIFEST), "missing; it lists every case under evals/"))
    listed = {entry.path for entry in entries}
    for path in sorted(found - listed):
        violations.append(Violation(str(path.folder), f"a case directory not listed in {MANIFEST}"))
    resolve = commits_of(root) if resolves is None else resolves
    for entry in entries:
        if entry.path in found:
            rules = _case_rules(root, entry, resolve)
        else:
            rules = [f"listed in {MANIFEST}, but no directory there holds a {PROMPT} or a {CASE}"]
        violations.extend(Violation(str(entry.path.folder), rule) for rule in rules)
    counts = tuple(Count(kind, sum(entry.kind == kind for entry in entries), need) for kind, need in GATE.items())
    if violations:
        outcome = Outcome.BROKEN
    elif gate and any(count.has < count.needs for count in counts):
        outcome = Outcome.SHORT
    else:
        outcome = Outcome.WELL_FORMED if found or manifest.exists() else Outcome.EMPTY
    return EvalsCheck(NAME, outcome, len(entries), counts if gate else None, tuple(violations))


def manifest_of(path: Path) -> tuple[Entry, ...]:
    """cases.toml's entries; ShipmillError naming the fault when it is malformed"""
    name = MANIFEST.as_posix()
    try:
        raw = policy.raw(path.read_text(encoding="utf-8"), name)
    except UnicodeDecodeError as exc:
        raise ShipmillError(f"{name} is not UTF-8: {exc}") from None
    extra = sorted(set(raw) - {"case"})
    if extra:
        raise ShipmillError(f"{name} holds only [[case]] entries; got {', '.join(extra)}")
    cases = raw.get("case", [])
    if not isinstance(cases, list):
        raise ShipmillError(f"{name}: case is a list of [[case]] tables")
    entries: list[Entry] = []
    seen: set[CasePath] = set()
    for number, item in enumerate(cases, 1):
        where = f"{name}: [[case]] {number}"
        if not isinstance(item, dict):
            raise ShipmillError(f"{where} is not a table")
        missing = [f for f in FIELDS if f not in item]
        unknown = sorted(set(item) - set(FIELDS))
        if missing or unknown:
            got = "; ".join(
                part
                for part in (
                    f"missing {', '.join(missing)}" if missing else "",
                    f"unknown {', '.join(unknown)}" if unknown else "",
                )
                if part
            )
            raise ShipmillError(f"{where} has exactly the keys {', '.join(FIELDS)}; {got}")
        for field in FIELDS:
            if not isinstance(item[field], str) or not item[field]:
                raise ShipmillError(f"{where}: {field} is a non-empty string; got {item[field]!r}")
        try:
            case_path = CasePath(item["path"])
        except ShipmillError as exc:
            raise ShipmillError(f"{where}: {exc}") from None
        if case_path in seen:
            raise ShipmillError(f"{where}: path {str(case_path)!r} is listed twice")
        seen.add(case_path)
        entries.append(Entry(case_path, item["skill"], item["kind"], item["source"], item["commit"]))
    return tuple(entries)


def _cases(folder: Path, at: PurePosixPath) -> Iterator[CasePath]:
    """Every case directory under folder, relative to evals/: one holding a prompt.md or a
    case.yaml. Nothing inside a case is another case, as the runner reads it"""
    for child in sorted(folder.iterdir()):
        if not child.is_dir() or child.is_symlink() or child.name.startswith("."):
            continue
        if at == PurePosixPath() and child.name in NOT_CASES:
            continue
        if child.name == GRADERS:  # shared graders, evals/graders/ or a skill's: never a case
            continue
        path = at / child.name
        if is_case(child):
            yield CasePath(str(path))
        else:
            yield from _cases(child, path)


def _case_rules(root: Path, entry: Entry, resolves: Resolves) -> list[str]:
    rules: list[str] = []
    if not is_name(entry.skill) or not (root / "skills" / entry.skill).is_dir():
        rules.append(f"skill {entry.skill!r} is not a directory under skills/")
    kinds = ", ".join(k.value for k in Kind)
    kind = Kind(entry.kind) if entry.kind in {k.value for k in Kind} else None
    if kind is None:
        rules.append(f"kind {entry.kind!r} is not one of {kinds}")
    if not _source_ok(root, entry.source):
        rules.append(f"source {entry.source!r} is neither owner/repo#N nor the path of a file under docs/postmortems/")
    if not is_sha(entry.commit) or not resolves(entry.commit):
        rules.append(f"commit {entry.commit!r} does not resolve to a commit in this repository (a 7 to 40 digit sha)")
    case = CaseFolder(root, entry.path)
    try:
        found = case.settings()
    except Unread as exc:
        return [*rules, str(exc)]
    if entry.skill not in found.tags:
        rules.append(f"tags {list(found.tags)} do not name the skill {entry.skill!r}")
    for field, value, ceiling in (
        ("max_turns", found.max_turns, MAX_TURNS),
        ("timeout_seconds", found.timeout_seconds, MAX_TIMEOUT_SECONDS),
    ):
        if value > ceiling:
            rules.append(f"{field} is {value}, above the ceiling of {ceiling}")
    if found.scaffold is not None:
        rules.extend(_scaffold_rules(case.folder, found.scaffold))
    if found.slash and found.skill_graded:
        rules.append(
            f"{PROMPT} opens with a slash command, which loads the skill inline with no Skill call,"
            " so a tool_used grader counting Skill calls can never pass"
        )
    if not found.graders:
        rules.append(f"no grader, in {GRADERS}/*.md or in {CASE}")
    elif kind is not Kind.FINDING and not DETERMINISTIC & set(found.graders):
        rules.append(
            f"no deterministic grader ({', '.join(sorted(DETERMINISTIC))}); only a finding case may rest on a judge"
        )
    return rules


def _scaffold_rules(case: Path, scaffold: str) -> list[str]:
    """The runner runs only a scaffold_script inside the case's directory (#929): a path
    with `..` or an absolute one fails every run of the case before its first turn"""
    path = PurePosixPath(scaffold)
    if path.is_absolute() or ".." in path.parts:
        return [
            f"context.scaffold_script {scaffold!r} escapes the case directory; name a script inside it,"
            " such as scaffold.sh calling ../../scaffold.sh"
        ]
    if not (case / path).is_file():
        return [f"context.scaffold_script {scaffold!r} is not a file in the case directory"]
    return []


def _source_ok(root: Path, source: str) -> bool:
    if is_issue(source):
        return True
    parts = source.split("/")
    if parts[:2] != ["docs", "postmortems"] or len(parts) < 3:
        return False
    if any(p in ("", ".", "..") for p in parts):
        return False
    return (root / source).is_file()


def run(argv: Sequence[str]) -> EvalsCheck:
    parser = arguments(NAME, f"Print {HELP}. Exits 1 when a case breaks a rule; an empty suite passes.")
    parser.add_argument(
        "--gate",
        action="store_true",
        help="also exit 1 while the suite is short of the first suite's counts"
        f" ({', '.join(f'{need} {kind}' for kind, need in GATE.items())})",
    )
    args = parser.parse_args(argv)
    return read(checkout.top(args.repo), args.gate)
