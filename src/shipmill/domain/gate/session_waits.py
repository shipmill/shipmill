"""Spec 173, slice 9: what a gate records of a wait and of a tool a session was denied: a blocked session's
or an item's `Wait` (`waiting.json`, `needs-decision.json`), what one tick did for each (`Waiting`,
`Asked`), and `Denied` (`denied.json`). Reading and writing the files is `store.session_waits`'.
Lifted from `gate.py`"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.gate.gate_session import GateSession


@dataclass(frozen=True, slots=True)
class Wait:
    """A blocked session's entry in waiting.json: since is the first tick that saw it
    blocked. notified is the last desktop notification sent for it before D-161 removed the
    notifier: the gate sends none and writes None, and keeps the key so the file's shape is
    unchanged"""

    since: dt.datetime
    notified: dt.datetime | None


def span(minutes: int) -> str:
    """A wait as people read it: whole minutes under an hour, whole hours from then on"""
    return f"{minutes}m" if minutes < 60 else f"{minutes // 60}h"


@dataclass(frozen=True, slots=True)
class Waiting:
    """What one tick did for one blocked session; on a dry run, what it would have done"""

    session: GateSession
    name: str
    since: dt.datetime
    waited_minutes: int
    stopped: bool

    def line(self, dry_run: bool) -> str:
        if self.stopped:
            verb = "would stop" if dry_run else "stopped"
            return f"{verb} {self.session} after {span(self.waited_minutes)} waiting: {self.name}"
        return f"{self.session} waiting {span(self.waited_minutes)}"

    def record(self) -> dict[str, object]:
        return {
            "session": self.session,
            "name": self.name,
            "since": self.since.isoformat(),
            "waited_minutes": self.waited_minutes,
            "stopped": self.stopped,
        }


@dataclass(frozen=True, slots=True)
class Asked:
    """An item waiting on a decision as one tick recorded it (spec 005): since when, and for
    how many whole hours"""

    item: int
    since: dt.datetime
    waited_hours: int

    def record(self) -> dict[str, object]:
        return {"item": self.item, "since": self.since.isoformat(), "waited_hours": self.waited_hours}


@dataclass(frozen=True, slots=True)
class Denied:
    """A tool a headless session was denied, as denied.json records it (S-095-7): the command,
    the session, and when. notified is when its notification went out before D-161 removed the
    notifier: the gate sends none and writes None, and keeps the key so the file's shape is
    unchanged"""

    command: str
    session: GateSession
    at: dt.datetime
    notified: dt.datetime | None = None

    def record(self) -> dict[str, object]:
        when = None if self.notified is None else self.notified.isoformat()
        return {"command": self.command, "session": self.session, "at": self.at.isoformat(), "notified": when}


def denied_body(tool: str, denied: Denied) -> str:
    called = f" ({denied.command})" if denied.command else ""
    return (
        f"session {denied.session} was denied {tool}{called}: allow it in the gate's allowlist or "
        "[agents.sandbox], or leave it denied"
    )
