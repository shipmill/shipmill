"""Spec 129: how often each triage state was handed and read: a host's counts per repo and kind over a
window, and their sum over hosts. Lifted from `state_counts.py`; `commands.states` reads the
journals and the `--add` files, `views.states` prints the table. A `Source` is what `--json`
prints: repo names, host names, windows and counts alone, no number, title, note, item text,
session id or path (S-129-9)"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate_records import RETENTION
from shipmill.domain.grammar import HOST_NAME, KIND_NAME, SPAN, RepoName
from shipmill.domain.triage_states import states

UNSTATED = ("SPEC_UNSPLIT",)  # the walk's tier 6 kinds that are no triage state, by name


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


def utc(when: dt.datetime) -> str:
    return when.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")


def triage_rows() -> tuple[str, ...]:
    """S-129-8: every triage state of triage_state.py, in its table's order, then every kind of the
    walk's tier 6 that is no triage state"""
    return tuple(states()) + UNSTATED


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


def earliest(a: dt.datetime | None, b: dt.datetime | None) -> dt.datetime | None:
    return b if a is None else a if b is None else min(a, b)


def latest(a: dt.datetime | None, b: dt.datetime | None) -> dt.datetime | None:
    return b if a is None else a if b is None else max(a, b)


def summed(sources: Sequence[Source]) -> tuple[Summed, ...]:
    """Each repo once, in the order the sources name them, its counts summed over them"""
    found: dict[str, Summed] = {}
    for source in sources:
        for r in source.repos:
            was = found.get(r.repo.key, Summed(r.repo, (), None, None, (), {}))
            rows = dict(was.rows)
            for name, tally in r.kinds.items():
                rows[name] = rows.get(name, Tally()).plus(tally)
            found[r.repo.key] = Summed(
                was.repo,
                (*was.hosts, source.host),
                earliest(was.first, r.first),
                latest(was.last, r.last),
                was.samples if r.sample is None else (*was.samples, (source.host, r.sample)),
                rows,
            )
    return tuple(found.values())


def names(sources: Sequence[Source]) -> tuple[str, ...]:
    """S-129-8: the table's rows, every triage state and tier 6 kind first, then any other the
    records named, sorted"""
    fixed = triage_rows()
    more = sorted({name for s in sources for r in s.repos for name in r.kinds} - set(fixed))
    return fixed + tuple(more)


def label(r: Summed, across: bool) -> str:
    """A repo's name, with the hosts it was counted on when an --add file brought another host"""
    return f"{r.repo} (on {', '.join(str(h) for h in r.hosts)})" if across else str(r.repo)


def sampled(r: Summed, across: bool) -> str:
    where = (f" on {host}" if across else "" for host, _ in r.samples)
    return ("; " if across else ", ").join(
        f"one sample{on} at {utc(at)}" for on, (_, at) in zip(where, r.samples, strict=True)
    )


def rows(sources: Sequence[Source]) -> list[tuple[str, Tally, tuple[str, ...]]]:
    """Each row's counts summed over the repos, with the repos that had it, a sampled repo's
    read marked with its sample's time"""
    across, repos = len(sources) > 1, summed(sources)
    found = []
    for name in names(sources):
        total, had = Tally(), []
        for r in repos:
            tally = r.rows.get(name, Tally())
            total = total.plus(tally)
            if not tally.seen:
                continue
            mark = f" ({sampled(r, across)})" if r.samples and tally.reads else ""
            had.append(f"{label(r, across)}{mark}")
        found.append((name, total, tuple(had)))
    return found
