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
path, number, title, note, item text or session id reaches its output.

Across hosts (S-129-9, S-129-10): `--json` prints the report's sources, each one host's counts, and
`--add FILE` reads another host's `--json` output back as sources, strictly, and the table sums
them per repo, naming each repo's hosts."""

import datetime as dt
import json
import re
import socket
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
KIND = re.compile(r"[A-Z][A-Z0-9_]*")  # a row's name: a triage state or a tier 6 kind, never an item's text
HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,252}")  # a host name: no space, no slash, so never a path
# S-129-9: the only keys --json writes, at each level; --add refuses a file with any other (S-129-10)
SOURCES = "sources"
SOURCE_KEYS = frozenset({"host", "window", "since", "until", "repos", "missing"})
REPO_KEYS = frozenset({"repo", "first", "last", "sample", "kinds"})
TALLY_KEYS = ("hands", "no_subjects", "subjects", "reads", "peak")


@dataclass(frozen=True, slots=True)
class Host:
    """S-129-9: the name of the host a source's counts come from, never a path"""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or HOST.fullmatch(self.value) is None:
            raise ReleaseError(f"a host name is letters, digits, '.', '_' and '-'; got {self.value!r}")

    @classmethod
    def local(cls) -> Host:
        """This host's name, as the system gives it"""
        return cls(socket.gethostname())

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


def _tally_json(tally: Tally) -> dict[str, int]:
    return dict(zip(TALLY_KEYS, (tally.hands, tally.bare, tally.subjects, tally.reads, tally.peak), strict=True))


def _repo_json(repo: RepoCount) -> dict[str, object]:
    """S-129-9: a repo's name, its counted records' window, and its rows' counts, nothing else"""
    kinds: dict[str, object] = {}
    for name, tally in sorted(repo.rows.items()):
        if KIND.fullmatch(name) is None:  # a row is named by a kind; anything else might be an item's text
            raise ReleaseError(f"{repo.repo}: a row named {name!r} is no kind name, so --json won't print it")
        if tally.seen:
            kinds[name] = _tally_json(tally)
    return {
        "repo": str(repo.repo),
        "first": None if repo.first is None else repo.first.isoformat(),
        "last": None if repo.last is None else repo.last.isoformat(),
        "sample": None if repo.sample is None else repo.sample.isoformat(),
        "kinds": kinds,
    }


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

    def json(self) -> dict[str, object]:
        """S-129-9: repo names, the host's name, windows and counts alone"""
        return {
            "host": str(self.host),
            "window": self.window.text,
            "since": self.since.isoformat(),
            "until": self.until.isoformat(),
            "repos": [_repo_json(r) for r in self.repos],
            "missing": [str(m) for m in self.missing],
        }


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


def _earliest(a: dt.datetime | None, b: dt.datetime | None) -> dt.datetime | None:
    return b if a is None else a if b is None else min(a, b)


def _latest(a: dt.datetime | None, b: dt.datetime | None) -> dt.datetime | None:
    return b if a is None else a if b is None else max(a, b)


@dataclass(frozen=True, slots=True)
class Report:
    """The sources counted: this host's first, then each one an --add file carried"""

    sources: tuple[Source, ...]

    def __post_init__(self) -> None:
        if not self.sources:
            raise ValueError("a report has this host's source at least")

    @property
    def window(self) -> Window:
        return self.sources[0].window

    @property
    def since(self) -> dt.datetime:
        return self.sources[0].since

    @property
    def until(self) -> dt.datetime:
        return self.sources[0].until

    def adding(self, path: Path, sources: tuple[Source, ...]) -> Report:
        """S-129-10: this report with an --add file's sources after its own; a host counted twice
        would count its records twice, so it fails naming the file"""
        hosts = {s.host for s in self.sources}
        for source in sources:
            if source.host in hosts:
                raise ReleaseError(
                    f"--add {path}: host {source.host} is counted already, so its records would count twice"
                )
            hosts.add(source.host)
        return Report(self.sources + sources)

    def summed(self) -> tuple[Summed, ...]:
        """Each repo once, in the order the sources name them, its counts summed over them"""
        found: dict[str, Summed] = {}
        for source in self.sources:
            for r in source.repos:
                was = found.get(r.repo.key, Summed(r.repo, (), None, None, (), {}))
                rows = dict(was.rows)
                for name, tally in r.rows.items():
                    rows[name] = rows.get(name, Tally()).plus(tally)
                found[r.repo.key] = Summed(
                    was.repo,
                    (*was.hosts, source.host),
                    _earliest(was.first, r.first),
                    _latest(was.last, r.last),
                    was.samples if r.sample is None else (*was.samples, (source.host, r.sample)),
                    rows,
                )
        return tuple(found.values())

    def names(self) -> tuple[str, ...]:
        """S-129-8: the table's rows, every triage state and tier 6 kind first, then any other the
        records named, sorted"""
        fixed = triage_rows()
        more = sorted({name for s in self.sources for r in s.repos for name in r.rows} - set(fixed))
        return fixed + tuple(more)

    def _across(self) -> bool:
        return len(self.sources) > 1

    def _label(self, r: Summed) -> str:
        """A repo's name, with the hosts it was counted on when an --add file brought another host"""
        return f"{r.repo} (on {', '.join(str(h) for h in r.hosts)})" if self._across() else str(r.repo)

    def _sampled(self, r: Summed) -> str:
        if self._across():
            return "; ".join(f"one sample on {h} at {utc(at)}" for h, at in r.samples)
        return ", ".join(f"one sample at {utc(at)}" for _, at in r.samples)

    def rows(self) -> list[tuple[str, Tally, tuple[str, ...]]]:
        """Each row's counts summed over the repos, with the repos that had it, a sampled repo's
        read marked with its sample's time"""
        summed = self.summed()
        found = []
        for name in self.names():
            total, had = Tally(), []
            for r in summed:
                tally = r.rows.get(name, Tally())
                total = total.plus(tally)
                if not tally.seen:
                    continue
                mark = f" ({self._sampled(r)})" if r.samples and tally.reads else ""
                had.append(f"{self._label(r)}{mark}")
            found.append((name, total, tuple(had)))
        return found

    def text(self) -> str:
        lines = [f"states over {self.window.text}, {utc(self.since)} to {utc(self.until)}"]
        for s in self.sources[1:]:
            lines.append(f"added from {s.host}: states over {s.window.text}, {utc(s.since)} to {utc(s.until)}")
        for r in self.summed():
            if r.first is None or r.last is None:
                said = "no record in the window"
            else:
                said = f"records {utc(r.first)} to {utc(r.last)}"
            if r.samples:
                said += f"; reads from {self._sampled(r)}, as no tick line in the window kept states"
            lines.append(f"{self._label(r)}: {said}")
        for i, s in enumerate(self.sources):
            if s.missing:
                where = "this host" if i == 0 else str(s.host)
                lines.append(f"no records on {where}: {', '.join(str(m) for m in s.missing)}")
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

    def json(self) -> str:
        """S-129-9: each source as one host counted it, unsummed, so another host can --add it in
        turn; repo names, host names, windows and counts alone"""
        return json.dumps({SOURCES: [s.json() for s in self.sources]}, indent=2) + "\n"


def report(
    window: Window, now: dt.datetime, places: Iterable[tuple[RepoName, Path | None]], host: Host | None = None
) -> Report:
    """S-129-6, S-129-7: each repo's counts from its state directory over the window ending now;
    a repo without one (None) is listed as having no records on this host and counted nowhere.
    The host is this one's name unless given"""
    since = now - window.span
    counted: list[RepoCount] = []
    missing: list[RepoName] = []
    for repo, state in places:
        if state is None:
            missing.append(repo)
        else:
            counted.append(count(repo, state, since, now))
    here = Host.local() if host is None else host
    return Report((Source(here, window, since, now, tuple(counted), tuple(missing)),))


class _Twice(ValueError):
    """A JSON object that names one key twice"""


def _once(pairs: list[tuple[str, object]]) -> dict[str, object]:
    found: dict[str, object] = {}
    for key, value in pairs:
        if key in found:
            raise _Twice(f"key {key!r} appears twice in one object")
        found[key] = value
    return found


def _object(raw: object, keys: Iterable[str], what: str) -> dict[str, object]:
    """raw as a JSON object holding exactly keys"""
    if not isinstance(raw, dict):
        raise ValueError(f"{what} is not an object")
    wanted = set(keys)
    extra, absent = sorted(set(raw) - wanted), sorted(wanted - set(raw))
    if extra:
        raise ValueError(f"{what} has key {extra[0]!r}, which --json never writes")
    if absent:
        raise ValueError(f"{what} lacks key {absent[0]!r}")
    return raw


def _list(raw: object, what: str) -> list[object]:
    if not isinstance(raw, list):
        raise ValueError(f"{what} is not a list")
    return raw


def _text(raw: object, what: str) -> str:
    if not isinstance(raw, str):
        raise ValueError(f"{what} is not a string")
    return raw


def _time(raw: object, what: str) -> dt.datetime:
    return history.moment(raw, what)


def _maybe_time(raw: object, what: str) -> dt.datetime | None:
    return None if raw is None else _time(raw, what)


def _count(raw: object, what: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise ValueError(f"{what} is not a whole number, 0 or more")
    return raw


def _tally(raw: object, what: str) -> Tally:
    values = _object(raw, TALLY_KEYS, what)
    hands, bare, subjects, reads, peak = (_count(values[k], f"{what}'s {k}") for k in TALLY_KEYS)
    tally = Tally(hands, bare, subjects, reads, peak)  # its hands without subjects at most its hands
    if not tally.seen:
        raise ValueError(f"{what} has no hand and no read, and --json writes only a kind with one")
    if reads == 0 and peak != 0:
        raise ValueError(f"{what} has a peak without a read")
    if subjects and hands == bare:
        raise ValueError(f"{what} has subjects but no hand with subjects")
    return tally


def _repo(raw: object, source: str, since: dt.datetime, until: dt.datetime) -> RepoCount:
    values = _object(raw, REPO_KEYS, f"a repo of {source}")
    repo = RepoName(_text(values["repo"], f"a repo name of {source}"))
    what = f"{repo} on {source}"
    first, last = _maybe_time(values["first"], f"{what}'s first"), _maybe_time(values["last"], f"{what}'s last")
    if (first is None) != (last is None):
        raise ValueError(f"{what} has a first record without a last, or a last without a first")
    if first is not None and last is not None and not since <= first <= last <= until:
        raise ValueError(f"{what}'s first and last records are not in order inside its window")
    kinds = values["kinds"]
    if not isinstance(kinds, dict):
        raise ValueError(f"{what}'s kinds is not an object")
    rows: dict[str, Tally] = {}
    for name, tally in kinds.items():
        if KIND.fullmatch(name) is None:
            raise ValueError(f"{what} has a kind {name!r}, which is no kind name")
        rows[name] = _tally(tally, f"{what}'s {name}")
    return RepoCount(repo, first, last, _maybe_time(values["sample"], f"{what}'s sample"), rows)


def _source(raw: object) -> Source:
    values = _object(raw, SOURCE_KEYS, "a source")
    host = Host(_text(values["host"], "a source's host"))
    what = f"host {host}"
    window = Window.parse(_text(values["window"], f"{what}'s window"))
    since, until = _time(values["since"], f"{what}'s since"), _time(values["until"], f"{what}'s until")
    if until - since != window.span:
        raise ValueError(f"{what}'s since and until are not {window.text} apart")
    repos = tuple(_repo(r, what, since, until) for r in _list(values["repos"], f"{what}'s repos"))
    missing = tuple(
        RepoName(_text(m, f"a missing repo of {what}")) for m in _list(values["missing"], f"{what}'s missing")
    )
    keys = [r.repo.key for r in repos] + [m.key for m in missing]
    if len(keys) != len(set(keys)):
        raise ValueError(f"{what} names a repo twice")
    return Source(host, window, since, until, repos, missing)


def load(path: Path) -> tuple[Source, ...]:
    """S-129-10: the sources of a file `shipmill states --json` printed, read strictly: a file that
    isn't one, or holds a key, type or count --json never writes, fails naming the file"""
    if not path.is_file():
        raise ReleaseError(f"--add {path}: no such file")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ReleaseError(f"--add {path} can't be read: {exc.strerror}") from None
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_once)
        found = _list(_object(data, (SOURCES,), "its top level")[SOURCES], f"its {SOURCES}")
        if not found:
            raise ValueError(f"its {SOURCES} list is empty")
        sources = tuple(_source(s) for s in found)
    # UnicodeDecodeError and JSONDecodeError are ValueErrors; RecursionError is JSON nested past the parser's depth
    except (ValueError, RecursionError, ReleaseError) as exc:
        raise ReleaseError(f"--add {path} is not the states command's --json output: {exc}") from None
    hosts = [s.host for s in sources]
    if len(hosts) != len(set(hosts)):
        raise ReleaseError(f"--add {path} is not the states command's --json output: it names a host twice")
    return sources
