"""Spec 129: how often each triage state is read and handed, `shipmill states`.

It reads only the records each gate already keeps in its state directory on this host:
`ticks.jsonl` and `sessions.jsonl` (spec 113, kept 30 days by D-122) and, when no tick line in the
window kept a `states` key (S-129-1), the readings of `snapshot.json` as one sample. A hand is a
session a LAUNCH line started, its `session` and each of its `launches`; the line's own session
takes the numbers its findings name as its subjects. A session `sessions.jsonl` holds that no
LAUNCH line in the window started is a hand without subjects. A read is a tick line's `states`.
The table has a row per triage state of `triage_state.py`, then each tier 6 kind of the walk's
`TIERS` that is no triage state, then each kind a hand fell to tier 6 unplaced with, and each state
a read named that the table no longer has. It writes nothing and asks GitHub nothing, and no
path, number, title, note, item text or session id reaches its output."""

import datetime as dt
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from shipmill import history, triage_states
from shipmill.deprecations_report import RepoName
from shipmill.errors import ReleaseError
from shipmill.findings import ISSUES, TRIAGE_STATE
from shipmill.gate import Action
from shipmill.snapshot import SNAPSHOT, TIER_6_KEYS, state_counts
from shipmill.walk import TIERS

DEFAULT_SINCE = "30d"  # the journals' retention, D-122
SPAN = re.compile(r"([1-9][0-9]*)([hd])")  # ASCII digits alone: \d takes `1٠d` as 10 days
READ_KEY = TIER_6_KEYS[3]  # snapshot.json's `read`: when tier 6 was last read, in full or patched
LAUNCH = Action.LAUNCH.value
TIER_6 = 6  # the tier that hands triage states, and the one a kind no tier names falls to
HEADS = ("STATE", "HANDS", "NO SUBJECTS", "SUBJECTS", "READS", "PEAK", "REPOS")


def _days(span: dt.timedelta) -> int:
    return span // dt.timedelta(days=1)


@dataclass(frozen=True, slots=True)
class Window:
    """S-129-6: --since, `<n>d` or `<n>h` back from now, from 1 hour to the journals' retention"""

    text: str
    span: dt.timedelta

    def __post_init__(self) -> None:
        if not dt.timedelta(hours=1) <= self.span <= history.RETENTION:
            raise _past_retention(self.text)

    @classmethod
    def parse(cls, text: str) -> Window:
        found = SPAN.fullmatch(text)
        if found is None:
            raise ReleaseError(f"--since {text!r} is not a span: use <N>d or <N>h, from 1h to 30d")
        most = history.RETENTION // dt.timedelta(hours=1)
        if len(found.group(1)) > len(str(most)):  # refused before int() meets its digit limit
            raise _past_retention(text)
        hours = int(found.group(1)) * (1 if found.group(2) == "h" else 24)
        if hours > most:  # refused before a timedelta of it can overflow
            raise _past_retention(text)
        return cls(text, dt.timedelta(hours=hours))


def _past_retention(text: str) -> ReleaseError:
    return ReleaseError(
        f"--since {text} reaches past the journals' retention: ticks.jsonl and sessions.jsonl keep"
        f" {_days(history.RETENTION)} days (D-122), so the records it asks for are gone; pass at most"
        f" {_days(history.RETENTION)}d"
    )


@dataclass(frozen=True, slots=True)
class Tally:
    """One row's counts in one repo or summed: its hands (sessions), those without subjects, the
    subjects its hands named, the reads (walks whose states had it), and the most open issues
    one read put in it"""

    hands: int = 0
    bare: int = 0
    subjects: int = 0
    reads: int = 0
    peak: int = 0

    def __post_init__(self) -> None:
        values = (self.hands, self.bare, self.subjects, self.reads, self.peak)
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in values) or self.bare > self.hands:
            raise ValueError(
                "a tally's counts are whole numbers, 0 or more, its hands without subjects at most its hands"
            )

    def plus(self, other: Tally) -> Tally:
        return Tally(
            self.hands + other.hands,
            self.bare + other.bare,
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


def triage_rows() -> tuple[str, ...]:
    """S-129-8: every triage state of triage_state.py, in its table's order, then every tier 6
    kind of TIERS that is no triage state (SPEC_UNSPLIT), by name"""
    states = tuple(triage_states.states())
    tier_6 = (k.removeprefix(f"{ISSUES} ") for k in TIERS[TIER_6])
    return states + tuple(n for n in tier_6 if n not in states)


def row_of(item: str | None) -> str | None:
    """S-129-2: the row a hand of item counts in: its triage state, or tier 6 kind's name, for an
    `ISSUES <STATE> ...` item; the triage state a watch row hands, as triage_state.py's table names
    its row (`VETOED #12` hands VETOED, `AGENT_DRAFT #40` AGENT_DRAFT); or the kind of an item no
    tier names, which fell to tier 6: its state's name for an ISSUES one, so a state merged away
    keeps one row for its hands and its reads; None for an item of another tier's watch row that
    hands no triage state (G-23's check names triage states alone), or none"""
    if item is None or not item.strip():
        return None
    words = item.split()
    issues = words[0] == ISSUES and len(words) > 1 and TRIAGE_STATE.fullmatch(words[1]) is not None
    kind = f"{ISSUES} {words[1]}" if issues else words[0]
    if issues and (words[1] in triage_states.states() or kind in TIERS[TIER_6]):
        return words[1]
    handed = {s.row: s.name for s in triage_states.states().values() if s.row is not None and s.row != ISSUES}
    if not issues and kind in handed:
        return handed[kind]
    if any(kind in kinds for kinds in TIERS.values()):
        return None
    return words[1] if issues else kind


@dataclass(frozen=True, slots=True)
class Sample:
    """S-129-5: snapshot.json's current readings, counted as one read when no tick line in the
    window kept states: when tier 6 was read, and each state's open issues"""

    at: dt.datetime
    counts: Mapping[str, int]


def sample(path: Path) -> Sample | None:
    """snapshot.json's tier 6 readings as one sample; None from a file that is missing, isn't
    JSON, or keeps no readings or no read time, a cache of the forge (N-2) and no journal"""
    counts = state_counts(path)
    if counts is None:
        return None
    data = json.loads(path.read_text(encoding="utf-8"))  # state_counts read it as a JSON object
    try:
        at = history.moment(data.get(READ_KEY), READ_KEY)
    except ValueError:
        return None
    return Sample(at, counts)


@dataclass(frozen=True, slots=True)
class RepoCount:
    """One repo's counts over the window, by row: the first and last record it counted (ticks.jsonl
    lines and sessions.jsonl sessions), None with none, and the sample its reads came from"""

    repo: RepoName
    first: dt.datetime | None
    last: dt.datetime | None
    sample: dt.datetime | None
    rows: Mapping[str, Tally]


def count(repo: RepoName, state: Path, since: dt.datetime, until: dt.datetime) -> RepoCount:
    """S-129-2 to S-129-5: the hands and reads of the gate whose state directory is state, from
    since to until; a malformed journal line fails naming its file and line (S-129-11)"""
    ticks = [t for t in history.load_ticks(state / history.TICKS) if since <= t.at <= until]
    ends = history.load_sessions(state / history.SESSIONS_JOURNAL)
    rows: dict[str, Tally] = {}
    times: list[dt.datetime] = []
    started: set[str] = set()

    def hand(item: str | None, subjects: int) -> None:
        row = row_of(item)
        if row is not None:
            rows[row] = rows.get(row, Tally()).hand(subjects)

    for tick in ticks:
        times.append(tick.at)
        if tick.action != LAUNCH:  # S-129-3: whatever its findings name
            continue
        for launch in tick.started():
            started.add(launch.session)
            own = tick.session is not None and launch.session == tick.session
            hand(launch.item, len(tick.numbers) if own else 0)
    for end in ends.values():  # S-129-4: a session no LAUNCH line in the window started
        if end.session in started or not since <= end.launched <= until:
            continue
        times.append(end.launched)
        hand(end.item, 0)
    read = [t.states for t in ticks if t.states is not None]
    taken = None
    if not read:  # S-129-5: the current readings, one sample
        taken = sample(state / SNAPSHOT)
        read = [] if taken is None else [taken.counts]
    for states in read:
        for name, open_issues in states.items():
            rows[name] = rows.get(name, Tally()).read(open_issues)
    return RepoCount(
        repo, min(times, default=None), max(times, default=None), None if taken is None else taken.at, rows
    )


def utc(when: dt.datetime) -> str:
    return when.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")


@dataclass(frozen=True, slots=True)
class Report:
    """The window, each repo counted, and each repo named that has no records on this host"""

    window: Window
    since: dt.datetime
    until: dt.datetime
    repos: tuple[RepoCount, ...]
    missing: tuple[RepoName, ...]

    def names(self) -> tuple[str, ...]:
        """S-129-8: the table's rows, every triage state and tier 6 kind first, then any other the
        records named, sorted"""
        fixed = triage_rows()
        more = sorted({name for r in self.repos for name in r.rows} - set(fixed))
        return fixed + tuple(more)

    def rows(self) -> list[tuple[str, Tally, tuple[str, ...]]]:
        """Each row's counts summed over the repos, with the repos that had it, a sampled repo's
        read marked with its sample's time"""
        found = []
        for name in self.names():
            total, had = Tally(), []
            for r in self.repos:
                tally = r.rows.get(name, Tally())
                total = total.plus(tally)
                if not tally.seen:
                    continue
                mark = f" (one sample at {utc(r.sample)})" if r.sample is not None and tally.reads else ""
                had.append(f"{r.repo}{mark}")
            found.append((name, total, tuple(had)))
        return found

    def text(self) -> str:
        lines = [f"states over {self.window.text}, {utc(self.since)} to {utc(self.until)}"]
        for r in self.repos:
            if r.first is None or r.last is None:
                said = "no record in the window"
            else:
                said = f"records {utc(r.first)} to {utc(r.last)}"
            if r.sample is not None:
                said += f"; reads from one sample at {utc(r.sample)}, as no tick line in the window kept states"
            lines.append(f"{r.repo}: {said}")
        if self.missing:
            lines.append(f"no records on this host: {', '.join(str(m) for m in self.missing)}")
        table = [
            (name, str(t.hands), str(t.bare), str(t.subjects), str(t.reads), str(t.peak), ", ".join(had) or "-")
            for name, t, had in self.rows()
        ]
        widths = [max(len(row[i]) for row in (HEADS, *table)) for i in range(len(HEADS) - 1)]
        lines.append("")
        for row in (HEADS, *table):
            cells = [row[0].ljust(widths[0]), *(c.rjust(w) for c, w in zip(row[1:-1], widths[1:], strict=True))]
            lines.append("  ".join([*cells, row[-1]]))
        return "\n".join(lines) + "\n"


def report(window: Window, now: dt.datetime, places: Iterable[tuple[RepoName, Path | None]]) -> Report:
    """S-129-6, S-129-7: each repo's counts from its state directory over the window ending now;
    a repo without one (None) is listed as having no records on this host and counted nowhere"""
    since = now - window.span
    counted: list[RepoCount] = []
    missing: list[RepoName] = []
    for repo, state in places:
        if state is None:
            missing.append(repo)
        else:
            counted.append(count(repo, state, since, now))
    return Report(window, since, now, tuple(counted), tuple(missing))
