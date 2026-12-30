"""A spec file's format (specs 013, 024 and 106): `docs/specs/NNN-<slug>.md`, its title, its status and
`serves:` lines and its fixed sections, read whole with every problem found, and the rules over it: the
template's placeholders, the decisions it names, the goals it serves, and the terms it touches"""

import fnmatch
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePath

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision_log import Superseded, conflict_marker
from shipmill.domain.gate.same_spec import SECTIONS
from shipmill.domain.gate.spec_text import CRITERION, PROVEN_ID, STATUS
from shipmill.domain.grammar import GOAL_ID, SPEC_NAME
from shipmill.domain.items.pull_plan import QUALITY_BAR

NOT_SPECS = frozenset({"TEMPLATE.md", "README.md"})
LONGEST_SLUG = 240  # a file name holds 255 bytes, and the number, its hyphen and `.md` take 7 of them or more
DIRECTION = "docs/product.md"
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
TITLE = re.compile(r"^# S-(\d{3,}): (\S.*)$")
STATUSES = ("draft", "approved", "built", "stopped")
"""stopped (spec 106): its project was stopped; it needs no Verification and is never split"""
SERVES = re.compile(r"^serves:(.*)$")
FILLED_WHEN_APPROVED = ("Problem", "Behaviour", "Acceptance criteria", "Out of scope")
"""The sections an approved spec has filled in past the template's placeholders; a built spec has every one"""
DROPPED = re.compile(r"^dropped in (?:[\w.-]+/[\w.-]+)?#\d+\b")
"""A criterion dropped by a later change keeps its id and says so first: "dropped in #81, see S-007-5". It
needs no test, no build issue, and a Verification line such as "dropped in #81\""""
DECISION_ITEM = re.compile(r"^- D-(\d+)\b")
ISSUE_ITEM = re.compile(r"^- ((?:[\w.-]+/[\w.-]+)?#\d+)(?::[ \t]*(.*))?$")
ASSIGNED = re.compile(r"^S-(\d{3,})-(\d+)$")
UNASSIGNED = "is in no build issue under Issues"
ID = re.compile(r"(?:S-)?(\d+)")

type ProblemSink = Callable[[int, str], None]
"""Takes one problem at a line of the spec being parsed"""


@dataclass
class Criterion:
    number: int
    text: str
    line: int
    end: int = 0  # its last line, past the first when it wraps

    def __post_init__(self) -> None:
        self.end = self.end or self.line

    @property
    def dropped(self) -> bool:
        return DROPPED.match(self.text) is not None


@dataclass
class BuildIssue:
    ref: str  # owner/repo#N or #N
    criteria: list[int]  # the criterion numbers it delivers
    line: int


@dataclass
class Spec:
    path: PurePath
    number: int
    slug: str
    title: str = ""
    status: str = ""
    status_line: int = 0
    serves: str | None = None  # the text after "serves:", None without the line
    serves_line: int = 0
    sections: dict[str, list[tuple[int, str]]] = field(default_factory=dict)
    criteria: list[Criterion] = field(default_factory=list)
    decisions: list[tuple[int, int]] = field(default_factory=list)  # (D-n, line)
    issues: list[BuildIssue] = field(default_factory=list)

    @property
    def id(self) -> str:
        return f"S-{self.number:03d}"

    def text(self, section: str) -> str:
        return "\n".join(line for _, line in self.sections.get(section, []))


def is_spec(name: str) -> bool:
    """Whether a file name is a spec's, `NNN-<slug>.md`"""
    return SPEC_NAME.fullmatch(name) is not None


def spec_number(wanted: str) -> int:
    """The number of a spec named as NNN, 7, or S-007"""
    found = ID.fullmatch(wanted)
    if found is None:
        raise ShipmillError(f"a spec is named NNN, 7, or S-007, got {wanted!r}")
    return int(found.group(1))


def parse(path: PurePath, text: str) -> tuple[Spec | None, list[str]]:
    """The spec at path whose file holds text, and every format problem found in it; None for a file that
    isn't named as a spec"""
    if not is_spec(path.name):
        return None, [f"{path}: not named NNN-<slug>.md (lowercase words joined by '-')"]
    number, _, slug = path.stem.partition("-")
    spec = Spec(path, int(number), slug)
    problems: list[str] = []

    def problem(line: int, message: str) -> None:
        problems.append(f"{path}:{line}: {message}")

    current: str | None = None
    seen: list[str] = []
    for n, line in enumerate(text.splitlines(), 1):
        if (marker := conflict_marker(line)) is not None:
            problem(n, marker)
            continue
        if line.startswith("## "):
            current = line[3:].strip()
            if current not in SECTIONS:
                problem(n, f"unknown section '{current}'; a spec has: {', '.join(SECTIONS)}")
            elif current in seen:
                problem(n, f"repeats the section '{current}'")
            seen.append(current)
            spec.sections.setdefault(current, [])
            continue
        if current is None:
            title = TITLE.match(line)
            status = STATUS.match(line)
            serves = SERVES.match(line)
            if serves and spec.serves is None and spec.status_line and n == spec.status_line + 1:
                spec.serves, spec.serves_line = serves.group(1).strip(), n
            elif serves:
                problem(n, "a 'serves:' line goes right after the status line, once")
            elif title and not spec.title:
                spec.title = title.group(2).strip()
                if int(title.group(1)) != spec.number:
                    problem(n, f"the title says S-{title.group(1)}, the file name {spec.id}")
            elif status and spec.title and not spec.status:
                spec.status, spec.status_line = status.group(1), n
                if spec.status not in STATUSES:
                    problem(n, f"status must be one of {', '.join(STATUSES)}, got '{spec.status}'")
            elif line.strip():
                problem(n, f"expected '# {spec.id}: <title>' and then the sections")
            continue
        spec.sections[current].append((n, line))
        wrapped = current == "Acceptance criteria" and spec.criteria and spec.criteria[-1].end == n - 1
        if line.startswith("# "):
            problem(n, "a second title line")
        elif line.startswith("- "):
            item(spec, current, n, line, problem)
        elif wrapped and line[:1] in (" ", "\t") and line.strip():
            # A criterion wrapped onto an indented line goes on
            spec.criteria[-1].text += " " + line.strip()
            spec.criteria[-1].end = n
    if not spec.title:
        problem(1, f"no title line '# {spec.id}: <title>'")
    if not spec.status:
        problem(1, f"no status line ('status: {'|'.join(STATUSES)}') after the title")
    if spec.status == "built":
        if not spec.issues:
            problem(1, "built, but lists no build issues")
        verified = {
            int(m.group(2)) for m in PROVEN_ID.finditer(spec.text("Verification")) if int(m.group(1)) == spec.number
        }
        for criterion in spec.criteria:
            if criterion.number not in verified:
                problem(1, f"built, but Verification doesn't name {spec.id}-{criterion.number}")
    for section in SECTIONS:
        if section not in seen and not (section == "Verification" and spec.status == "stopped"):
            problem(1, f"missing the section '{section}'")
    # a stopped spec may leave Verification out (spec 106); the rest keep their order
    wanted = [s for s in SECTIONS if s in seen] if spec.status == "stopped" else list(SECTIONS)
    if len(seen) == len(wanted) and set(seen) == set(wanted) and seen != wanted:
        problem(1, f"sections out of order; a spec has: {', '.join(SECTIONS)}")
    if "Acceptance criteria" in seen and not spec.criteria:
        problem(1, "no acceptance criteria")
    for expected, criterion in enumerate(spec.criteria, 1):
        if criterion.number != expected:
            problem(criterion.line, f"expected {spec.id}-{expected}; criterion ids run 1..n in order")
    none = [n for n, line in spec.sections.get("Decisions relied on", []) if line.strip() == "- none"]
    if none and spec.decisions:
        problem(none[0], "'- none' next to named decisions")
    check_assignment(spec, problem)
    return spec, problems


def item(spec: Spec, section: str, n: int, line: str, problem: ProblemSink) -> None:
    """One list item of a section that has a fixed item format"""
    if section == "Acceptance criteria":
        criterion = CRITERION.match(line)
        if criterion is None:
            problem(n, f"a criterion must read '- {spec.id}-<k>: <statement>'")
        elif int(criterion.group(1)) != spec.number:
            problem(n, f"criterion S-{criterion.group(1)}-{criterion.group(2)} in spec {spec.id}")
        else:
            spec.criteria.append(Criterion(int(criterion.group(2)), criterion.group(3).strip(), n))
    elif section == "Decisions relied on":
        decision = DECISION_ITEM.match(line)
        if decision:
            spec.decisions.append((int(decision.group(1)), n))
        elif line.strip() != "- none":
            problem(n, "a decision must read '- D-<n>' (a title may follow), or '- none'")
    elif section == "Issues":
        build_issue(spec, n, line, problem)


def build_issue(spec: Spec, n: int, line: str, problem: ProblemSink) -> None:
    """One line of the Issues section: a build issue and the criteria it delivers"""
    match = ISSUE_ITEM.match(line.strip())
    if match is None:
        problem(n, f"an issue must read '- owner/repo#N: {spec.id}-1, {spec.id}-2' (or '- #N: ...')")
        return
    numbers = []
    for name in (match.group(2) or "").split(","):
        if not name.strip():
            continue
        criterion = ASSIGNED.match(name.strip())
        if criterion is None:
            problem(n, f"{name.strip()!r} is not a criterion id; list them as {spec.id}-1, {spec.id}-2")
        elif int(criterion.group(1)) != spec.number:
            problem(n, f"names {name.strip()}, a criterion of another spec than {spec.id}")
        else:
            numbers.append(int(criterion.group(2)))
    spec.issues.append(BuildIssue(match.group(1), numbers, n))


def check_assignment(spec: Spec, problem: ProblemSink) -> None:
    """Once an approved or built spec lists its build issues, each criterion is delivered by
    exactly one of them. An approved spec with no build issues yet hasn't been split"""
    if spec.status not in ("approved", "built") or not spec.issues:
        return
    known = {c.number for c in spec.criteria}
    owner: dict[int, str] = {}
    refs: set[str] = set()
    for issue in spec.issues:
        if issue.ref in refs:
            problem(issue.line, f"lists {issue.ref} twice")
        refs.add(issue.ref)
        if not issue.criteria:
            problem(issue.line, f"{issue.ref} names no criteria; write '- {issue.ref}: {spec.id}-1, ...'")
        for number in issue.criteria:
            if number not in known:
                problem(issue.line, f"{issue.ref} names {spec.id}-{number}, which the spec lacks")
            elif number in owner:
                problem(issue.line, f"{spec.id}-{number} is in both {owner[number]} and {issue.ref}")
            else:
                owner[number] = issue.ref
    for criterion in spec.criteria:
        if criterion.number not in owner and not criterion.dropped:
            problem(criterion.line, f"{spec.id}-{criterion.number} {UNASSIGNED}")


def placeholders(text: str, spec_id: str) -> dict[str, list[list[str]]]:
    """Each section's placeholder paragraphs in the template text (runs of non-blank
    lines, S-NNN read as the spec's id), past a bare "- none", which is a real answer"""
    found: dict[str, list[list[str]]] = {}
    current: str | None = None
    paragraph: list[str] = []

    def close() -> None:
        if current in SECTIONS and paragraph and paragraph != ["- none"]:
            found.setdefault(current, []).append(list(paragraph))
        paragraph.clear()

    for line in text.replace("S-NNN", spec_id).splitlines():
        if line.startswith("## "):
            close()
            current = line[3:].strip()
        elif line.strip():
            paragraph.append(line.rstrip())
        else:
            close()
    close()
    return found


def placeholder_problems(spec: Spec, template_text: str) -> list[str]:
    """A placeholder paragraph of the template left word for word in a section the
    spec's status says is filled in"""
    if spec.status == "approved":
        sections: tuple[str, ...] = FILLED_WHEN_APPROVED
    elif spec.status == "built":
        sections = SECTIONS
    else:
        return []
    problems = []
    for section, paragraphs in placeholders(template_text, spec.id).items():
        if section not in sections:
            continue
        lines = spec.sections.get(section, [])
        body = [line.rstrip() for _, line in lines]
        for paragraph in paragraphs:
            at = next(
                (i for i in range(len(body) - len(paragraph) + 1) if body[i : i + len(paragraph)] == paragraph), None
            )
            if at is not None:
                problems.append(
                    f"{spec.path}:{lines[at][0]}: {spec.status}, but '{section}' still holds the template's "
                    f"placeholder: {paragraph[0]}"
                )
    return problems


def repeated(specs: Sequence[Spec]) -> list[str]:
    """Each spec whose number an earlier one has"""
    problems = []
    numbers: dict[int, PurePath] = {}
    for spec in specs:
        if spec.number in numbers:
            problems.append(f"{spec.path}: {spec.id} is also {numbers[spec.number]}")
        numbers.setdefault(spec.number, spec.path)
    return problems


def check_decisions(specs: Sequence[Spec], log: Mapping[int, Superseded | None] | None) -> list[str]:
    """Each decision a spec relies on that the log, each D-n to what superseded it, lacks or marks
    superseded; log is None without one"""
    problems = []
    for spec in specs:
        for number, line in spec.decisions:
            where = f"{spec.path}:{line}"
            if log is None:
                problems.append(f"{where}: names D-{number}, but there is no decisions log")
            elif number not in log:
                problems.append(f"{where}: names D-{number}, which the decisions log lacks")
            elif (gone := log[number]) is not None:
                problems.append(f"{where}: names D-{number}, superseded by {gone.by}")
    return problems


def check_serves(specs: Sequence[Spec], ids: frozenset[str] | None, ended: frozenset[str] = frozenset()) -> list[str]:
    """With a direction, every spec not yet built names the goals it serves, G-n ids the
    direction lists or `quality bar`, and a draft or approved one no goal in ended, the goals
    recorded as met or dropped (S-106-3); a built spec, and any spec without a direction, passes"""
    if ids is None:
        return []
    problems = []
    for spec in specs:
        if spec.status == "built":
            continue
        if spec.serves is None:
            problems.append(
                f"{spec.path}:{spec.status_line or 1}: no 'serves:' line after the status; name the goals it "
                f"serves from {DIRECTION} ('serves: G-1, G-2') or 'serves: {QUALITY_BAR}'"
            )
            continue
        where = f"{spec.path}:{spec.serves_line}"
        names = [name.strip() for name in spec.serves.split(",")]
        if names == [QUALITY_BAR]:
            continue
        if not all(names):
            problems.append(f"{where}: 'serves:' names goal ids separated by commas, or '{QUALITY_BAR}' alone")
            continue
        for name in names:
            if GOAL_ID.fullmatch(name) is None:
                problems.append(f"{where}: serves {name!r}; a spec serves goal ids (G-n) or '{QUALITY_BAR}' alone")
            elif name not in ids:
                problems.append(f"{where}: serves {name}, which {DIRECTION} doesn't list")
            elif name in ended and spec.status in ("draft", "approved"):
                problems.append(
                    f"{where}: serves {name}, which {DIRECTION} records as met or dropped; a spec still "
                    f"{spec.status} serves only a goal still open (spec 106)"
                )
    return problems


def touches(spec: Spec, term: str) -> bool:
    """Whether the Behaviour names the path, or a glob or folder over it, in backticks, or holds the term"""
    behaviour = spec.text("Behaviour")
    for token in re.findall(r"`([^`]+)`", behaviour):
        if term == token or fnmatch.fnmatch(term, token) or term.startswith(token.rstrip("*").rstrip("/") + "/"):
            return True
    return term.lower() in behaviour.lower()


def filled(template: str, number: int, title: str, where: str) -> str:
    """The template's text as the spec of that number and title; where names the template's file"""
    for placeholder in ("S-NNN", "<title>"):
        if placeholder not in template:
            raise ShipmillError(f"{where} lacks the placeholder {placeholder!r}")
    return template.replace("S-NNN", f"S-{number:03d}").replace("<title>", title)


def numbers_beside(names: Sequence[str], slug: str, directory: str) -> frozenset[int]:
    """The numbers of the specs of a folder that holds the files named; refused when it can't take a spec of the slug"""
    if SLUG.fullmatch(slug) is None:
        raise ShipmillError(f"slug must be lowercase words joined by '-', got {slug!r}")
    if len(slug) > LONGEST_SLUG:
        raise ShipmillError(f"slug must be {LONGEST_SLUG} characters or fewer, got {len(slug)}")
    taken = {name: name.removesuffix(".md").partition("-") for name in sorted(names) if is_spec(name)}
    clash = next((name for name, (_, _, used) in taken.items() if used == slug), None)
    if clash is not None:
        raise ShipmillError(f"{directory}/{clash} already has the slug {slug!r}")
    return frozenset(int(head) for head, _, _ in taken.values())


def file_name(number: int, slug: str) -> str:
    """The name of the spec's file"""
    return f"{number:03d}-{slug}.md"
