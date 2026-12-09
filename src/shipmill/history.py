"""Spec 113: a gate's history. Each real tick appends its record to `ticks.jsonl` in the gate's
state folder, tick.json's record plus its end, the session it launched, and its findings as
fields; each session the gate launched has its end appended to `sessions.jsonl` once no
session runs, read from its log's last `result` event. Both keep RETENTION of records, and a
session log not written for RETENTION is deleted, save the ones gate.json or handed.json name
(D-122). `shipmill history` reads the two journals, one line per tick."""

import datetime as dt
import json
import os
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.errors import ReleaseError
from shipmill.findings import ISSUES, Finding
from shipmill.github_budget import HOST, Bucket

TICKS = "ticks.jsonl"  # one line per real tick (S-113-1)
SESSIONS_JOURNAL = "sessions.jsonl"  # one line per ended session (S-113-3)
PAUSES = "pauses.jsonl"  # the host's pauses, a start and a lift line each, in the host folder (S-115-9)
PAUSE_KEYS = ("at", "event", "cause", "bucket", "reason")
PAUSE_EVENTS = ("start", "lift")
# spec 095's, then a preflight's (#2492, D-157)
PAUSE_CAUSES = ("github_limit", "disk", "hooks_failed", "claude_auth", "github_auth")
BUCKETED = ("github_limit", "github_auth")  # the causes whose pause names its bucket
APP_BUCKET = re.compile(r"app-[1-9]\d*-(.+)")  # an App bucket's owner (S-114-1)
RETENTION = dt.timedelta(days=30)  # how long the journals keep a record and a session log stays (S-113-5)
TICK_REQUIRED = ("at", "ended", "action", "reason")
SESSION_KEYS = ("session", "item", "launched", "ended", "seconds", "subtype", "cost_usd")
NUMBER = re.compile(r"#([1-9]\d*)")
ONLY_NUMBERS = re.compile(r"#[1-9]\d*(?: #[1-9]\d*)*")  # a detail that is only `#N` tokens, as PRS_OPEN's (#1972)
SINCE_SPAN = re.compile(r"([1-9]\d*)([hd])")


def noted(work: Iterable[Finding]) -> list[dict[str, object]]:
    """A tick's findings as the journal keeps them: each row's kind (its state, and for an
    ISSUES row its triage state) and the numbers it names: its subject's, an ISSUES row's
    detail's, whose triage states list numbers (`NEW #12 #14`), and another row's detail's when
    it is only `#N` tokens, as PRS_OPEN's is (#1972). Never the detail's text, which anyone who
    edits an issue controls"""
    return [{"kind": f.kind, "numbers": numbers(f)} for f in work]


def numbers(row: Finding) -> list[int]:
    listed = row.state == ISSUES or ONLY_NUMBERS.fullmatch(row.detail) is not None
    named = f"{row.subject} {row.detail}" if listed else row.subject
    return [int(n) for n in NUMBER.findall(named)]


def launched_numbers(record: Mapping[str, object]) -> list[int]:
    """The numbers a tick's journalled findings name, each once in their order; none for a line
    without findings. A findings field of another shape fails, so a line is never guessed"""
    findings = record.get("findings", [])
    if not isinstance(findings, list):
        raise ValueError("findings must be a list")
    found: list[int] = []
    for f in findings:
        listed = f.get("numbers") if isinstance(f, dict) else None
        if not isinstance(listed, list) or not all(isinstance(n, int) and not isinstance(n, bool) for n in listed):
            raise ValueError("each finding must hold a list of whole numbers")
        found.extend(n for n in listed if n not in found)
    return found


def append(path: Path, record: Mapping[str, object]) -> None:
    """One JSON object on its own line, appended: a reader never sees a rewritten file"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, separators=(",", ":")) + "\n")


def moment(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be an ISO time")
    found = dt.datetime.fromisoformat(value)
    if found.tzinfo is None:
        raise ValueError(f"{what} must carry its offset")
    return found


def _lines(path: Path) -> Iterator[tuple[int, dict[str, object]]]:
    """Each line's object, numbered from 1; a line that isn't a JSON object fails, naming it"""
    if not path.is_file():
        return
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                found = json.loads(line)
            except json.JSONDecodeError as exc:
                raise _malformed(path, number, str(exc)) from None
            if not isinstance(found, dict):
                raise _malformed(path, number, "not a JSON object")
            yield number, found


def _malformed(path: Path, number: int, why: str) -> ReleaseError:
    return ReleaseError(f"{path} line {number} is malformed ({why}); delete it to start over", f"rm {path}")


@dataclass(frozen=True, slots=True)
class Launched:
    """One session a LAUNCH tick started: its id, the item it was handed, and the tick's start"""

    session: str
    item: str | None
    at: dt.datetime


@dataclass(frozen=True, slots=True)
class TickLine:
    """One line of ticks.jsonl as history reads it. launches is the line's launches key (S-116-18),
    each session a LAUNCH tick started above max_sessions 1 with its item, in launch order; None
    for a line without it, written at max_sessions 1 or before the key was (#2340)"""

    at: dt.datetime
    ended: dt.datetime
    action: str
    reason: str
    session: str | None
    item: str | None
    record: Mapping[str, object]
    numbers: tuple[int, ...] = ()  # what its findings name, each once (#1972)
    launches: tuple[Launched, ...] | None = None

    def started(self) -> tuple[Launched, ...]:
        """Every session the tick launched, each once: its session first, then those its launches
        names besides; none for a tick that launched none"""
        first = () if self.session is None else (Launched(self.session, self.item, self.at),)
        rest = tuple(o for o in self.launches or () if o.session != self.session)
        return first + rest


LAUNCHES = "launches"  # a LAUNCH tick's line above max_sessions 1 (S-116-18)
LAUNCH_KEYS = frozenset({"session", "item"})


def _launches(data: Mapping[str, object], at: dt.datetime) -> tuple[Launched, ...] | None:
    """A line's launches key, strictly: a list of objects holding exactly a non-empty session,
    each named once, and its item, a string or null; None without the key"""
    if LAUNCHES not in data:
        return None
    listed = data[LAUNCHES]
    if not isinstance(listed, list):
        raise ValueError("launches must be a list")
    found: list[Launched] = []
    for entry in listed:
        if not isinstance(entry, dict) or set(entry) != LAUNCH_KEYS:
            raise ValueError("each launch must hold exactly session and item")
        session, item = entry["session"], entry["item"]
        if not isinstance(session, str) or not session:
            raise ValueError("a launch's session must be a non-empty string")
        if item is not None and not isinstance(item, str):
            raise ValueError("a launch's item must be a string or null")
        if any(o.session == session for o in found):
            raise ValueError(f"launches names session {session} twice")
        found.append(Launched(session, item, at))
    return tuple(found)


def load_ticks(path: Path) -> list[TickLine]:
    """ticks.jsonl, in the order the ticks wrote it"""
    found = []
    for number, data in _lines(path):
        try:
            missing = [k for k in TICK_REQUIRED if k not in data]
            if missing:
                raise ValueError(f"no {missing[0]}")
            session, item = data.get("session"), data.get("item")
            if session is not None and not isinstance(session, str):
                raise ValueError("session must be a string or null")
            if item is not None and not isinstance(item, str):
                raise ValueError("item must be a string or null")
            action, reason = data["action"], data["reason"]
            if not isinstance(action, str) or not isinstance(reason, str):
                raise ValueError("action and reason must be strings")
            at = moment(data["at"], "at")
            line = TickLine(
                at,
                moment(data["ended"], "ended"),
                action,
                reason,
                session,
                item,
                data,
                tuple(launched_numbers(data)),
                _launches(data, at),
            )
        except ValueError as exc:
            raise _malformed(path, number, str(exc)) from None
        found.append(line)
    return found


@dataclass(frozen=True, slots=True)
class SessionEnd:
    """One line of sessions.jsonl (S-113-3): a session the gate launched, the item it was
    handed, when it was launched and when it ended, how long it ran, and its `result` event's
    subtype and total_cost_usd. ended is None for a session that left no log, an interactive
    one's; seconds, subtype, and cost_usd are None when the log holds no result saying so"""

    session: str
    item: str | None
    launched: dt.datetime
    ended: dt.datetime | None
    seconds: int | None
    subtype: str | None
    cost_usd: float | None

    def record(self) -> dict[str, object]:
        return {
            "session": self.session,
            "item": self.item,
            "launched": self.launched.isoformat(),
            "ended": None if self.ended is None else self.ended.isoformat(),
            "seconds": self.seconds,
            "subtype": self.subtype,
            "cost_usd": self.cost_usd,
        }

    def line(self) -> str:
        """`ended 10:42 after 28 min, success, $1.23`, in the reader's local time"""
        if self.ended is None:
            return "its end is unknown: it left no log"
        parts = [f"ended {local(self.ended)}"]
        if self.seconds is not None:
            parts[0] += f" after {self.seconds // 60} min"
        parts.append(self.subtype or "no result")
        if self.cost_usd is not None:
            parts.append(f"${self.cost_usd:.2f}")
        return ", ".join(parts)


def load_sessions(path: Path) -> dict[str, SessionEnd]:
    """sessions.jsonl by session; a session recorded twice keeps its first line"""
    found: dict[str, SessionEnd] = {}
    for number, data in _lines(path):
        try:
            if set(data) != set(SESSION_KEYS):
                raise ValueError(f"expected exactly {', '.join(SESSION_KEYS)}")
            end = _session(data)
        except ValueError as exc:
            raise _malformed(path, number, str(exc)) from None
        found.setdefault(end.session, end)
    return found


def _session(data: Mapping[str, object]) -> SessionEnd:
    session, item, subtype = data["session"], data["item"], data["subtype"]
    seconds, cost = data["seconds"], data["cost_usd"]
    if not isinstance(session, str) or not session:
        raise ValueError("session must be a non-empty string")
    if item is not None and not isinstance(item, str):
        raise ValueError("item must be a string or null")
    if subtype is not None and not isinstance(subtype, str):
        raise ValueError("subtype must be a string or null")
    if seconds is not None and (isinstance(seconds, bool) or not isinstance(seconds, int) or seconds < 0):
        raise ValueError("seconds must be a whole number or null")
    if cost is not None and (isinstance(cost, bool) or not isinstance(cost, int | float) or cost < 0):
        raise ValueError("cost_usd must be a number or null")
    ended = data["ended"]
    return SessionEnd(
        session,
        item,
        moment(data["launched"], "launched"),
        None if ended is None else moment(ended, "ended"),
        seconds,
        subtype,
        None if cost is None else float(cost),
    )


def unended(ticks: Sequence[TickLine], ends: Mapping[str, SessionEnd]) -> list[Launched]:
    """Each session a LAUNCH tick started that has no line in sessions.jsonl yet, each once, every
    one a tick's launches names included (#2340)"""
    seen: set[str] = set()
    found = []
    for tick in ticks:
        for launch in tick.started():
            if launch.session in ends or launch.session in seen:
                continue
            seen.add(launch.session)
            found.append(launch)
    return found


def result_end(
    session: str,
    item: str | None,
    launched: dt.datetime,
    ended: dt.datetime | None,
    events: Sequence[Mapping[str, object]],
) -> SessionEnd:
    """A session's end from its log's events: the last `result` event's subtype and
    total_cost_usd, and its seconds the wall-clock span from its launch to its log's last write
    (ended). A result's duration_ms is not read: a multi-turn session writes one result per
    turn, and the last counts its own turn alone (#2116). A field of another type than Claude
    Code writes fails, so an end is never guessed"""
    results = [e for e in events if e.get("type") == "result"]
    result = results[-1] if results else {}
    subtype, cost = result.get("subtype"), result.get("total_cost_usd")
    if subtype is not None and not isinstance(subtype, str):
        raise ValueError(f"a result's subtype must be a string, got {subtype!r}")
    if cost is not None and (isinstance(cost, bool) or not isinstance(cost, int | float) or cost < 0):
        raise ValueError(f"a result's total_cost_usd must be a number, got {cost!r}")
    seconds = None if ended is None else max(0, int((ended - launched).total_seconds()))
    return SessionEnd(session, item, launched, ended, seconds, subtype, None if cost is None else float(cost))


# -- the host's pauses (spec 115) ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PauseLine:
    """One line of the host's pauses.jsonl (S-115-9): when, whether the pause started or lifted,
    its cause, a github_limit pause's bucket (a disk pause's None), and why"""

    at: dt.datetime
    event: str
    cause: str
    bucket: Bucket | None
    reason: str

    def __post_init__(self) -> None:
        if self.at.tzinfo is None:
            raise ValueError("at must carry its offset")
        if self.event not in PAUSE_EVENTS:
            raise ValueError(f"event must be start or lift, got {self.event!r}")
        if self.cause not in PAUSE_CAUSES:
            raise ValueError(f"cause must be one of {', '.join(PAUSE_CAUSES)}, got {self.cause!r}")
        if (self.bucket is None) is (self.cause in BUCKETED):
            raise ValueError("a github_limit or github_auth pause names its bucket, and the others none")
        if not self.reason:
            raise ValueError("reason must be a non-empty string")

    def record(self) -> dict[str, object]:
        return {
            "at": self.at.isoformat(),
            "event": self.event,
            "cause": self.cause,
            "bucket": None if self.bucket is None else self.bucket.name,
            "reason": self.reason,
        }

    def holds(self, owner: str | None) -> bool:
        """S-115-10: whether the pause holds a gate whose repo's owner is owner: a disk pause, or
        a github_limit pause of the host bucket or of an App bucket on that owner"""
        if self.bucket is None or self.bucket == HOST:
            return True
        app = APP_BUCKET.fullmatch(self.bucket.name)
        return app is not None and owner is not None and app.group(1) == owner.lower()

    def what(self) -> str:
        """`github_limit on host`, `disk`"""
        return self.cause if self.bucket is None else f"{self.cause} on {self.bucket}"

    def line(self) -> str:
        """`03:25 PAUSE start github_limit on host: ...`, in the reader's local time (S-115-11)"""
        return f"{local(self.at)} PAUSE {self.event} {self.what()}: {self.reason}"


def load_pauses(path: Path) -> list[PauseLine]:
    """pauses.jsonl, in the order it was written; a line of another shape fails, naming it"""
    found = []
    for number, data in _lines(path):
        try:
            if set(data) != set(PAUSE_KEYS):
                raise ValueError(f"expected exactly {', '.join(PAUSE_KEYS)}")
            event, cause, bucket, reason = data["event"], data["cause"], data["bucket"], data["reason"]
            if not isinstance(event, str) or not isinstance(cause, str) or not isinstance(reason, str):
                raise ValueError("event, cause, and reason must be strings")
            if bucket is not None and not isinstance(bucket, str):
                raise ValueError("bucket must be a string or null")
            try:
                named = None if bucket is None else Bucket(bucket)
            except ReleaseError as exc:
                raise ValueError(str(exc)) from None
            line = PauseLine(moment(data["at"], "at"), event, cause, named, reason)
        except ValueError as exc:
            raise _malformed(path, number, str(exc)) from None
        found.append(line)
    return found


@dataclass(frozen=True, slots=True)
class PauseSpan:
    """A journalled pause from its start to its lift, None while it holds"""

    start: PauseLine
    lift: PauseLine | None

    @property
    def end(self) -> dt.datetime | None:
        return None if self.lift is None else self.lift.at


def pause_spans(lines: Sequence[PauseLine]) -> list[PauseSpan]:
    """Each start paired with the next lift of its cause and bucket. A second start of one still
    held is the same pause; a lift with no start in the journal ends a pause that started before
    the journal, which spec 115 leaves out (Out of scope)"""
    open_: dict[tuple[str, Bucket | None], PauseLine] = {}
    found: list[PauseSpan] = []
    for line in sorted(lines, key=lambda p: p.at):
        key = (line.cause, line.bucket)
        if line.event == "start":
            open_.setdefault(key, line)
            continue
        start = open_.pop(key, None)
        if start is not None:
            found.append(PauseSpan(start, line))
    found.extend(PauseSpan(start, None) for start in open_.values())
    return sorted(found, key=lambda s: s.start.at)


# -- retention ---------------------------------------------------------------------------------


def prune_journal(path: Path, key: str, now: dt.datetime, keep: dt.timedelta = RETENTION) -> int:
    """Drop the lines whose key is older than keep, rewriting the file through a temporary one
    only when its first line is; returns how many it dropped"""
    lines = list(_lines(path))
    if not lines:
        return 0
    cutoff = now - keep

    def old(data: Mapping[str, object], number: int) -> bool:
        try:
            return moment(data.get(key), key) < cutoff
        except ValueError as exc:
            raise _malformed(path, number, str(exc)) from None

    if not old(lines[0][1], lines[0][0]):
        return 0
    kept = [data for number, data in lines if not old(data, number)]
    temp = path.with_name(f".{path.name}.tmp")
    temp.write_text("".join(json.dumps(d, separators=(",", ":")) + "\n" for d in kept), encoding="utf-8")
    os.replace(temp, path)
    return len(lines) - len(kept)


def prune_logs(folder: Path, now: dt.datetime, named: Iterable[str], keep: dt.timedelta = RETENTION) -> int:
    """Delete each `<session>.log` in folder not written for keep, save the sessions named,
    those gate.json and handed.json still read (D-122); returns how many it deleted"""
    if not folder.is_dir():
        return 0
    spared = set(named)
    cutoff = (now - keep).timestamp()
    removed = 0
    for log in folder.glob("*.log"):
        if log.stem in spared or log.stat().st_mtime >= cutoff:
            continue
        log.unlink()
        removed += 1
    return removed


# -- shipmill history --------------------------------------------------------------------------


def local(when: dt.datetime) -> str:
    return when.astimezone().strftime("%H:%M")


def since_of(text: str, now: dt.datetime) -> dt.datetime:
    """--since: `today` (the local midnight), `<N>h` or `<N>d` back from now, a date
    (YYYY-MM-DD, its local midnight), or an ISO time with its offset"""
    here = now.astimezone()
    if text == "today":
        return here.replace(hour=0, minute=0, second=0, microsecond=0)
    span = SINCE_SPAN.fullmatch(text)
    if span is not None:
        unit = dt.timedelta(hours=1) if span.group(2) == "h" else dt.timedelta(days=1)
        return now - int(span.group(1)) * unit
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return dt.datetime.combine(dt.date.fromisoformat(text), dt.time(), tzinfo=here.tzinfo)
        found = dt.datetime.fromisoformat(text)
    except ValueError:
        found = None
    if found is None or found.tzinfo is None:
        raise ReleaseError(
            f"--since {text!r} is not a time: use today, <N>h, <N>d, YYYY-MM-DD, or an ISO time with its offset"
        )
    return found


@dataclass(frozen=True, slots=True)
class Entry:
    """One tick of the history, and the end of the session it launched, if it ended"""

    tick: TickLine
    end: SessionEnd | None

    def record(self) -> dict[str, object]:
        return dict(self.tick.record) | {"session_end": None if self.end is None else self.end.record()}

    def line(self) -> str:
        """`09:15-09:16 QUIET no change since ...`; a LAUNCH names its item and the numbers its
        findings name (#1972), its session, and its end"""
        span = f"{local(self.tick.at)}-{local(self.tick.ended)}"
        if self.tick.session is None:
            return f"{span} {self.tick.action} {self.tick.reason}"
        named = self.tick.item or "an item"
        shown = {int(n) for n in NUMBER.findall(named)}  # a `#N` subject, as LAND_DUE's, is named once
        item = " ".join([named, *(f"#{n}" for n in self.tick.numbers if n not in shown)])
        end = "still running or not read yet" if self.end is None else self.end.line()
        return f"{span} {self.tick.action} {item}: session {self.tick.session}, {end}"


def history(ticks: Sequence[TickLine], ends: Mapping[str, SessionEnd], since: dt.datetime) -> list[Entry]:
    """The ticks that started at since or later, in time order, each LAUNCH with its session's end"""
    found = [t for t in ticks if t.at >= since]
    found.sort(key=lambda t: t.at)
    return [Entry(t, None if t.session is None else ends.get(t.session)) for t in found]


def read(state: Path, since: dt.datetime) -> list[Entry]:
    """The history of the gate whose state folder is state"""
    return history(load_ticks(state / TICKS), load_sessions(state / SESSIONS_JOURNAL), since)


def held_pauses(lines: Sequence[PauseLine], owner: str | None, since: dt.datetime) -> list[PauseLine]:
    """The journalled pause lines from since on that hold a gate whose repo's owner is owner
    (S-115-10, S-115-11), in time order"""
    return sorted((p for p in lines if p.at >= since and p.holds(owner)), key=lambda p: p.at)


def text(entries: Sequence[Entry], repo: str | None = None, pauses: Sequence[PauseLine] = ()) -> str:
    """One line per tick, and one per pause line, in time order (S-115-11); with repo, each line
    starts with it, as a fleet's do"""
    if not entries and not pauses:
        return ("" if repo is None else f"{repo}: ") + "no tick recorded in that time\n"
    lead = "" if repo is None else f"{repo} "
    timed = [(e.tick.at, e.line()) for e in entries] + [(p.at, p.line()) for p in pauses]
    timed.sort(key=lambda t: t[0])
    return "".join(f"{lead}{line}\n" for _, line in timed)
