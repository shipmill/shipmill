"""The gate's history as a tick adds to it (specs 113, 116, 129, 136 and 138; spec 173, slice 17): the tick's line
in ticks.jsonl, and the end of each session it launched in sessions.jsonl. `store.tick_journal` writes them, and
reading them back is `gate_history`'s"""

import datetime as dt
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from shipmill.domain.gate.gate_records import Action, Launched, NotTaken, SessionEnd, TickLine, TickRecord, Wait
from shipmill.domain.gate.launch import Launch, Launches
from shipmill.domain.gate.launched import SessionBegun, waits
from shipmill.domain.gate.tick_report import TickReport
from shipmill.domain.gate.watch_row import ISSUES, WatchRow
from shipmill.domain.grammar import MARKDOWN_LEAD, REFS_NAMED, REFS_ONLY, UNPRINTED

SUMMARY_CUT = 200  # the characters a summary keeps, its last `…` when cut (S-138-2)
TIER_6 = 6  # the tier whose read keeps snapshot.json's readings

SETTLED = frozenset(
    {
        Action.QUIET,
        Action.UNCHANGED,
        Action.SESSION_DEAD,
        Action.PAUSED,
        Action.LAUNCH,
        Action.PLUGIN_MISSING,
    }
)
"""S-113-3: the decisions a tick reaches only once no session it doesn't know of runs, so every journalled one, save
its own and the live ones, has ended"""


@dataclass(frozen=True, slots=True)
class Noted:
    """A row's kind and the numbers it names, never its text, which anyone who edits an issue controls (#1972)"""

    kind: str
    numbers: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class LaunchedItem:
    """S-116-18: a session a tick started above max_sessions 1, with its item"""

    session: str
    item: str | None


@dataclass(frozen=True, slots=True)
class TickEntry:
    """S-113-1: a tick's line in ticks.jsonl: tick.json's record with the tick's end, its session and item, its tier
    and findings. The rest is what only a tick that walked, or launched, has. rows: every row its walk read, None
    without one. states: how many open issues each triage state held at its tier 6 read (S-129-1)"""

    record: TickRecord
    ended: dt.datetime
    session: str | None = None
    item: str | None = None
    tier: int | None = None
    findings: tuple[Noted, ...] = ()
    cache_error: str | None = None  # S-158-38: the item cache kept no listing
    rows: tuple[Noted, ...] | None = None
    not_taken: NotTaken | None = None
    states: Mapping[str, int] | None = None
    launches: tuple[LaunchedItem, ...] = ()
    begun: tuple[SessionBegun, ...] = ()  # #2484
    waits: tuple[Wait, ...] = ()  # S-136-1


@dataclass(frozen=True, slots=True)
class LogResult:
    """What a session's log says of its last result, each None where it says nothing"""

    subtype: str | None = None
    cost_usd: float | None = None
    is_error: bool | None = None
    said: str = ""


def noted(rows: Iterable[WatchRow]) -> tuple[Noted, ...]:
    return tuple(Noted(row.kind, _numbers(row)) for row in rows)


def _numbers(row: WatchRow) -> tuple[int, ...]:
    listed = row.state == ISSUES or REFS_ONLY.fullmatch(row.detail) is not None
    return tuple(int(n) for n in REFS_NAMED.findall(f"{row.subject} {row.detail}" if listed else row.subject))


def started_now(launches: Launches | None, record: TickRecord) -> tuple[Launch, ...]:
    """S-116-18: above max_sessions 1, each session a LAUNCH tick started, in launch order"""
    if launches is None or launches.live is None or record.action != Action.LAUNCH.value:
        return ()
    return tuple(o for o in (*launches.others, launches.newest) if o.at == record.at)


def tick_entry(
    record: TickRecord,
    ended: dt.datetime,
    report: TickReport | None,
    launches: Launches | None,
    states: Callable[[], Mapping[str, int] | None],
    begun: Sequence[SessionBegun] = (),
) -> TickEntry:
    """report None: a tick an error ended, with begun, the sessions it had started, each owed an end (#3675). states
    is asked only when the walk read tier 6"""
    every = () if launches is None else (launches.newest, *launches.others)
    if report is None:
        return _failed(TickEntry(record, ended, begun=tuple(begun)), {o.session: o.item for o in every})
    session, starts = report.launch.chosen.session, report.launch.begun
    item = next((o.item for o in every if session is not None and o.session == session), None)
    timed = {o.session for o in every if o.process is not None and o.process.started is not None}
    ready = report.launch.ready if report.decision.action is Action.LAUNCH else ()
    this = tuple(LaunchedItem(o.session, o.item) for o in started_now(launches, record))
    entry = TickEntry(
        record, ended, session, item, launches=this, begun=starts, waits=waits(ready, starts, timed, ended)
    )
    return _walked(entry, report, states)


def _failed(entry: TickEntry, items: Mapping[str, str | None]) -> TickEntry:
    if not entry.begun:
        return entry
    started = tuple(LaunchedItem(one.session, items.get(one.session)) for one in entry.begun)
    return replace(entry, session=started[0].session, item=started[0].item, launches=started)


def _walked(entry: TickEntry, report: TickReport, states: Callable[[], Mapping[str, int] | None]) -> TickEntry:
    handing, walk = report.decision.handing, report.decision.walk
    if handing is not None:
        entry = replace(entry, tier=handing.tier, findings=noted((handing.item,)))
    elif walk is not None and walk.taken is not None:
        entry = replace(entry, findings=noted((walk.taken,)))
    if walk is None:
        return entry
    entry = replace(entry, cache_error=walk.unkept)
    tiers = walk.said.run.tiers
    if not tiers:
        return entry
    counted = states() if TIER_6 in tiers else None
    return replace(entry, rows=noted(walk.rows), not_taken=report.beside.not_taken, states=counted)


def stopped(ticks: Sequence[TickLine]) -> set[str]:
    """#2484: the sessions a journalled STALLED tick names, each stopped by the gate"""
    waited = (t.record.get("running") for t in ticks if t.action == Action.STALLED.value)
    named = (running.get("session") for running in waited if isinstance(running, dict))
    return {session for session in named if isinstance(session, str)}


def unended(ticks: Sequence[TickLine], ends: Mapping[str, SessionEnd]) -> list[Launched]:
    """Each journalled session without a line in sessions.jsonl, once, every one a tick started (#2340)"""
    found: dict[str, Launched] = {}
    for launch in (one for tick in ticks for one in tick.started()):
        if launch.session not in ends:
            found.setdefault(launch.session, launch)
    return list(found.values())


def summary_of(text: str) -> str | None:
    """S-138-2: the first line of a result's text that shows anything, as one line of plain words: control
    characters gone, one leading markdown marker dropped, cut to SUMMARY_CUT"""
    for raw in text.split("\n"):
        spaced = "".join(" " if char.isspace() else char for char in raw)
        shown = " ".join(UNPRINTED.sub("", spaced).split())
        if shown:
            shown = MARKDOWN_LEAD.sub("", shown, count=1).strip()
            cut = shown if len(shown) <= SUMMARY_CUT else shown[: SUMMARY_CUT - 1] + "…"
            return cut or None
    return None


def session_end(
    launch: Launched, ended: dt.datetime, result: LogResult, end: str, touched: tuple[int, ...]
) -> SessionEnd:
    """S-113-3: a session's end from its log, its seconds counted from its own start (#2484), since a session of
    many turns writes one result per turn (#2116)"""
    begun = launch.at if launch.start is None else launch.start
    seconds = max(0, int((ended - begun).total_seconds()))
    told = summary_of(result.said)
    return SessionEnd(
        launch.session,
        launch.item,
        begun,
        ended,
        seconds,
        result.subtype,
        result.cost_usd,
        end,
        result.is_error,
        told,
        touched,
    )
