"""REVIEW.md, the repo's review rubric, read without a model (spec 024).

The file stays Markdown that Claude's Code Review reads too. Three level-two sections have a
fixed line format that code extracts, and a line that breaks it is an error, never skipped:

- `## Important`: `- I-n: <rule>`, ids from 1 and unique in the file
- `## Nits`: `- <nit>` items and at most one `cap: N` line; without the line the cap is 5
- `## Protected areas`: `` - `<glob>`: <why> ``

Every other section, and any text before the first heading, is free: passed to the reviewer
as it is and never an error. A REVIEW.md in a subdirectory adds its rules for changes under
it; its ids are its own, cited with its directory (`skills/I-2`), and the smallest cap wins.

The sections are split by `domain.items.plan_section.sections`, which the merge gate reads the
Protected areas with too, so `review check` never passes a file the gate reads otherwise (#3541)"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.protected import AREAS, Protected
from shipmill.domain.grammar import NUMBER, PROTECTED_AREA
from shipmill.domain.items.plan_section import Section, sections
from shipmill.policy.direction import Problem

DEFAULT_CAP = 5
IMPORTANT = "Important"
NITS = "Nits"
PROTECTED = AREAS
STRUCTURED = (IMPORTANT, NITS, PROTECTED)
"""The structured sections, in the order an edit writes one the file lacks"""

_RULE_ID = re.compile(rf"I-(?P<number>(?a:{NUMBER}))")
RULE = re.compile(r"- (I-\S*): (\S.*)")
CAP = re.compile(r"cap:(.*)")
_CAP_VALUE = re.compile(r"[0-9]{1,18}")
_NIT = re.compile(r"- \S.*")


@dataclass(frozen=True, slots=True, order=True)
class RuleId:
    """An Important rule's id within its REVIEW.md, such as I-3"""

    number: int

    def __post_init__(self) -> None:
        if self.number < 1:
            raise ShipmillError(f"an Important id is I-n with n from 1, such as I-1; got I-{self.number}")

    @classmethod
    def parse(cls, text: str) -> RuleId:
        found = _RULE_ID.fullmatch(text)
        if found is None:
            raise ShipmillError(f"an Important id is I-n with n from 1, such as I-1; got {text!r}")
        return cls(int(found["number"]))

    @staticmethod
    def names(text: str) -> bool:
        """Whether the text is a rule's id, and not a glob"""
        return _RULE_ID.fullmatch(text) is not None

    def __str__(self) -> str:
        return f"I-{self.number}"


@dataclass(frozen=True, slots=True)
class Glob:
    """A Protected areas path pattern, such as src/shipmill/ops/merge.py or skills/**"""

    value: str

    def __post_init__(self) -> None:
        if not self.value or self.value != self.value.strip() or "`" in self.value or len(self.value.splitlines()) != 1:
            raise ShipmillError(
                f"a protected glob is a non-empty path pattern on one line, without backticks; got {self.value!r}"
            )

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Rule:
    id: RuleId
    text: str
    file: str  # the REVIEW.md that lists it, relative to the repo root

    @property
    def cited(self) -> str:
        """The id a finding cites: I-2 for the root's, skills/I-2 for skills/REVIEW.md's"""
        folder = PurePosixPath(self.file).parent
        return str(self.id) if folder == PurePosixPath(".") else f"{folder}/{self.id}"


@dataclass(frozen=True, slots=True)
class Free:
    heading: str | None  # None for the text before the first heading
    text: str
    file: str


@dataclass(frozen=True, slots=True)
class Rubric:
    """One REVIEW.md, or several merged; cap is None when none of them sets one"""

    important: tuple[Rule, ...] = ()
    cap: int | None = None
    protected: tuple[Protected, ...] = ()
    free: tuple[Free, ...] = ()

    @property
    def effective_cap(self) -> int:
        return DEFAULT_CAP if self.cap is None else self.cap


def parse(text: str, file: str) -> tuple[Rubric, tuple[Problem, ...]]:
    """The rubric one REVIEW.md holds, and every line that breaks a structured section"""
    reader = _Reader(file)
    for section in sections(text):
        reader.read(section)
    problems = tuple(sorted(reader.problems, key=lambda problem: problem.line))
    return Rubric(tuple(reader.important), reader.cap, tuple(reader.protected), tuple(reader.free)), problems


class _Reader:
    """One file's sections read in order"""

    def __init__(self, file: str) -> None:
        self.file = file
        self.important: list[Rule] = []
        self.cap: int | None = None
        self.protected: list[Protected] = []
        self.free: list[Free] = []
        self.problems: list[Problem] = []
        self.first: dict[str, int] = {}  # the line each structured section, id and glob first stands on

    def fail(self, line: int, rule: str) -> None:
        self.problems.append(Problem(PurePosixPath(self.file), line, rule))

    def read(self, section: Section) -> None:
        name = section.title
        if name not in STRUCTURED:
            body = "\n".join(line for _, line in section.lines).strip("\n")
            if name is not None or body:
                self.free.append(Free(name, body, self.file))
            return
        if name in self.first:
            self.fail(section.line, f"a second ## {name} section; the first is on line {self.first[name]}")
            return
        self.first[name] = section.line
        lines = [(number, line) for number, line in section.lines if line.strip()]
        if name == NITS:
            self.nits(lines)
            return
        for number, line in lines:
            try:
                (self.rule if name == IMPORTANT else self.area)(number, line)
            except ShipmillError as exc:
                self.fail(number, str(exc))

    def rule(self, number: int, line: str) -> None:
        item = RULE.fullmatch(line)
        if item is None:
            raise ShipmillError("an Important item is one line `- I-n: <rule>`")
        found = RuleId.parse(item[1])
        first = self.first.setdefault(str(found), number)
        if first != number:
            raise ShipmillError(f"{found} is already used on line {first}; ids are unique")
        self.important.append(Rule(found, item[2].strip(), self.file))

    def area(self, number: int, line: str) -> None:
        item = PROTECTED_AREA.fullmatch(line)
        if item is None:
            raise ShipmillError("a Protected areas item is one line ``- `<glob>`: <why>``, the glob in backticks")
        found = Glob(item[1])
        first = self.first.setdefault(f"`{found}`", number)
        if first != number:
            raise ShipmillError(f"`{found}` is already listed on line {first}")
        self.protected.append(Protected(str(found), item[2].strip(), self.file))

    def nits(self, lines: Iterable[tuple[int, str]]) -> None:
        capped: int | None = None
        for number, line in lines:
            cap = CAP.fullmatch(line)
            if cap is None:
                if _NIT.fullmatch(line) is None:
                    self.fail(number, "Nits holds `- <nit>` items and at most one `cap: N` line")
                continue
            if capped is not None:
                self.fail(number, f"a second `cap:` line; Nits holds at most one, on line {capped}")
                continue
            capped = number
            value = cap[1].strip()
            if _CAP_VALUE.fullmatch(value) is None:
                self.fail(number, f"the Nits cap is a whole number, as `cap: 5`; got {value!r}")
                continue
            self.cap = int(value)


def merge(rubrics: Iterable[Rubric]) -> Rubric:
    """Rubrics in order, root first; the smallest cap any of them sets"""
    listed = list(rubrics)
    return Rubric(
        tuple(rule for r in listed for rule in r.important),
        min((r.cap for r in listed if r.cap is not None), default=None),
        tuple(area for r in listed for area in r.protected),
        tuple(free for r in listed for free in r.free),
    )
