"""The decisions log, `DECISIONS.md` or `docs/decisions.md`: its entries, `## D-7: <title>` with one
`- Name: value` line a field, and the active ones that cover a change's paths"""

import datetime as dt
import fnmatch
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from shipmill.domain.errors import ShipmillError

HEADING = re.compile(r"^## D-(\d+): (\S.*)$")
FIELD = re.compile(r"^- ([A-Z][a-z]+(?: [a-z]+)?): (\S.*)$")
REQUIRED = ("Decided", "Rule", "Why", "Applies to", "Enforced by")
OPTIONAL = ("Zone", "Supersedes", "Superseded by")
_ID = re.compile(r"D-[1-9][0-9]*")
CITED = re.compile(r"(?<![\w-])D-(\d+)(?!\d)")  # a D-n a text names
LOGS = ("DECISIONS.md", "docs/decisions.md")  # the log, the first that exists
DECIDED = re.compile(r"\d{4}-\d\d-\d\d, in [\w.-]+/[\w.-]+#\d+")
ZONE_LINE = re.compile(r"([a-z][a-z-]*) \(notify, veto until (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)\)")
UNTIL = "%Y-%m-%dT%H:%M:%SZ"
CONFLICT = re.compile(r"<{7}(?: .*)?|={7}|>{7}(?: .*)?")  # a line git leaves where a merge conflicted (#2916)
_SCOPE = re.compile(r"(?:`[^`]*`|\([^()]*\)|[^,`(]|[`(])+")  # up to a comma outside backticks and parentheses
_NOTE = re.compile(r"\s*\([^()]*\)$")
PREAMBLE = """# Decisions

Rules the maintainers settled, numbered in order. Triage designs and code reviews check
every change against the entries whose "Applies to" it touches. Change a rule by adding an
entry that supersedes it, never by editing an old one.
"""


@dataclass
class LogEntry:
    """One decision: its number, its title, the line its heading is on, and its fields by name"""

    number: int
    title: str
    line: int
    fields: dict[str, str] = field(default_factory=dict)

    @property
    def active(self) -> bool:
        return "Superseded by" not in self.fields

    def applies(self) -> list[str]:
        """The paths, globs and areas of Applies to, each without the backticks around it and the
        parenthesised note after it (#3063)"""
        return [scope for item in _SCOPE.findall(self.fields.get("Applies to", "")) if (scope := _bare(item))]


def _bare(item: str) -> str:
    text = item.strip()
    without = _NOTE.sub("", text)
    for one in (without, text):  # an area that is a note alone stays as it is written
        if one:
            quoted = len(one) > 2 and one[0] == one[-1] == "`" and "`" not in one[1:-1]
            return one[1:-1].strip() if quoted else one
    return text


def conflict_marker(line: str) -> str | None:
    """The problem with a line git left where a merge conflicted, in the log and in a spec alike (#3794), or
    None. Inside a code block too, where git leaves one as anywhere; an example of one is indented"""
    if CONFLICT.fullmatch(line) is None:
        return None
    return f"a git conflict marker, {line[:7]}; settle the conflict and take it out, or indent an example of one"


def parse(text: str) -> tuple[list[LogEntry], list[str]]:
    """The entries, and every format problem found"""
    entries: list[LogEntry] = []
    problems: list[str] = []
    for n, line in enumerate(text.splitlines(), 1):
        if (marker := conflict_marker(line)) is not None:
            problems.append(f"line {n}: {marker}")
            continue
        heading = HEADING.match(line)
        if heading:
            entries.append(LogEntry(int(heading.group(1)), heading.group(2).strip(), n))
            continue
        if line.startswith("## "):
            problems.append(f"line {n}: a heading that isn't '## D-<n>: <title>'")
            continue
        item = FIELD.match(line)
        if item and entries:
            name, value = item.group(1), item.group(2).strip()
            if name not in REQUIRED + OPTIONAL:
                problems.append(f"line {n}: D-{entries[-1].number} has an unknown field '{name}'")
            elif name in entries[-1].fields:
                problems.append(f"line {n}: D-{entries[-1].number} repeats '{name}'")
            else:
                entries[-1].fields[name] = value
        elif line.startswith("- ") and entries:
            problems.append(f"line {n}: D-{entries[-1].number} has a malformed field line")
    return entries, problems


def matches(entry: LogEntry, term: str) -> bool:
    """Whether the entry's Applies to covers the path, or a word of its text names the term"""
    for scope in entry.applies():
        if fnmatch.fnmatch(term, scope) or term.startswith(scope.rstrip("*").rstrip("/") + "/") or term == scope:
            return True
    if "/" in term or "." in term:
        return False
    text = f"{entry.title} {entry.fields.get('Rule', '')} {entry.fields.get('Applies to', '')}".lower()
    return term.lower() in text


@dataclass(frozen=True, slots=True)
class Candidate:
    """An active D-n whose Applies to covers a changed path. Whether the change departs from it is
    the session's to check: code can't tell, so it is never a zone"""

    decision: str
    title: str

    def __post_init__(self) -> None:
        if not _ID.fullmatch(self.decision):
            raise ShipmillError(f"a decision's id is D-n, got {self.decision!r}")


def candidates(log: str, paths: Sequence[str]) -> tuple[Candidate, ...]:
    """The log's active entries that cover one of the paths, by id"""
    found = [e for e in parse(log)[0] if e.active and any(matches(e, path) for path in paths)]
    return tuple(Candidate(f"D-{e.number}", e.title) for e in sorted(found, key=lambda e: e.number))


@dataclass(frozen=True, slots=True)
class Superseded:
    """The entry a decision gave way to, and the line of the log that says so"""

    by: str
    line: int


def states(text: str) -> dict[int, Superseded | None]:
    """Each D-n of the log to what superseded it, None when active"""
    entries, _ = parse(text)
    lines = text.splitlines()
    found: dict[int, Superseded | None] = {}
    for k, entry in enumerate(entries):
        end = entries[k + 1].line - 1 if k + 1 < len(entries) else len(lines)
        by = entry.fields.get("Superseded by")
        at = next((n for n in range(entry.line, end + 1) if lines[n - 1].startswith("- Superseded by:")), entry.line)
        found[entry.number] = None if by is None else Superseded(by, at)
    return found


def zone_problem(value: str, zones: Sequence[str]) -> str | None:
    """What is wrong with a Zone field's value, whose id is one of zones; None for nothing"""
    line = ZONE_LINE.fullmatch(value)
    if line is None:
        return "Zone must read '<zone id> (notify, veto until YYYY-MM-DDTHH:MM:SSZ)'"
    if line[1] not in zones:
        return f"Zone names no zone id '{line[1]}'; zone ids: {', '.join(zones)}"
    try:
        dt.datetime.strptime(line[2], UNTIL)
    except ValueError:
        return f"Zone's veto time {line[2]} is no date and time"
    return None


def check(entries: Sequence[LogEntry], zones: Sequence[str]) -> list[str]:
    """What is wrong across the entries: an id there twice, a missing field, a Decided that doesn't read, a
    Zone that names none of zones, and supersede links that don't agree both ways. A gap or another order is
    no problem: a number is reserved, and one whose branch was abandoned is never given back (spec 177)"""
    problems = []
    by_number: dict[int, LogEntry] = {}
    for entry in entries:
        first = by_number.setdefault(entry.number, entry)
        if first is not entry:
            problems.append(f"D-{entry.number} (line {entry.line}): the id is there twice, first on line {first.line}")
    for entry in entries:
        tag = f"D-{entry.number} (line {entry.line})"
        problems += [f"{tag}: missing '{name}'" for name in REQUIRED if name not in entry.fields]
        decided = entry.fields.get("Decided")
        if decided is not None and not DECIDED.fullmatch(decided):
            problems.append(f"{tag}: Decided must read 'YYYY-MM-DD, in owner/repo#N'")
        zone = entry.fields.get("Zone")
        wrong = zone_problem(zone, zones) if zone is not None else None
        if wrong is not None:
            problems.append(f"{tag}: {wrong}")
        for name, back in (("Supersedes", "Superseded by"), ("Superseded by", "Supersedes")):
            ref = entry.fields.get(name)
            if ref is None:
                continue
            other = by_number.get(number_of(ref) or 0)
            if other is None:
                problems.append(f"{tag}: {name} {ref} names no entry")
            elif other.fields.get(back) != f"D-{entry.number}":
                problems.append(f"{tag}: {name} {ref}, but {ref} lacks '{back}: D-{entry.number}'")
    return problems


def number_of(ref: str) -> int | None:
    """The n of a `D-n`; None for any other text"""
    return int(ref[2:]) if _ID.fullmatch(ref) else None


def render(entry: LogEntry) -> str:
    """The entry as the log holds it"""
    lines = [f"## D-{entry.number}: {entry.title}", ""]
    lines += [f"- {name}: {entry.fields[name]}" for name in REQUIRED + OPTIONAL if name in entry.fields]
    return "\n".join(lines) + "\n"


def addable(text: str, fields: Mapping[str, str], zones: Sequence[str]) -> list[LogEntry]:
    """The log's entries; refused when the log doesn't pass `check`, or it wouldn't with an entry of these fields"""
    entries, problems = parse(text)
    problems += check(entries, zones)
    if problems:
        raise ShipmillError(f"the log must pass check before an add: {problems[0]}")
    if not DECIDED.fullmatch(fields["Decided"]):
        raise ShipmillError("--source must be owner/repo#N and --date YYYY-MM-DD")
    supersedes = fields.get("Supersedes")
    if supersedes is not None:
        old = next((e for e in entries if e.number == number_of(supersedes)), None)
        if old is None:
            raise ShipmillError(f"--supersedes {supersedes} names no entry")
        if not old.active:
            raise ShipmillError(f"{supersedes} is already superseded by {old.fields['Superseded by']}")
    return entries


def appended(text: str, number: int, title: str, fields: Mapping[str, str]) -> str:
    """The text of a log the entry is `addable` to, with it at the end and the one its `Supersedes` names marked"""
    supersedes = fields.get("Supersedes")
    if supersedes is not None:
        entries = parse(text)[0]
        at = next(i for i, e in enumerate(entries) if e.number == number_of(supersedes))
        old = entries[at]
        lines = text.splitlines()
        end = entries[at + 1].line - 1 if at + 1 < len(entries) else len(lines)
        while end > old.line and not lines[end - 1].strip():
            end -= 1
        lines.insert(end, f"- Superseded by: D-{number}")
        text = "\n".join(lines) + "\n"
    return text.rstrip("\n") + "\n\n" + render(LogEntry(number, title, 0, dict(fields)))
