"""The decisions log: its entries, `## D-7: <title>` with one `- Name: value` line a field, and the active ones that
cover a change's paths. It is one file, `DECISIONS.md` or `docs/decisions.md`, or the folder `docs/decisions/` with a
file for each entry, `D-7.md` (spec 177 section 4)"""

import datetime as dt
import fnmatch
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from shipmill.domain.errors import ShipmillError

HEADING = re.compile(r"^## D-(\d+): (\S.*)$")
FIELD = re.compile(r"^- ([A-Z][a-z]+(?: [a-z]+)?): (\S.*)$")
REQUIRED = ("Decided", "Rule", "Why", "Applies to", "Enforced by")
OPTIONAL = ("Zone", "Supersedes", "Superseded by")
_ID = re.compile(r"D-[1-9][0-9]*")
CITED = re.compile(r"(?<![\w-])D-(\d+)(?!\d)")  # a D-n a text names
LOGS = ("DECISIONS.md", "docs/decisions.md")  # the log as one file, the first that exists
FOLDER = "docs/decisions"  # the log as a file for each entry, when it holds one
NO_LOG = f"no {' or '.join(LOGS)}, and no {FOLDER}/D-<n>.md"
_ENTRY_FILE = re.compile(r"D-([1-9][0-9]*)\.md")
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


def page(folder: str) -> str:
    """The page beside a log that is a folder, which holds no entry"""
    return f"""# Decisions

Rules the maintainers settled, each in a file of its own in [{folder}/]({folder}/), named by its number:
`{folder}/D-<n>.md`. Triage designs and code reviews check every change against the entries whose
"Applies to" it touches. Change a rule by adding an entry that supersedes it, never by editing an old one.
"""


def entry_number(path: str) -> int | None:
    """The n of an entry's own file, `D-<n>.md`; None for any other file"""
    named = _ENTRY_FILE.fullmatch(PurePosixPath(path).name)
    return None if named is None else int(named[1])


def by_number(paths: Iterable[str]) -> tuple[str, ...]:
    """The entries' own files among the paths, by number"""
    return tuple(sorted((path for path in paths if entry_number(path)), key=lambda path: entry_number(path) or 0))


def log_files(paths: Iterable[str]) -> tuple[str, ...]:
    """The files of a tree's log, out of all its paths: the folder's entries, else the single file, if any"""
    known = frozenset(paths)
    own = by_number(path for path in known if PurePosixPath(path).parent.as_posix() == FOLDER)
    return own or tuple(path for path in LOGS if path in known)[:1]


@dataclass
class LogEntry:
    """One decision: its number, its title, the line its heading is on, its fields by name, and the file it is in"""

    number: int
    title: str
    line: int
    fields: dict[str, str] = field(default_factory=dict)
    file: str = ""

    @property
    def at(self) -> str:
        """Its heading's place in the log"""
        return _place(self.file, self.line)

    @property
    def active(self) -> bool:
        return "Superseded by" not in self.fields

    def applies(self) -> list[str]:
        """The paths, globs and areas of Applies to, each without the backticks around it and the
        parenthesised note after it (#3063)"""
        return [scope for item in _SCOPE.findall(self.fields.get("Applies to", "")) if (scope := _bare(item))]


def _place(file: str, line: int) -> str:
    """A line of the log as a problem names it, with its file when the log is a folder"""
    return f"line {line}" if entry_number(file) is None else f"{PurePosixPath(file).name} line {line}"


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


def parse(text: str, file: str = "") -> tuple[list[LogEntry], list[str]]:
    """The entries of a file of the log, and every format problem found"""
    entries: list[LogEntry] = []
    problems: list[str] = []
    for n, line in enumerate(text.splitlines(), 1):
        at = _place(file, n)
        if (marker := conflict_marker(line)) is not None:
            problems.append(f"{at}: {marker}")
            continue
        heading = HEADING.match(line)
        if heading:
            entries.append(LogEntry(int(heading.group(1)), heading.group(2).strip(), n, file=file))
            continue
        if line.startswith("## "):
            problems.append(f"{at}: a heading that isn't '## D-<n>: <title>'")
            continue
        item = FIELD.match(line)
        if item and entries:
            name, value = item.group(1), item.group(2).strip()
            if name not in REQUIRED + OPTIONAL:
                problems.append(f"{at}: D-{entries[-1].number} has an unknown field '{name}'")
            elif name in entries[-1].fields:
                problems.append(f"{at}: D-{entries[-1].number} repeats '{name}'")
            else:
                entries[-1].fields[name] = value
        elif line.startswith("- ") and entries:
            problems.append(f"{at}: D-{entries[-1].number} has a malformed field line")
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
    """The entry a decision gave way to, and the line of the log that says so, in the file it is in"""

    by: str
    line: int
    file: str = ""


def states(text: str, file: str = "") -> dict[int, Superseded | None]:
    """Each D-n of a file of the log to what superseded it, None when active"""
    entries, _ = parse(text, file)
    lines = text.splitlines()
    found: dict[int, Superseded | None] = {}
    for k, entry in enumerate(entries):
        end = entries[k + 1].line - 1 if k + 1 < len(entries) else len(lines)
        by = entry.fields.get("Superseded by")
        at = next((n for n in range(entry.line, end + 1) if lines[n - 1].startswith("- Superseded by:")), entry.line)
        found[entry.number] = None if by is None else Superseded(by, at, file)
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


@dataclass(frozen=True, slots=True)
class DecisionLog:
    """A repo's log: its path, the file's or the folder's, and each file's text by its path, the one file or each
    entry's own by number. others are the files beside a folder that may hold an entry all the same: the page, and
    a file of the folder whose name is no entry's"""

    path: str
    files: Mapping[str, str]
    folder: bool = False
    others: Mapping[str, str] = field(default_factory=dict)

    def read(self) -> tuple[list[LogEntry], list[str]]:
        """Every entry, and every format problem found"""
        found = [parse(text, path) for path, text in self.files.items()]
        return [e for entries, _ in found for e in entries], [p for _, problems in found for p in problems]

    def states(self) -> dict[int, Superseded | None]:
        """Each D-n to what superseded it, None when active"""
        return {n: state for path, text in self.files.items() for n, state in states(text, path).items()}

    def problems(self, zones: Sequence[str]) -> list[str]:
        """What is wrong with the log: a file's format, an entry in the wrong file, and what `check` finds"""
        entries, problems = self.read()
        if self.folder:
            problems += [p for path, text in self.files.items() if (p := _misfiled(path, text)) is not None]
            problems += [
                f"{path} holds {_ids(held)}, in a log of a file for each entry: move each to {self.path}/D-<n>.md"
                for path, text in self.others.items()
                if (held := parse(text)[0])
            ]
        return problems + check(entries, zones)


def _ids(entries: Sequence[LogEntry]) -> str:
    return ", ".join(f"D-{entry.number}" for entry in entries)


def _misfiled(path: str, text: str) -> str | None:
    """What is wrong with an entry's own file, which holds the entry its name says and no other"""
    held = parse(text)[0]
    name = PurePosixPath(path).name
    if not held:
        return f"{name} holds no entry"
    if len(held) > 1:
        return f"{name} holds {len(held)} entries, {_ids(held)}: each needs a file of its own"
    if held[0].number != entry_number(path):
        return f"{name} holds D-{held[0].number}, whose file is D-{held[0].number}.md"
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
            problems.append(f"D-{entry.number} ({entry.at}): the id is there twice, first on {first.at}")
    for entry in entries:
        tag = f"D-{entry.number} ({entry.at})"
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


def addable(log: DecisionLog, fields: Mapping[str, str], zones: Sequence[str]) -> list[LogEntry]:
    """The log's entries; refused when the log doesn't pass `check`, or it wouldn't with an entry of these fields"""
    entries = log.read()[0]
    problems = log.problems(zones)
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


def appended(log: DecisionLog, number: int, title: str, fields: Mapping[str, str]) -> dict[str, str]:
    """The files that change, by path, when an entry the log is `addable` to is added: its own, or the single file
    with it at the end, and the one its `Supersedes` names marked"""
    entry = render(LogEntry(number, title, 0, dict(fields)))
    old = number_of(fields.get("Supersedes", ""))
    marked = {}
    if old is not None:
        path = next(e.file for e in log.read()[0] if e.number == old)
        marked[path] = _superseded(log.files[path], old, number)
    if log.folder:
        return {f"{log.path}/D-{number}.md": entry, **marked}
    text = marked.get(log.path, log.files[log.path])
    return {log.path: text.rstrip("\n") + "\n\n" + entry}


def _superseded(text: str, old: int, by: int) -> str:
    """A file of the log with `Superseded by` at the end of the entry"""
    entries = parse(text)[0]
    at = next(i for i, e in enumerate(entries) if e.number == old)
    first = entries[at].line
    lines = text.splitlines()
    end = entries[at + 1].line - 1 if at + 1 < len(entries) else len(lines)
    while end > first and not lines[end - 1].strip():
        end -= 1
    lines.insert(end, f"- Superseded by: D-{by}")
    return "\n".join(lines) + "\n"


def pieces(text: str) -> tuple[str, dict[int, str]]:
    """A single-file log cut up: its text before the first entry, and each entry by its number, both as they are
    written but for the blank lines that part one from the next"""
    lines = text.splitlines(keepends=True)
    entries = parse(text)[0]
    if not entries:
        return text, {}
    starts = [entry.line - 1 for entry in entries]
    ends = [*starts[1:], len(lines)]
    return _trimmed(lines[: starts[0]]), {
        e.number: _trimmed(lines[a:b]) for e, a, b in zip(entries, starts, ends, strict=True)
    }


def _trimmed(lines: Sequence[str]) -> str:
    end = len(lines)
    while end and not lines[end - 1].strip():
        end -= 1
    return "".join(lines[:end])
