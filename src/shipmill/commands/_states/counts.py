"""Spec 129: how often each triage state was handed and read: the types of a host's counts per repo
and kind over a window, and of their sum over hosts. Lifted from `state_counts.py`;
`commands.states` reads the journals and the `--add` files, `views.states` sums them and prints
the table (spec 170 section 4). A `Source` is what `--json` prints: repo names, host names,
windows and counts alone, no number, title, note, item text, session id or path (S-129-9)"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import RETENTION
from shipmill.domain.grammar import HOST_NAME, KIND_NAME, SPAN, RepoName


@dataclass(frozen=True, slots=True)
class Host:
    """S-129-9: the name of the host a source's counts come from, never a path"""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or HOST_NAME.fullmatch(self.value) is None:
            raise ShipmillError(f"a host name is letters, digits, '.', '_' and '-'; got {self.value!r}")

    def __str__(self) -> str:
        return self.value


def _days(span: dt.timedelta) -> int:
    return span // dt.timedelta(days=1)


@dataclass(frozen=True, slots=True)
class Window:
    """S-129-6: --since, `<n>d` or `<n>h` back from now, from 1 hour to the journals' retention"""

    text: str
    span: dt.timedelta

    def __post_init__(self) -> None:
        if not dt.timedelta(hours=1) <= self.span <= RETENTION:
            raise _past_retention(self.text)

    def __str__(self) -> str:
        return self.text

    @classmethod
    def parse(cls, text: str) -> Window:
        found = SPAN.fullmatch(text)
        if found is None:
            raise ShipmillError(f"--since {text!r} is not a span: use <N>d or <N>h, from 1h to 30d")
        most = RETENTION // dt.timedelta(hours=1)
        if len(found.group(1)) > len(str(most)):  # refused before int() meets its digit limit
            raise _past_retention(text)
        hours = int(found.group(1)) * (1 if found.group(2) == "h" else 24)
        if hours > most:  # refused before a timedelta of it can overflow
            raise _past_retention(text)
        return cls(text, dt.timedelta(hours=hours))


def _past_retention(text: str) -> ShipmillError:
    return ShipmillError(
        f"--since {text} reaches past the journals' retention: ticks.jsonl and sessions.jsonl keep"
        f" {_days(RETENTION)} days (D-122), so the records it asks for are gone; pass at most"
        f" {_days(RETENTION)}d"
    )


@dataclass(frozen=True, slots=True)
class Tally:
    """One row's counts in one repo or summed: its hands (sessions), those without subjects, the
    subjects its hands named, the reads (walks whose states had it), and the most open issues
    one read put in it"""

    hands: int = 0
    no_subjects: int = 0
    subjects: int = 0
    reads: int = 0
    peak: int = 0

    def __post_init__(self) -> None:
        values = (self.hands, self.no_subjects, self.subjects, self.reads, self.peak)
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in values) or self.no_subjects > self.hands:
            raise ValueError(
                "a tally's counts are whole numbers, 0 or more, its hands without subjects at most its hands"
            )

    def plus(self, other: Tally) -> Tally:
        return Tally(
            self.hands + other.hands,
            self.no_subjects + other.no_subjects,
            self.subjects + other.subjects,
            self.reads + other.reads,
            max(self.peak, other.peak),
        )

    def hand(self, subjects: int) -> Tally:
        return self.plus(Tally(1, 0 if subjects else 1, subjects))

    def read(self, count: int) -> Tally:
        return self.plus(Tally(reads=1, peak=count))

    @property
    def seen(self) -> bool:
        return self.hands > 0 or self.reads > 0


@dataclass(frozen=True, slots=True)
class RepoCount:
    """One repo's counts over the window, by row: the first and last record it counted (ticks.jsonl
    lines and sessions.jsonl sessions), None with none, and the sample its reads came from"""

    repo: RepoName
    first: dt.datetime | None
    last: dt.datetime | None
    sample: dt.datetime | None
    kinds: Mapping[str, Tally]

    def __post_init__(self) -> None:
        for name in self.kinds:
            if KIND_NAME.fullmatch(name) is None:  # anything else might be an item's text (S-129-9)
                raise ShipmillError(f"{self.repo}: a row named {name!r} is no kind name, so states won't print it")


@dataclass(frozen=True, slots=True)
class Source:
    """One host's counts over its window: each repo counted from that host's records, and each repo
    named there that has no records on it"""

    host: Host
    window: Window
    since: dt.datetime
    until: dt.datetime
    repos: tuple[RepoCount, ...]
    missing: tuple[RepoName, ...]


@dataclass(frozen=True, slots=True)
class Summed:
    """S-129-10: one repo's counts summed over every source that counted it, with their hosts, the
    first and last record any of them counted, and the hosts whose reads came from a sample"""

    repo: RepoName
    hosts: tuple[Host, ...]
    first: dt.datetime | None
    last: dt.datetime | None
    samples: tuple[tuple[Host, dt.datetime], ...]
    rows: Mapping[str, Tally]
