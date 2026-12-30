"""The gate's launch record, `gate.json` in its state folder (specs 102 and 116): reading and
writing the launches, whose types are `domain.gate.launch`, and which of them still run. Lifted from
`gate.py`, which imports each name back, for `factory`'s worktrees check (spec 169, slice 22). It imports
no gate"""

import calendar
import datetime as dt
import json
import time
import uuid
from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.gate_records import LIVE
from shipmill.domain.gate.launch import LSTART, UTC, Claimed, Launch, Launches, Process, StartTime
from shipmill.domain.gate.session_state import Deaths
from shipmill.domain.grammar import zoned as moment
from shipmill.policy.agents import Mode
from shipmill.store.gate_records import read, text, write
from shipmill.store.session_log import SessionLog

RECORD = "gate.json"
STARTED_UTC = "started_utc"  # beside started, which an older shipmill reads in the machine's zone (#3837)
UNRELEASED = "unreleased.json"  # the launches gate.json let go before their claims were released (S-157-1)
STARTING = "starting"  # #3809: true until the session's own process is on record; absent then


def claims_of(data: object) -> Claimed:
    """A launch's claims, exactly holder, numbers and until"""
    if not isinstance(data, dict) or set(data) != {"holder", "numbers", "until"}:
        raise ValueError("claims: expected exactly holder, numbers, and until")
    if not isinstance(data["holder"], str) or not isinstance(data["numbers"], list):
        raise ValueError("claims: holder must be a string and numbers a list")
    try:
        holder = Holder(data["holder"])
    except ShipmillError as exc:
        raise ValueError(f"claims: {exc}") from None
    return Claimed(holder, tuple(data["numbers"]), moment(data["until"], "claims.until"))


def claims_record(claims: Claimed) -> dict[str, object]:
    return {"holder": str(claims.holder), "numbers": list(claims.numbers), "until": claims.until.isoformat()}


def launch_of(data: object) -> Launch:
    """One launch object of gate.json; one without mode, as written before headless mode, is an
    interactive launch, one without dead, as written before #500, follows a session that ran,
    one without item, as written before spec 048, names no item (S-048-14), one without stopped
    follows a session the gate never stopped, and one without worktree was written at
    max_sessions 1 or before spec 116"""
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    fingerprint, session = text(data["fingerprint"], "fingerprint"), text(data["session"], "session")
    process = None
    if Mode(data.get("mode", Mode.INTERACTIVE.value)) is Mode.HEADLESS:
        uuid.UUID(session)
        process = Process(data["pid"], data.get(STARTED_UTC, data["started"]))
    deaths = None
    if "dead" in data:
        dead = data["dead"]
        if not isinstance(dead, dict) or set(dead) != {"count", "since"}:
            raise ValueError("dead: expected exactly count and since")
        deaths = Deaths(dead["count"], moment(dead["since"], "dead.since"))
    at = moment(data["at"], "at")
    item = data.get("item")  # S-048-14: absent in one written before spec 048
    stopped = moment(data["stopped"], "stopped") if "stopped" in data else None
    credential = data.get("credential")  # spec 089: absent in one written before it
    sandboxed = data.get("sandboxed", False)  # spec 087: absent in one written before it, or unsandboxed
    claims = claims_of(data["claims"]) if "claims" in data else None  # spec 102
    worktree = None
    if "worktree" in data:  # spec 116: absent at max_sessions 1, and in one written before it
        if not isinstance(data["worktree"], str) or not data["worktree"]:
            raise ValueError(f"worktree must be a non-empty path, got {data['worktree']!r}")
        worktree = Path(data["worktree"])
    return Launch(
        fingerprint,
        session,
        at,
        process,
        deaths,
        item,
        stopped,
        credential,
        sandboxed,
        claims,
        worktree,
        data.get(STARTING, False),
    )


def malformed(path: Path, exc: Exception) -> ShipmillError:
    """A gate.json the gate can't read. It names the sessions still running, which nothing else
    records, so unlike the gate's other state files its fix never deletes it: it is moved aside
    once none of them runs"""
    return ShipmillError(
        f"{path} is malformed ({exc}); it records the sessions the gate started, which may still run",
        f"check that no session {path} names still runs, then mv {path} {path}.malformed",
    )


def load_launches(path: Path) -> Launches | None:
    """gate.json, its newest launch and its live list (spec 116); None without the file"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        live = None
        if LIVE in data:
            if not isinstance(data[LIVE], list):
                raise ValueError(f"live must be a list of launches, got {data[LIVE]!r}")
            live = tuple(launch_of(entry) for entry in data[LIVE])
        newest = launch_of({k: v for k, v in data.items() if k != LIVE})
        others = None if live is None else tuple(_probed(path.parent, launch) for launch in live)
        return Launches(_probed(path.parent, newest), others)
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise malformed(path, exc) from None


def _probed(state: Path, launch: Launch) -> Launch:
    """#3809: a launch still starting, with the probe of its session's log"""
    return replace(launch, log_held=partial(_held, state, launch.session)) if launch.starting else launch


def _held(state: Path, session: str) -> bool:
    return SessionLog.of(state, session).held()


def load_unreleased(path: Path) -> tuple[Launch, ...]:
    """The launches whose end is recorded and whose claims wait for the host's pause to end; none without the file"""

    def launches(data: object) -> tuple[Launch, ...]:
        if not isinstance(data, list):
            raise ValueError("expected a list of launches")
        return tuple(launch_of(entry) for entry in data)

    return read(path, launches) or ()


def save_unreleased(path: Path, launches: Sequence[Launch]) -> None:
    """Without one left the file goes"""
    if launches:
        write(path, [launch_record(launch) for launch in launches], ordered=False)
    else:
        path.unlink(missing_ok=True)


def load_launch(path: Path) -> Launch | None:
    """gate.json's newest launch, as launch_of reads it; None without the file"""
    found = load_launches(path)
    return None if found is None else found.newest


def save_launch(path: Path, launch: Launch) -> None:
    """gate.json with launch as its newest, keeping the live list the file holds, if any"""
    found = load_launches(path)
    others = None if found is None else found.live
    kept = None if others is None else tuple(o for o in others if o.session != launch.session)
    save_launches(path, Launches(launch, kept))


def save_launches(path: Path, launches: Launches) -> None:
    """gate.json: the newest launch's object, and live only when launches has it (spec 116),
    written to a temporary file and moved into place, so no reader finds half a file"""
    record = launch_record(launches.newest)
    if launches.live is not None:
        record[LIVE] = [launch_record(launch) for launch in launches.live]
    write(path, record, ordered=False)


def zoned_start(started: str | None) -> str | None:
    """A process's start time as a release before #3837 records and compares it, in the machine's zone, so a host
    that goes back to one still finds the session"""
    if started is None or not started.endswith(UTC):
        return started
    return time.ctime(calendar.timegm(time.strptime(started.removesuffix(UTC), LSTART)))


def launch_record(launch: Launch) -> dict[str, object]:
    """An interactive launch's record is the one written before headless mode; dead is written
    only after a run of dead sessions (#500), stopped only once a STALLED tick stopped it,
    worktree only with max_sessions above 1 (spec 116), and starting only until the session's
    own process is on record: before it, pid and started are the tick's, so a release that
    doesn't know the key finds the launch running while the tick is (#3809)"""
    record: dict[str, object] = {"fingerprint": launch.fingerprint, "session": launch.session}
    if launch.item is not None:  # S-048-14: beside its fingerprint
        record["item"] = launch.item
    record["at"] = launch.at.isoformat()
    if launch.process is not None:
        record |= {
            "mode": Mode.HEADLESS.value,
            "pid": launch.process.pid,
            "started": zoned_start(launch.process.started),
        }
        if launch.process.started is not None and launch.process.started.endswith(UTC):
            record[STARTED_UTC] = launch.process.started
    if launch.deaths is not None:
        record["dead"] = {"count": launch.deaths.count, "since": launch.deaths.since.isoformat()}
    if launch.stopped is not None:
        record["stopped"] = launch.stopped.isoformat()
    if launch.credential is not None:
        record["credential"] = launch.credential
    if launch.sandboxed:  # spec 087: an unsandboxed launch's record is the one before it
        record["sandboxed"] = True
    if launch.claims is not None:  # spec 102: a launch that claimed nothing has the record before it
        record["claims"] = claims_record(launch.claims)
    if launch.worktree is not None:  # spec 116: written only with max_sessions above 1
        record["worktree"] = str(launch.worktree)
    if launch.starting:
        record[STARTING] = True
    return record


def running_launches(launches: Launches | None, started: StartTime, now: dt.datetime) -> set[str]:
    """The sessions of gate.json whose process runs (D-17), and those launched at now, this
    tick's, whose process has only just started"""
    every = () if launches is None else (launches.newest, *launches.others)
    return {o.session for o in every if o.at == now or o.runs(started)}
