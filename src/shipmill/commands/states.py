"""`shipmill states` (spec 129): how often each triage state was handed and read, from the journals of
the gates on this host, with the counts other hosts' `states --json` files carry added. It reads
no config and no GitHub, and writes nothing"""

import datetime as dt
import json
import socket
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._states.counts import Host, RepoCount, Window
from shipmill.commands._states.counts import Source as Source  # the result's types, which its view reads (D-226 (3))
from shipmill.commands._states.counts import Summed as Summed
from shipmill.commands._states.counts import Tally as Tally
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.walk_order import KINDS as TIERS
from shipmill.domain.gate.watch_row import ISSUES
from shipmill.domain.grammar import KIND_NAME, TRIAGE_STATE, RepoName
from shipmill.domain.items.triage_patch import READ_KEY
from shipmill.domain.items.triage_states import states
from shipmill.host.origin_head import state_folder
from shipmill.policy.fleet import fleet_repos, unique
from shipmill.store.gate_records import SESSIONS_JOURNAL, TICKS, journal_moment, load_sessions, load_ticks
from shipmill.store.gates import gate_job, job_repos

NAME = "states"
HELP = "how often each triage state was handed and read, from this host's gate journals (spec 129)"

DEFAULT_SINCE = "30d"  # the journals' retention, D-122
TIER_6 = 6  # the walk's last issue tier, whose kinds the table lists
LAUNCH = "LAUNCH"  # the action of a tick that started a session
# S-129-9: the only keys --json writes, at each level; --add refuses a file with any other (S-129-10)
SOURCES = "sources"
SOURCE_KEYS = frozenset({"host", "window", "since", "until", "repos", "missing"})
REPO_KEYS = frozenset({"repo", "first", "last", "sample", "kinds"})
TALLY_KEYS = ("hands", "no_subjects", "subjects", "reads", "peak")


@dataclass(frozen=True, slots=True)
class States(ops.Result):
    """S-129-9: each source as one host counted it, unsummed, this host's first, then each one an
    `--add` file carried, so another host can `--add` it in turn"""

    sources: tuple[Source, ...]


# -- a hand's row -----------------------------------------------------------------------------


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
    if issues and (words[1] in states() or kind in TIERS[TIER_6]):
        return words[1]
    handed = {s.row: s.name for s in states().values() if s.row is not None and s.row != ISSUES}
    if not issues and kind in handed:
        return handed[kind]
    if any(kind in kinds for kinds in TIERS.values()):
        return None
    return words[1] if issues else kind


# -- this host's counts ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Sample:
    """S-129-5: snapshot.json's current readings, counted as one read when no tick line in the
    window kept states: when tier 6 was read, and each state's open issues"""

    at: dt.datetime
    counts: Mapping[str, int]


def sample(state: Path) -> Sample | None:
    """snapshot.json's tier 6 readings as one sample; None from a file that is missing, isn't
    JSON, or keeps no readings or no read time, a cache of the forge (N-2) and no journal"""
    from shipmill.store.gate_snapshot import SNAPSHOT, state_counts  # only a gate whose ticks kept none needs it

    path = state / SNAPSHOT
    counts = state_counts(path)
    if counts is None:
        return None
    data = json.loads(path.read_text(encoding="utf-8"))  # state_counts read it as a JSON object
    try:
        at = journal_moment(data.get(READ_KEY), READ_KEY)
    except ValueError:
        return None
    return Sample(at, counts)


def count(repo: RepoName, state: Path, since: dt.datetime, until: dt.datetime) -> RepoCount:
    """S-129-2 to S-129-5: the hands and reads of the gate whose state directory is state, from
    since to until; a malformed journal line fails naming its file and line (S-129-11)"""
    ticks = [t for t in load_ticks(state / TICKS) if since <= t.at <= until]
    ends = load_sessions(state / SESSIONS_JOURNAL)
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
        taken = sample(state)
        read = [] if taken is None else [taken.counts]
    for counts in read:
        for name, open_issues in counts.items():
            rows[name] = rows.get(name, Tally()).read(open_issues)
    return RepoCount(
        repo,
        min(times, default=None),
        max(times, default=None),
        None if taken is None else taken.at,
        dict(sorted(rows.items())),
    )


def state_of(repo: RepoName, home: Path) -> Path | None:
    """S-129-7: the state folder of repo's gate on this host; None when this host has no gate job
    for it, its checkout is gone or is no git checkout, or its state folder is gone"""
    job = gate_job(repo, home)
    state = None if job is None else state_folder(job.checkout)
    return state if state is not None and state.is_dir() else None


def source_of(window: Window, now: dt.datetime, places: Iterable[tuple[RepoName, Path | None]], host: Host) -> Source:
    """S-129-6, S-129-7: each repo's counts from its gate's state folder over the window ending now;
    a repo without one (None) is listed as having no records on this host and counted nowhere"""
    since = now - window.span
    counted: list[RepoCount] = []
    missing: list[RepoName] = []
    for repo, state in places:
        if state is None:
            missing.append(repo)
        else:
            counted.append(count(repo, state, since, now))
    return Source(host, window, since, now, tuple(counted), tuple(missing))


def adding(sources: tuple[Source, ...], path: Path, added: tuple[Source, ...]) -> tuple[Source, ...]:
    """S-129-10: sources with an --add file's after them; a host counted twice would count its
    records twice, so it fails naming the file"""
    hosts = {s.host for s in sources}
    for source in added:
        if source.host in hosts:
            raise ShipmillError(
                f"--add {path}: host {source.host} is counted already, so its records would count twice"
            )
        hosts.add(source.host)
    return sources + added


def read(
    window: Window,
    now: dt.datetime,
    places: Iterable[tuple[RepoName, Path | None]],
    host: Host,
    added: Sequence[tuple[Path, tuple[Source, ...]]] = (),
) -> States:
    """This host's counts, then each `--add` file's sources"""
    sources: tuple[Source, ...] = (source_of(window, now, places, host),)
    for path, more in added:
        sources = adding(sources, path, more)
    return States(NAME, sources)


# -- an --add file -----------------------------------------------------------------------------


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


def _top(raw: object) -> dict[str, object]:
    """The answer's own keys: `sources`, with the `ok` and `command` every result has since v2, both
    or, in a file a host on an older release printed, neither"""
    old = isinstance(raw, dict) and not {"ok", "command"} & set(raw)
    found = _object(raw, (SOURCES,) if old else ("ok", "command", SOURCES), "its top level")
    if not old and (found["ok"] is not True or found["command"] != NAME):
        raise ValueError(f"its ok and command are not true and {NAME!r}")
    return found


def _list(raw: object, what: str) -> list[object]:
    if not isinstance(raw, list):
        raise ValueError(f"{what} is not a list")
    return raw


def _text(raw: object, what: str) -> str:
    if not isinstance(raw, str):
        raise ValueError(f"{what} is not a string")
    return raw


def _time(raw: object, what: str) -> dt.datetime:
    return journal_moment(raw, what)


def _maybe_time(raw: object, what: str) -> dt.datetime | None:
    return None if raw is None else _time(raw, what)


def _count(raw: object, what: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise ValueError(f"{what} is not a whole number, 0 or more")
    return raw


def _tally(raw: object, what: str) -> Tally:
    values = _object(raw, TALLY_KEYS, what)
    hands, no_subjects, subjects, reads, peak = (_count(values[k], f"{what}'s {k}") for k in TALLY_KEYS)
    tally = Tally(hands, no_subjects, subjects, reads, peak)  # its hands without subjects at most its hands
    if not tally.seen:
        raise ValueError(f"{what} has no hand and no read, and --json writes only a kind with one")
    if reads == 0 and peak != 0:
        raise ValueError(f"{what} has a peak without a read")
    if subjects and hands == no_subjects:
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
        if KIND_NAME.fullmatch(name) is None:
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
        raise ShipmillError(f"--add {path}: no such file")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ShipmillError(f"--add {path} can't be read: {exc.strerror}") from None
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_once)
        found = _list(_top(data)[SOURCES], f"its {SOURCES}")
        if not found:
            raise ValueError(f"its {SOURCES} list is empty")
        sources = tuple(_source(s) for s in found)
    # UnicodeDecodeError and JSONDecodeError are ValueErrors; RecursionError is JSON nested past the parser's depth
    except (ValueError, RecursionError, ShipmillError) as exc:
        raise ShipmillError(f"--add {path} is not the states command's --json output: {exc}") from None
    hosts = [s.host for s in sources]
    if len(hosts) != len(set(hosts)):
        raise ShipmillError(f"--add {path} is not the states command's --json output: it names a host twice")
    return sources


# -- the arguments -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Here:
    """What the command takes from the host it runs on, each given by a test: the user's home, the
    moment, and the host's name"""

    home: Path = field(default_factory=Path.home)
    now: dt.datetime = field(default_factory=lambda: dt.datetime.now(dt.UTC))
    host: str = field(default_factory=socket.gethostname)


def run(argv: Sequence[str], here: Here | None = None) -> States:
    """The repos are --repo's and --fleet's, with this host's gate jobs' under --host, else the gate
    jobs' alone. A window out of range, an --add file that isn't --json output, or no repo to read
    is refused before any journal is read"""
    parser = arguments(NAME, "Print how often each triage state was handed and read (spec 129).", checkout=False)
    parser.add_argument(
        "--since",
        default=DEFAULT_SINCE,
        metavar="SPAN",
        help=f"<N>d or <N>h back from now, 1h to 30d, the journals' retention (default {DEFAULT_SINCE})",
    )
    parser.add_argument(
        "--repo",
        dest="repos",
        action="append",
        default=[],
        metavar="owner/name",
        help="a repo to count, repeatable; with --fleet, instead of this host's gate jobs' repos",
    )
    parser.add_argument("--fleet", type=Path, metavar="FILE", help="github-ship-watch's fleet file: the repos to count")
    parser.add_argument(
        "--host", action="store_true", help="count this host's gate jobs' repos too, with --repo or --fleet"
    )
    parser.add_argument(
        "--add",
        dest="added",
        action="append",
        default=[],
        type=Path,
        metavar="FILE",
        help="another host's states --json output to sum into the table, repeatable",
    )
    args = parser.parse_args(argv)
    here = here or Here()
    window = Window.parse(args.since)
    added = [(path, load(path)) for path in args.added]
    named = [RepoName(repo) for repo in args.repos]
    if args.fleet is not None:
        named += fleet_repos(args.fleet)
    if args.host or not named:
        named += job_repos(here.home)
    repos = unique(named)
    if not repos and not added:
        raise ShipmillError("no repo to read: this host has no gate job", "pass --repo owner/name or --fleet FILE")
    return read(window, here.now, [(repo, state_of(repo, here.home)) for repo in repos], Host(here.host), added)
