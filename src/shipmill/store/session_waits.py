"""Spec 173, slice 9 (S-173-12): the codec of what a gate records of a session beside its launch, whose types are
`domain.gate.session_waits`: `waiting.json`, `needs-decision.json` and `denied.json`, with the step of a
tick that keeps each, `last-result.json` and `sandbox-read.json`. Lifted from `gate.py`. Each file keeps
the form it had, byte for byte, as `store.walk_records` says of its own"""

import datetime as dt
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import LastResult
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.session_waits import Asked, Denied, Wait, Waiting, denied_body
from shipmill.domain.grammar import zoned as moment
from shipmill.policy.agents import AgentsConfig
from shipmill.store.gate_records import LAST_RESULT_KEYS, last_result_of, malformed, read, write

WAITING = "waiting.json"  # one entry per blocked gate session (spec 003)
DECISIONS = "needs-decision.json"  # one entry per item that waits on a decision (spec 005)
DENIED_RECORD = "denied.json"  # each tool a headless session was denied, notified once (spec 095)
LAST_RESULT = "last-result.json"  # the last session that ended with a result: its id, item, and end (spec 048)
SANDBOX_READ = "sandbox-read.json"  # the last sandboxed session whose log a tick read for refusals (S-087-14)


class Blockable(Protocol):
    """A session as its wait is kept: `domain.gate.session_launch.Session`"""

    @property
    def id(self) -> str: ...
    @property
    def name(self) -> str: ...
    @property
    def blocked(self) -> bool: ...


class DeniedTool(Protocol):
    """One denial of a session's log: `domain.gate.session_log.Denial`"""

    @property
    def tool(self) -> str: ...
    @property
    def command(self) -> str: ...


# -- waiting.json -----------------------------------------------------------------------------------


def waits_of(data: object) -> dict[str, Wait]:
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    waits: dict[str, Wait] = {}
    for session, entry in data.items():
        if not isinstance(entry, dict) or set(entry) != {"since", "notified"}:
            raise ValueError(f"{session}: expected exactly since and notified")
        notified = entry["notified"]
        waits[session] = Wait(
            moment(entry["since"], f"{session}.since"),
            None if notified is None else moment(notified, f"{session}.notified"),
        )
    return waits


def load_waiting(path: Path) -> dict[str, Wait]:
    """waiting.json, refused unless every entry is exactly {since, notified}"""
    return read(path, waits_of) or {}


def save_waiting(path: Path, waits: Mapping[str, Wait]) -> None:
    record = {
        session: {"since": w.since.isoformat(), "notified": None if w.notified is None else w.notified.isoformat()}
        for session, w in sorted(waits.items())
    }
    write(path, record, ordered=False)


def attend(
    path: Path,
    sessions: Iterable[Blockable],
    config: Callable[[], AgentsConfig],
    now: dt.datetime,
    dry_run: bool,
    stop: Callable[[str], None],
) -> tuple[Waiting, ...]:
    """Spec 003's waiting step: record each blocked session's wait, and stop one that waited
    max_wait_minutes (> 0). It sends no notification (D-161). With none blocked it only drops
    the record and reads nothing. A failed stop raises after saving the record with that
    session's entry kept, so the next tick tries again"""
    blocked = [s for s in sessions if s.blocked]
    if not blocked:
        if path.exists() and not dry_run:
            path.unlink()
        return ()
    agents = config()  # the checkout as it stands: a busy tick never moves it
    limit = dt.timedelta(minutes=agents.max_wait_minutes)
    known = load_waiting(path)
    waits: dict[str, Wait] = {}  # only the blocked sessions: any other entry is dropped
    report = []
    for index, s in enumerate(blocked):
        wait = known.get(s.id) or Wait(now, None)
        minutes = max(0, int((now - wait.since).total_seconds() // 60))
        expired = agents.max_wait_minutes > 0 and now - wait.since >= limit
        if expired and not dry_run:
            try:
                stop(s.id)
            except ShipmillError:
                rest = {b.id: known.get(b.id) or Wait(now, None) for b in blocked[index:]}
                save_waiting(path, waits | rest)
                raise
        if not expired:  # a stopped session's entry is dropped
            waits[s.id] = wait
        report.append(Waiting(GateSession(s.id), s.name, wait.since, minutes, expired))
    if not dry_run:
        save_waiting(path, waits)
    return tuple(report)


# -- needs-decision.json ----------------------------------------------------------------------------


def load_decisions(path: Path) -> dict[int, Wait]:
    """needs-decision.json: waiting.json's shape, keyed by item number"""
    waits = load_waiting(path)
    for key in waits:
        if not key.isascii() or not key.isdigit() or key.startswith("0"):
            raise malformed(path, ValueError(f"{key[:50]!r} is not an item number"))
    return {int(key): wait for key, wait in waits.items()}


def save_decisions(path: Path, waits: Mapping[int, Wait]) -> None:
    save_waiting(path, {str(item): wait for item, wait in waits.items()})


def ask(path: Path, items: Sequence[int], now: dt.datetime, dry_run: bool) -> tuple[Asked, ...]:
    """Spec 005's record, on a headless tick that read the state: each of items, the NEEDS_DECISION
    row's, in needs-decision.json, since the first tick that saw it wait. It sends
    no notification (D-161): the needs-decision comment's mention is what reaches the
    maintainer. With no item waiting it only drops the record and reads nothing"""
    if not items:
        if path.exists() and not dry_run:
            path.unlink()
        return ()
    known = load_decisions(path)
    waits: dict[int, Wait] = {}  # only the waiting items: any other entry is dropped
    report = []
    for item in items:
        wait = known.get(item) or Wait(now, None)
        hours = max(0, int((now - wait.since).total_seconds() // 3600))
        waits[item] = wait
        report.append(Asked(item, wait.since, hours))
    if not dry_run:
        save_decisions(path, waits)
    return tuple(report)


# -- denied.json ------------------------------------------------------------------------------------


def denied_of(data: object) -> dict[str, Denied]:
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    found: dict[str, Denied] = {}
    for tool, entry in data.items():
        if not isinstance(entry, dict) or set(entry) != {"command", "session", "at", "notified"}:
            raise ValueError(f"{tool}: expected exactly command, session, at, and notified")
        if not isinstance(entry["command"], str) or not isinstance(entry["session"], str):
            raise ValueError(f"{tool}: command and session must be strings")
        notified = entry["notified"]
        found[tool] = Denied(
            entry["command"],
            GateSession(entry["session"]),
            moment(entry["at"], f"{tool}.at"),
            None if notified is None else moment(notified, f"{tool}.notified"),
        )
    return found


def load_denied(path: Path) -> dict[str, Denied]:
    """denied.json, refused unless every entry is exactly {command, session, at, notified}"""
    return read(path, denied_of) or {}


def save_denied(path: Path, denied: Mapping[str, Denied]) -> None:
    write(path, {tool: d.record() for tool, d in sorted(denied.items())})


def denied_step(
    state: Path,
    session: str | None,
    denials: Callable[[Path, str], Sequence[DeniedTool]],
    now: dt.datetime,
    dry_run: bool,
) -> tuple[str, ...]:
    """Spec 095 (S-095-7): session, the last headless session that ended with a result,
    whatever its end, None without one, and denials, which reads its log; each tool it was denied is recorded once in
    denied.json, with its command, the session, and when, and the tick says so in one line
    naming the session, the tool, and the command. It sends no notification (D-161). A recorded
    tool is neither recorded nor said again. The denial changes nothing else: the session's
    end, its hand, and the tick's launch are as without it. A dry run writes nothing. What it
    did, one line per tool it recorded; () when nothing was new"""
    if session is None:
        return ()
    path = state / DENIED_RECORD
    known = load_denied(path)
    new = [d for d in denials(state, session) if d.tool not in known]
    if not new:
        return ()
    lines = []
    for denial in new:
        entry = Denied(denial.command, GateSession(session), now)
        verb = "would record" if dry_run else "recorded"
        lines.append(f"{verb} denied: {denied_body(denial.tool, entry)}")
        known[denial.tool] = entry
    if not dry_run:
        save_denied(path, known)
    return tuple(lines)


# -- last-result.json and sandbox-read.json ---------------------------------------------------------


def result_of(data: object) -> LastResult:
    if not isinstance(data, dict) or set(data) != LAST_RESULT_KEYS:
        raise ValueError(f"expected exactly {', '.join(sorted(LAST_RESULT_KEYS))}")
    return last_result_of(data)


def load_last_result(path: Path) -> LastResult | None:
    """last-result.json; None before a session ended with a result. A malformed file fails and
    stays for a person to read"""
    return read(path, result_of)


def save_last_result(path: Path, result: LastResult) -> None:
    write(path, result.record())


def sandbox_read_of(data: object) -> GateSession:
    if not isinstance(data, dict) or set(data) != {"session"} or not isinstance(data["session"], str):
        raise ValueError("expected exactly session, a string")
    return GateSession(data["session"])


def load_sandbox_read(path: Path) -> GateSession | None:
    """sandbox-read.json's session; None before a tick read a sandboxed session's log"""
    return read(path, sandbox_read_of)


def save_sandbox_read(path: Path, session: str) -> None:
    write(path, {"session": session})


def note_login(path: Path, passes: bool, now: dt.datetime, dry_run: bool) -> None:
    """#500: a failing login is one episode, kept in claude-auth.json (waiting.json's shape, one entry) since
    its first tick, and ended by a tick whose preflight passes; it sends no notification (D-161). A dry run
    writes nothing"""
    if passes:
        if path.exists() and not dry_run:
            path.unlink()
        return
    episode = load_waiting(path).get("claude") or Wait(now, None)
    if not dry_run:
        save_waiting(path, {"claude": episode})
