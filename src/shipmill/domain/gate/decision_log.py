"""The decisions log, `DECISIONS.md` or `docs/decisions.md`: its entries, `## D-7: <title>` with one
`- Name: value` line a field, and the active ones that cover a change's paths"""

import fnmatch
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from shipmill.domain.errors import ShipmillError

HEADING = re.compile(r"^## D-(\d+): (\S.*)$")
FIELD = re.compile(r"^- ([A-Z][a-z]+(?: [a-z]+)?): (\S.*)$")
REQUIRED = ("Decided", "Rule", "Why", "Applies to", "Enforced by")
OPTIONAL = ("Zone", "Supersedes", "Superseded by")
_ID = re.compile(r"D-[1-9][0-9]*")
CITED = re.compile(r"(?<![\w-])D-(\d+)(?!\d)")  # a D-n a text names
LOGS = ("DECISIONS.md", "docs/decisions.md")  # the log, the first that exists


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
        return [a.strip() for a in self.fields.get("Applies to", "").split(",") if a.strip()]


def parse(text: str) -> tuple[list[LogEntry], list[str]]:
    """The entries, and every format problem found"""
    entries: list[LogEntry] = []
    problems: list[str] = []
    for n, line in enumerate(text.splitlines(), 1):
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
