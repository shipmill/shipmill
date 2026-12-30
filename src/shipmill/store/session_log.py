"""A headless session's log, `sessions/<session id>.log` in the gate's state folder (D-17), which the
session writes and the gate reads: its tail, its events, and when it last grew. What they say is
`domain.gate.session_log`'s and `domain.gate.session_end`'s"""

import datetime as dt
import os
import sys
from collections.abc import Collection, Generator, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import session_end, session_state
from shipmill.domain.gate.credential_pause import limit_resets, newest_reset
from shipmill.domain.gate.gate_records import RETENTION, End, Hand, LastResult, SandboxRefused
from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_log import (
    Denial,
    checked_event,
    denials_of,
    has_result,
    last_line,
    stream_event,
    stream_last_line,
)
from shipmill.domain.gate.session_state import Dead, counted

SESSIONS = "sessions"  # a headless session's log, <uuid>.log, under the state directory (D-17)
LOG_TAIL = 64 * 1024  # how much of a session's log the gate reads, from its end
if sys.platform == "win32":

    def _free(handle: IO[bytes]) -> bool:
        """The gate starts no headless session there; a log nobody can ask about counts as held"""
        return False

else:
    import fcntl

    def _free(handle: IO[bytes]) -> bool:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True


STREAM_HEAD = 256 * 1024  # how much of a session's log's start tells stream-json from text (S-048-17)


@dataclass(frozen=True, slots=True)
class SessionLog:
    """One session's log. A read of a malformed event fails, its fix reading the log, so an end is
    never guessed from a log shipmill can't read (spec 089)"""

    path: Path
    session: str

    @classmethod
    def of(cls, state: Path, session: str) -> SessionLog:
        return cls(state / SESSIONS / f"{session}.log", session)

    @property
    def exists(self) -> bool:
        return self.path.is_file()

    def held(self) -> bool:
        """#3809: whether a process holds the log. `host.claude_session.spawn_detached` locks it and hands the
        session the locked file as its output, so the lock lasts until the session, and what it started with
        the same output, are gone"""
        try:
            with self.path.open("rb") as handle:
                return not _free(handle)
        except FileNotFoundError:
            return False

    def written(self, launched: dt.datetime) -> dt.datetime:
        """The log's last write, its modification time; the launch itself when the log is gone, as
        the gate creates it when it starts the session"""
        if not self.exists:
            return launched
        return dt.datetime.fromtimestamp(self.path.stat().st_mtime, tz=dt.UTC)

    def tail(self) -> str:
        """The end of the log, LOG_TAIL bytes at most, as text"""
        with self.path.open("rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            handle.seek(max(0, size - LOG_TAIL))
            return handle.read().decode("utf-8", errors="replace")

    def lines(self) -> list[str]:
        """The log's tail as whole lines: the first is left out when the tail cut it"""
        lines = self.tail().splitlines()
        return lines[1:] if self.path.stat().st_size > LOG_TAIL else lines

    def streams(self) -> bool:
        """Written with --output-format stream-json (S-048-17): a line of its head is an event. One
        written before spec 048 is the text `claude -p` prints at its end, none is"""
        with self.path.open("rb") as handle:
            head = handle.read(STREAM_HEAD).decode("utf-8", errors="replace")
        return any(stream_event(line) is not None for line in head.splitlines())

    def checked(self, event: Mapping[str, object]) -> Mapping[str, object]:
        try:
            return checked_event(event)
        except ValueError as exc:
            raise ShipmillError(
                f"session {self.session}'s log {self.path} is malformed: {exc};"
                " shipmill can't tell how the session ended",
                f"tail -n 20 {self.path}",
            ) from None

    def events(self, lines: Sequence[str]) -> list[Mapping[str, object]]:
        """The stream-json events of the tail's lines, each checked (checked_event)"""
        return [self.checked(found) for line in lines if (found := stream_event(line)) is not None]

    def every_event(self) -> Generator[Mapping[str, object]]:
        """The whole log's events, unchecked, line by line, never in full into memory"""
        with self.path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if (found := stream_event(line)) is not None:
                    yield found

    def end(self, stopped: bool) -> End:
        """Spec 089 (S-089-1): how the session ended, once its process is gone: error with no log,
        else as text_end or stream_end reads it; stopped, a STALLED tick stopped it"""
        if not self.exists:
            return End.ERROR
        if not self.streams():
            return session_end.text_end(self.tail())
        lines = self.lines()
        return session_end.stream_end(self.events(lines), lines, self._github_end, stopped)

    def _github_end(self) -> End | None:
        with closing(self.every_event()) as events:
            return session_end.github_end(self.checked(e) for e in events)

    def account_refused(self) -> bool:
        """#2493: whether it reads as refused_by_claude; False for no log, or one not stream-json"""
        if not self.exists or not self.streams():
            return False
        lines = self.lines()
        return session_end.refused_by_claude(self.events(lines), lines)

    def ended_with_result(self) -> bool:
        """Spec 048: a stream-json log whose last `result` event is a successful one"""
        return self.exists and self.streams() and has_result(self.lines())

    def last_line(self) -> str:
        """Its last line as a person reads it; "" for an empty log or none"""
        if not self.exists:
            return ""
        return stream_last_line(self.lines()) if self.streams() else last_line(self.tail())

    def denials(self) -> list[Denial]:
        """The tool calls the session was denied, read from the tail (spec 095)"""
        if not self.exists or not self.streams():
            return []
        return denials_of(self.events(self.lines()))

    def touched(self, repo: str) -> tuple[int, ...]:
        """Spec 138 (S-138-3): the numbers of repo's items its `shipmill gh` writes named, read from
        the whole log; none for a log not stream-json"""
        if not self.streams():
            return ()
        with closing(self.every_event()) as events:
            return session_end.touched((self.checked(e) for e in events), repo)

    def refused(self) -> SandboxRefused | None:
        """S-087-14: what the sandbox refused, read from the whole log; None when it is gone"""
        if not self.exists:
            return None
        with closing(self.every_event()) as events:
            return session_end.refusals(events, self.session)


def session_ended(state: Path, launch: Launch) -> End:
    """How a launch's headless session ended, read from its log (spec 089)"""
    return SessionLog.of(state, launch.session).end(launch.stopped is not None)


def hand_died(state: Path, hand: Hand) -> dt.datetime:
    """When a hand's headless session ended: its log's last write, else, its log gone, the hand
    itself (spec 089's backoff counts from it, S-089-11)"""
    return SessionLog.of(state, hand.session).written(hand.at)


def hand_end(state: Path, last: Launch | None, session: str) -> End | None:
    """A hand's session's end, as session_end reads it, save the last launch's when it was
    interactive, as in a gate switched to headless since: that session leaves no log, so its
    hand records no end (spec 089's Out of scope)"""
    if last is not None and last.process is None and last.session == session:
        return None
    stopped = last is not None and last.session == session and last.stopped is not None
    return SessionLog.of(state, session).end(stopped)


def ended_dead(last: Launch | None, state: Path) -> Dead | None:
    """#500, spec 089: the last headless launch, once still_working found its process gone,
    when it ended dead: its end, as session_end reads it from its log, is anything but ok
    (limit, auth, or error), however long it ran; DEAD_WITHIN decides nothing here (S-089-1).
    A session a STALLED tick stopped ended error, and so did one whose log is gone. An
    interactive launch has no log: listed_dead reads it. Its end is its log's modification
    time, the log's last write, which the summary shows with the log's last line"""
    if last is None or last.process is None:
        return None
    end = session_ended(state, last)
    if end is End.OK:
        return None
    log = SessionLog.of(state, last.session)
    seconds = max(0, int((log.written(last.at) - last.at).total_seconds()))
    auth = end is End.AUTH
    refused = auth and log.account_refused()
    return Dead(
        last.session, log.path, seconds, auth, log.last_line(), counted(last.deaths, last.at), end=end, refused=refused
    )


def listed_dead(last: Launch | None, sessions: Sequence[Session], now: dt.datetime) -> Dead | None:
    """#500: the last interactive launch, when `claude agents` lists it finished and it ended
    dead: its state is failed, or done by a tick within DEAD_WITHIN of its launch. Claude Code
    shows no time a session became done, so a later tick can't tell a quick death from a long
    run, and reads it as one that ran; so does a session `claude agents` no longer lists"""
    if last is None or last.process is not None:
        return None
    found = next((s for s in sessions if s.id == last.session), None)
    if found is None or not found.finished:
        return None
    return session_state.listed_dead(last.session, last.at, found.state, counted(last.deaths, last.at), now)


def ended_with_result(
    last: Launch | None, state: Path, sessions: Sequence[Session], now: dt.datetime
) -> LastResult | None:
    """Spec 048: the last launch, once it ended, when it ended with a result: a headless one
    whose stream-json log holds a successful `result` event, ended at the log's last write; an
    interactive one `claude agents` lists done, ended by now, the tick that saw it. The caller
    asks only when it didn't end dead (ended_dead, listed_dead), which a quick done is"""
    if last is None:
        return None
    if last.process is not None:
        log = SessionLog.of(state, last.session)
        return (
            LastResult(GateSession(last.session), ItemLine(last.named), log.written(last.at))
            if log.ended_with_result()
            else None
        )
    found = next((s for s in sessions if s.id == last.session), None)
    if found is None or not found.finished or found.state != "done":
        return None
    return LastResult(GateSession(last.session), ItemLine(last.named), now)


def session_resets(state: Path, session: str) -> dt.datetime | None:
    """Spec 089 (S-089-5): the newest resetsAt a headless session's log carries, None when its
    log carries none or isn't stream-json"""
    log = SessionLog.of(state, session)
    if not log.exists or not log.streams():
        return None
    events = log.events(log.lines())
    try:
        return newest_reset(limit_resets(events))
    except ValueError as exc:
        raise ShipmillError(
            f"session {session}'s log {log.path} is malformed: {exc}", f"tail -n 20 {log.path}"
        ) from None


def prune_logs(folder: Path, now: dt.datetime, named: Collection[str], keep: dt.timedelta = RETENTION) -> int:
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
