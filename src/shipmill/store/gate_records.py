"""Spec 169 section 6 (S-169-21): the codec of the gate's records, whose types are
`domain.gate.gate_records`: `tick.json`, `ticks.jsonl`, `sessions.jsonl`, `handed.json` and `prune.json`
in a gate's state folder, their names, the keys each holds, and reading and writing them. Lifted from
`gate.py`, `walk.py` and `history.py`, which are gone.

A file keeps the form it had: a gate may run on an older release than the one that wrote the file
(D-164), and a host may go back to one, so `load_tick` ignores a key it doesn't know, every key
added since the first form may be missing, and nothing here writes a key an older reader refuses.
It imports no gate, no walk and no GitHub client, so a read of a gate loads none of them.
"""

import contextlib
import datetime as dt
import json
import math
import os
import secrets
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import replace
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import (
    CATCH_UP_KEY,
    LIVE,
    MAX_SESSIONS,
    NOT_TAKEN,
    PATCH_DRIFTED,
    PHASES_KEY,
    PRECHECK_WHY,
    PRECHECKED,
    PRUNE_KEY,
    READS_AS,
    REFUSED,
    RETENTION,
    SANDBOX_GRANT,
    SANDBOX_REFUSALS,
    SWEPT_KEY,
    SWITCHED_KEY,
    UNPUSHED,
    WAKE,
    After,
    Backoff,
    CatchUp,
    End,
    Failing,
    Hand,
    Handed,
    HandedPull,
    HandWhy,
    Head,
    How,
    InFlight,
    Landed,
    LastResult,
    Launched,
    LiveRecord,
    LiveRunning,
    NotTaken,
    Phases,
    PrecheckRun,
    PruneRecord,
    PruneRun,
    Reader,
    ReadsAs,
    Running,
    SandboxRefused,
    SessionEnd,
    SweepMark,
    Switch,
    TickLine,
    TickRecord,
    TickSeen,
    Unpushed,
    Wait,
    WaitFrom,
    Waits,
)
from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.domain.gate.tick_items import ITEMS, NEXT
from shipmill.domain.grammar import LOGIN, REFUSAL_KEY, SUBJECT_KEY, WAITED
from shipmill.domain.grammar import zoned as moment
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.state import StateName
from shipmill.domain.items.step import Step
from shipmill.domain.items.walk import ClauseHold, GateRecord, Walk, WalkReading
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.version import Version
from shipmill.policy.refused_key import RefusedKey

type Move = Callable[[Path, Path], None]


def put(path: Path, raw: bytes, move: Move = os.replace) -> None:
    """The one way to write a state file (#3871): raw written to a temporary file beside path that only this
    call writes, then moved into place, so a reader never finds half a file and two writers of one file never
    rename each other's away (#3820). The file is created as a plain write creates it, its mode what the umask
    leaves. One the disk refuses is a shipmill error naming path; the temporary file is removed, and path stays
    as it was"""
    temp = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666), "wb") as handle:
            handle.write(raw)
        move(temp, path)
    except OSError as exc:  # a full disk, say (#3809)
        raise ShipmillError(
            f"{path} can't be written: {exc}", f"make room on its disk, or make {path.parent} writable"
        ) from exc
    finally:
        with contextlib.suppress(OSError):
            temp.unlink(missing_ok=True)


def write(path: Path, data: object, ordered: bool = True, move: Move = os.replace) -> None:
    """data as JSON, through put; ordered, its keys sorted"""
    put(path, (json.dumps(data, indent=2, sort_keys=ordered) + "\n").encode("utf-8"), move)


def malformed(path: Path, exc: Exception) -> ShipmillError:
    """A state file the gate can't read; its fix, deleting it, goes in tick.json (spec 048)"""
    return ShipmillError(f"{path} is malformed ({exc}); delete it to start over", f"rm {path}")


def read[Found](path: Path, of: Callable[[object], Found]) -> Found | None:
    """What of makes of a state file's JSON; None without the file. JSON that isn't, or that of
    refuses, fails naming the path"""
    if not path.is_file():
        return None
    try:
        return of(json.loads(path.read_text(encoding="utf-8")))
    except (KeyError, TypeError, ValueError) as exc:  # json.JSONDecodeError is a ValueError
        raise malformed(path, exc) from None


def text(value: object, what: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be a string")
    return value


# -- prune.json -------------------------------------------------------------------------------------


PRUNE = "prune.json"  # the last prune's attempt: when, whether it worked, and since when it fails (spec 045)
PRUNE_KEYS = {"at", "ok", "error", "failing_since", "removed"}


def load_prune(path: Path) -> PruneRecord | None:
    """prune.json; None before a prune wrote one. A malformed file fails"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or set(data) != PRUNE_KEYS:
            raise ValueError(f"expected exactly {', '.join(sorted(PRUNE_KEYS))}")
        ok, error, since, removed = data["ok"], data["error"], data["failing_since"], data["removed"]
        if not isinstance(ok, bool):
            raise ValueError("ok must be true or false")
        if error is not None and not isinstance(error, str):
            raise ValueError("error must be a string or null")
        if not isinstance(removed, int) or isinstance(removed, bool):
            raise ValueError("removed must be an integer")
        at = moment(data["at"], "at")
        return PruneRecord(at, ok, error, None if since is None else moment(since, "failing_since"), removed)
    except ValueError as exc:  # json.JSONDecodeError is one
        raise malformed(path, exc) from None


def save_prune(path: Path, record: PruneRecord) -> None:
    """Through write, so a tick never leaves half a file; its keys in the order they always had"""
    since = None if record.failing_since is None else record.failing_since.isoformat()
    data = {"at": record.at.isoformat(), "ok": record.ok, "error": record.error, "failing_since": since}
    write(path, data | {"removed": record.removed}, ordered=False)


# -- handed.json ------------------------------------------------------------------------------------


HANDED = "handed.json"  # each handed item's fingerprint, its session, and when
HAND_KEYS = frozenset({"session", "at"})
HAND_EXTRA = frozenset({"idle", "waits", "wake", "ended", "errors", "until"})
PULL_KEYS = frozenset({"head", "rollup"})
ENDS = ", ".join(e.value for e in End)


def hand_of(key: str, entry: object) -> Hand:
    """One hand as handed.json holds it; one without ended, as written before spec 089 or
    while its session runs, loads with ended None (S-089-2)"""
    if not isinstance(entry, dict) or not HAND_KEYS <= set(entry) <= HAND_KEYS | PULL_KEYS | HAND_EXTRA:
        raise ValueError(
            f"{key}: expected session and at, head and rollup or neither,"
            " and idle, waits, wake, ended, errors, until or not"
        )
    if not isinstance(entry["session"], str) or not entry["session"]:
        raise ValueError(f"{key}: session must be a non-empty string")
    head = None
    if set(entry) & PULL_KEYS:
        sha, state = entry.get("head"), entry.get("rollup")
        if not set(entry) >= PULL_KEYS or not isinstance(sha, str) or not sha:
            raise ValueError(f"{key}: a pull request's hand needs a head SHA and its rollup")
        if state is not None and not isinstance(state, str):
            raise ValueError(f"{key}: rollup must be a string or null")
        head = Head(sha, state)
    idle = entry.get("idle", False)
    if not isinstance(idle, bool):
        raise ValueError(f"{key}: idle must be true or false")
    if idle and SUBJECT_KEY.fullmatch(key) is None:
        raise ValueError(f"{key}: only a subject's hand is idle")
    waits = None
    if "waits" in entry:  # spec 092 (S-092-2)
        named = entry["waits"]
        found = WAITED.fullmatch(named) if isinstance(named, str) else None
        if found is None:
            raise ValueError(f"{key}: waits must be <owner/repo>#<N>, got {named!r}")
        if not idle:
            raise ValueError(f"{key}: only an idle hand has waits")
        waits = ItemRef(found[1], int(found[2]))
    wake = "wake" in entry  # spec 092 (S-092-5)
    if wake and entry["wake"] != WAKE:
        raise ValueError(f"{key}: wake must be {WAKE!r}, got {entry['wake']!r}")
    if wake and SUBJECT_KEY.fullmatch(key) is None:
        raise ValueError(f"{key}: only a subject's hand has wake")
    ended = None
    if "ended" in entry:
        if not isinstance(entry["ended"], str) or entry["ended"] not in End:
            raise ValueError(f"{key}: ended must be one of {ENDS}, got {entry['ended']!r}")
        ended = End(entry["ended"])
    errors = entry.get("errors", 0)
    if isinstance(errors, bool) or not isinstance(errors, int) or errors < 1 and "errors" in entry:
        raise ValueError(f"{key}: errors must be a positive count, got {errors!r}")
    until = moment(entry["until"], f"{key}.until") if "until" in entry else None
    if until is not None and (ended is not End.ERROR or errors < 1):
        raise ValueError(f"{key}: only a hand whose session ended error, with errors, has until")
    return Hand(
        GateSession(entry["session"]), moment(entry["at"], f"{key}.at"), head, idle, ended, errors, until, waits, wake
    )


def load_handed(path: Path) -> Handed:
    """handed.json's hands; none before the gate handed any.
    A malformed file fails, as the gate's other state files do"""
    if not path.is_file():
        return Handed()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return Handed({key: hand_of(key, entry) for key, entry in data.items()})
    except ValueError as exc:
        raise malformed(path, exc) from None


def save_handed(path: Path, handed: Handed) -> None:
    """handed.json with these hands, by key"""
    write(path, {k: h.record() for k, h in handed.hands.items()})


# -- tick.json --------------------------------------------------------------------------------------


TICK = "tick.json"  # the last real tick's decision or error, its fix, and its run of failing ticks (spec 048)
TICK_KEYS = {"at", "action", "reason", "fix", "failing", "running", "in_flight"}


def items_of(data: Mapping[str, object]) -> Mapping[str, object] | None:
    """S-149-10: tick.json's items and next as a tick wrote them, None without items or when a
    later or earlier release wrote them in another form: nothing reads them back to decide
    anything, so they never fail a later tick (D-164)"""
    found = data.get(ITEMS)
    if not isinstance(found, list) or not all(isinstance(r, dict) for r in found):
        return None
    after = data.get(NEXT)
    return {ITEMS: found} | ({NEXT: after} if isinstance(after, dict) else {})


def load_tick_seen(path: Path) -> TickSeen | None:
    """tick.json's start and item records; None before a real tick wrote one. A file that isn't
    a JSON object with the required keys, or whose `at` isn't a time with its zone, fails as
    `gate.load_tick` fails it; the keys this doesn't read are `gate.load_tick`'s to check"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not set(data) >= TICK_KEYS:
            raise ValueError(f"expected an object with {', '.join(sorted(TICK_KEYS))}")
        return TickSeen(moment(data["at"], "at"), items_of(data))
    except ValueError as exc:  # json.JSONDecodeError is one
        raise malformed(path, exc) from None


LIVE_KEYS = {LIVE, MAX_SESSIONS}
AFTER_KEYS = {PRUNE_KEY, CATCH_UP_KEY}
PRUNE_RUN_KEYS = {"ran", "error"}
CATCH_UP_KEYS = {"branch", "behind", "how", "error"}


def sweep_mark_of(value: object) -> SweepMark:
    """tick.json's sweep, as record writes it"""
    if isinstance(value, bool):
        return SweepMark(value)
    if not isinstance(value, dict) or set(value) != {"until", "count"}:
        raise ValueError(f"{SWEPT_KEY} must be true, false, or the back-off's until and count")
    count = value["count"]
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise ValueError(f"{SWEPT_KEY}.count must be a positive count")
    return SweepMark(False, Backoff(moment(value["until"], f"{SWEPT_KEY}.until"), count))


def prune_run_of(value: object) -> PruneRun:
    """tick.json's prune, as PruneRun.record writes it on a real tick (#2484)"""
    if not isinstance(value, dict) or set(value) != PRUNE_RUN_KEYS:
        raise ValueError(f"{PRUNE_KEY}: expected exactly {', '.join(sorted(PRUNE_RUN_KEYS))}")
    ran, error = value["ran"], value["error"]
    if not isinstance(ran, bool):
        raise ValueError(f"{PRUNE_KEY}.ran must be true or false")
    return PruneRun(ran, None if error is None else text(error, f"{PRUNE_KEY}.error"))


def catch_up_of(value: object) -> CatchUp | None:
    """tick.json's catch_up, as CatchUp.record writes it, or null when off (#2484)"""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != CATCH_UP_KEYS:
        raise ValueError(f"{CATCH_UP_KEY}: expected exactly {', '.join(sorted(CATCH_UP_KEYS))}, or null")
    branch, behind, how, error = value["branch"], value["behind"], value["how"], value["error"]
    if isinstance(behind, bool) or not isinstance(behind, int) or behind < 0:
        raise ValueError(f"{CATCH_UP_KEY}.behind must be a count")
    return CatchUp(
        None if branch is None else text(branch, f"{CATCH_UP_KEY}.branch"),
        behind,
        None if how is None else How(text(how, f"{CATCH_UP_KEY}.how")),
        None if error is None else text(error, f"{CATCH_UP_KEY}.error"),
    )


REFUSAL_KEYS = {"key", "spec", "off", "fix"}
REFUSAL_WHY = "why"  # a malformed key's fault (spec 087); a removed key's entry has none


def refused_of(value: object) -> tuple[RefusedKey, ...]:
    """tick.json's refused: a list of {key, spec, off, fix}, a malformed key's with its why, as
    RefusedKey.record writes each"""
    if not isinstance(value, list):
        raise ValueError("refused must be a list of refusals")
    found = []
    for entry in value:
        if not isinstance(entry, dict) or set(entry) - {REFUSAL_WHY} != REFUSAL_KEYS:
            raise ValueError(f"refused: expected exactly {', '.join(sorted(REFUSAL_KEYS))}, and optionally why")
        key = REFUSAL_KEY.fullmatch(text(entry["key"], "refused.key"))
        if key is None:
            raise ValueError(f"refused.key must read [table] key, got {entry['key']!r}")
        spec, off, fix = (text(entry[k], f"refused.{k}") for k in ("spec", "off", "fix"))
        why = text(entry[REFUSAL_WHY], "refused.why") if REFUSAL_WHY in entry else ""
        if REFUSAL_WHY in entry and not why:
            raise ValueError("refused.why must not be empty")
        found.append(RefusedKey(key.group(1), key.group(2), spec, off, fix, why=why))
    return tuple(found)


def minutes_of(value: object, what: str) -> int | None:
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
        raise ValueError(f"{what} must be a whole number of minutes or null")
    return value


RUNNING_KEYS = {"session", "item", "minutes", "log_grew"}


def running_of(value: object) -> Running | None:
    """tick.json's running: --json's own (S-048-16), or null"""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != RUNNING_KEYS:
        raise ValueError(f"running: expected exactly {', '.join(sorted(RUNNING_KEYS))}, or null")
    item = value["item"]
    return Running(
        text(value["session"], "running.session"),
        None if item is None else text(item, "running.item"),
        minutes_of(value["minutes"], "running.minutes"),
        minutes_of(value["log_grew"], "running.log_grew"),
    )


LIVE_ENTRY_KEYS = RUNNING_KEYS | {"worktree"}


def live_of(value: object, cap: object) -> LiveRecord:
    """tick.json's live and max_sessions, as live_keys writes them (S-116-16): a list of
    running's objects, each with its worktree, a path or null"""
    if not isinstance(value, list):
        raise ValueError(f"{LIVE} must be a list of sessions")
    found = []
    for entry in value:
        if not isinstance(entry, dict) or set(entry) != LIVE_ENTRY_KEYS:
            raise ValueError(f"{LIVE}: expected exactly {', '.join(sorted(LIVE_ENTRY_KEYS))}")
        running = running_of({k: entry[k] for k in RUNNING_KEYS})
        if running is None:
            raise ValueError(f"{LIVE}: a session can't be null")
        tree = entry["worktree"]
        if tree is not None and (not isinstance(tree, str) or not tree):
            raise ValueError(f"{LIVE}.worktree must be a non-empty path or null")
        found.append(LiveRunning(running, tree))
    if isinstance(cap, bool) or not isinstance(cap, int):
        raise ValueError(f"{MAX_SESSIONS} must be an integer")
    return LiveRecord(tuple(found), cap)


IN_FLIGHT_KEYS = {"ci", "landing", "failing", "landed", "result"}
WITH_PERSON = "with_person"  # #853: in_flight's key a tick.json written before it lacks
DRAFTS = "drafts"  # #914: another such key
DECISION_KEY, CONFLICTING_KEY, DEFAULT_BRANCH = "decision", "conflicting", "default_branch"  # #2131: three more
HANDED_KEY = "handed"  # S-138-11: one more
IN_FLIGHT_LATER = {WITH_PERSON, DRAFTS, DECISION_KEY, CONFLICTING_KEY, DEFAULT_BRANCH, HANDED_KEY}
HANDED_PULL_KEYS = {"number", "until", "why"}
HANDED_WAITS = "waits"  # #2641: a later key, which an entry written before it lacks
HAND_WHYS = ", ".join(w.value for w in HandWhy)


def number_of(value: object, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{what} must be a pull request number")
    return value


def numbers_of(value: object, what: str) -> tuple[int, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{what} must be a list of pull request numbers")
    return tuple(number_of(n, what) for n in value)


def landed_of(value: object) -> Landed | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"number", "at"}:
        raise ValueError("in_flight.landed: expected exactly number and at, or null")
    return Landed(number_of(value["number"], "in_flight.landed.number"), moment(value["at"], "in_flight.landed.at"))


LAST_RESULT_KEYS = {"session", "item", "at"}


def last_result_of(data: Mapping[str, object]) -> LastResult:
    session, item = text(data["session"], "session"), text(data["item"], "item")
    if not session or not item:
        raise ValueError("session and item must be non-empty")
    return LastResult(GateSession(session), ItemLine(item), moment(data["at"], "at"))


def in_flight_of(value: object) -> InFlight | None:
    """tick.json's in_flight: --json's own (S-048-25), or null"""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - IN_FLIGHT_LATER != IN_FLIGHT_KEYS:
        raise ValueError(f"in_flight: expected exactly {', '.join(sorted(IN_FLIGHT_KEYS))}, or null")
    result = value["result"]
    if result is not None and (not isinstance(result, dict) or set(result) != LAST_RESULT_KEYS):
        raise ValueError("in_flight.result: expected exactly session, item, and at, or null")
    base = value.get(DEFAULT_BRANCH)
    return InFlight(
        numbers_of(value["ci"], "in_flight.ci"),
        numbers_of(value["landing"], "in_flight.landing"),
        numbers_of(value["failing"], "in_flight.failing"),
        landed_of(value["landed"]),
        result=None if result is None else last_result_of(result),
        with_person=with_person_of(value.get(WITH_PERSON, [])),
        drafts=numbers_of(value.get(DRAFTS, []), "in_flight.drafts"),
        decision=numbers_of(value.get(DECISION_KEY, []), "in_flight.decision"),
        conflicting=numbers_of(value.get(CONFLICTING_KEY, []), "in_flight.conflicting"),
        default_branch=None if base is None else text(base, "in_flight.default_branch"),
        handed=handed_pulls_of(value.get(HANDED_KEY, [])),
    )


def handed_pulls_of(value: object) -> tuple[HandedPull, ...]:
    """in_flight.handed (S-138-11): each pull request's number, until (an ISO time or null), why, and
    waits (`<owner/repo>#<N>` or null), null in an entry without it"""
    what = "in_flight.handed"
    if not isinstance(value, list):
        raise ValueError(f"{what} must be a list of handed pull requests")
    found = []
    for entry in value:
        if not isinstance(entry, dict) or set(entry) - {HANDED_WAITS} != HANDED_PULL_KEYS:
            raise ValueError(f"{what}: expected exactly number, until, why, and waits or not")
        why = entry["why"]
        if not isinstance(why, str) or why not in HandWhy:
            raise ValueError(f"{what}.why must be one of {HAND_WHYS}, got {why!r}")
        until = None if entry["until"] is None else moment(entry["until"], f"{what}.until")
        waits = waited_of(entry.get(HANDED_WAITS), f"{what}.waits")
        found.append(HandedPull(number_of(entry["number"], f"{what}.number"), until, HandWhy(why), waits))
    return tuple(found)


def waited_of(value: object, what: str) -> ItemRef | None:
    """The item an idle hand waits on, or null"""
    if value is None:
        return None
    found = WAITED.fullmatch(value) if isinstance(value, str) else None
    if found is None:
        raise ValueError(f"{what} must be <owner/repo>#<N> or null, got {value!r}")
    return ItemRef(found[1], int(found[2]))


def with_person_of(value: object) -> tuple[tuple[int, tuple[str, ...]], ...]:
    """in_flight.with_person (#853): each pull request's number and assignees' logins"""
    what = "in_flight.with_person"
    if not isinstance(value, list):
        raise ValueError(f"{what} must be a list of pull requests with their assignees")
    found = []
    for entry in value:
        if not isinstance(entry, dict) or set(entry) != {"number", "assignees"}:
            raise ValueError(f"{what}: expected exactly number and assignees")
        logins = entry["assignees"]
        if (
            not isinstance(logins, list)
            or not logins
            or not all(isinstance(x, str) and LOGIN.fullmatch(x) for x in logins)
        ):
            raise ValueError(f"{what}.assignees must be a list of logins")
        found.append((number_of(entry["number"], f"{what}.number"), tuple(logins)))
    return tuple(found)


SANDBOX_REFUSED_KEYS = {"session", "count", "command", "target", "fix"}


def sandbox_refused_of(value: object) -> SandboxRefused:
    """tick.json's sandbox_refused, as SandboxRefused.record writes it (S-087-14)"""
    if not isinstance(value, dict) or set(value) != SANDBOX_REFUSED_KEYS:
        raise ValueError(f"{SANDBOX_REFUSALS}: expected exactly {', '.join(sorted(SANDBOX_REFUSED_KEYS))}")
    session, command, target, fix = (
        text(value[k], f"{SANDBOX_REFUSALS}.{k}") for k in ("session", "command", "target", "fix")
    )
    return SandboxRefused(session, value["count"], command, target, fix)


def sandbox_grant_of(value: object) -> tuple[str, ...]:
    """tick.json's sandbox_grant: a non-empty list of the tick's grant line parts (S-087-22)"""
    if not isinstance(value, list) or not value or not all(isinstance(x, str) and x for x in value):
        raise ValueError(f"{SANDBOX_GRANT} must be a non-empty list of non-empty strings")
    return tuple(value)


READS_AS_KEYS = {"identity", "why"}


def reads_as_of(value: object) -> ReadsAs | None:
    """tick.json's reads_as, as record writes it, or null; a malformed one raises ValueError"""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != READS_AS_KEYS:
        raise ValueError("reads_as: expected exactly identity and why, or null")
    identity, why = value["identity"], value["why"]
    if not isinstance(identity, str) or (why is not None and not isinstance(why, str)):
        raise ValueError("reads_as: identity must be a string, why a string or null")
    return ReadsAs(Reader(identity), why)  # Reader refuses anything but app or host


SWITCH_KEYS = {"from", "to", "error"}  # tick.json's switched, as Switch.record writes it


def switch_of(value: object) -> Switch:
    """tick.json's switched, as record writes it; ValueError otherwise"""
    if not isinstance(value, dict) or set(value) != SWITCH_KEYS:
        raise ValueError(f"switched: expected exactly {', '.join(sorted(SWITCH_KEYS))}")
    source, target, error = value["from"], value["to"], value["error"]
    if not isinstance(source, str) or not isinstance(target, str):
        raise ValueError("switched.from and switched.to must be versions")
    if error is not None and (not isinstance(error, str) or not error):
        raise ValueError("switched.error must be a non-empty string or null")
    try:
        return Switch(Version.parse(source), Version.parse(target), error)
    except ShipmillError as exc:
        raise ValueError(f"switched: {exc}") from None


NOT_TAKEN_ISSUE = frozenset({"number", "state", "holder", "step"})
NOT_TAKEN_KEYS = frozenset({"at", "count", "issues"})


def waiting_state(state: str) -> bool:
    """A state of the table that places it in no tier: no tier's read prints a row of it"""
    # read here alone: the table loads the triage read, which no other read of a record needs
    from shipmill.domain.items import triage_states

    found = triage_states.states().get(state)
    return found is not None and found.tier is None


def waits_of(data: object) -> Waits | None:
    """One issue as record writes it; ValueError on any other shape. None for one whose
    state, holder, or step this shipmill no longer reads as a not-taken issue's (a state
    renamed or given a tier since, a holder or step value changed): the list is a report no
    walk reads back, so a tick.json written before an upgrade never fails every later tick"""
    if not isinstance(data, dict) or set(data) != NOT_TAKEN_ISSUE:
        raise ValueError(f"each issue holds exactly {', '.join(sorted(NOT_TAKEN_ISSUE))}")
    number, state, holder, step = data["number"], data["state"], data["holder"], data["step"]
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ValueError("an issue's number must be a positive whole number")
    if not all(isinstance(v, str) for v in (state, holder)) or (step is not None and not isinstance(step, str)):
        raise ValueError(f"#{number}'s state and holder must be strings and its step a string or null")
    holders = {h.value: h for h in Holder}
    steps = {s.value: s for s in Step}
    if not waiting_state(state) or holder not in holders or (step is not None and step not in steps):
        return None
    return Waits(number, StateName(state), holders[holder], None if step is None else steps[step])


def not_taken_of(data: object) -> NotTaken:
    """tick.json's not_taken, as record writes it with every issue, less those waits_of no
    longer reads; ValueError on any other shape"""
    if not isinstance(data, dict) or set(data) != NOT_TAKEN_KEYS:
        raise ValueError(f"{NOT_TAKEN}: expected exactly {', '.join(sorted(NOT_TAKEN_KEYS))}")
    issues = data["issues"]
    if not isinstance(issues, list) or data["count"] != len(issues):
        raise ValueError(f"{NOT_TAKEN}: issues must be a list of count issues")
    try:
        read = [waits_of(w) for w in issues]
        return NotTaken(moment(data["at"], f"{NOT_TAKEN}.at"), tuple(w for w in read if w is not None))
    except ValueError as exc:
        raise ValueError(f"{NOT_TAKEN}: {exc}") from None


PRECHECK_RUN_KEYS = {"moved", "requests", "not_modified"}
PRECHECK_RUN_GONE = "due"  # S-138-14: a tick.json or journal line written before spec 138 may hold it, ignored


def precheck_run_of(value: object) -> PrecheckRun | None:
    """tick.json's precheck, as record writes it, or null; why only when the check ran. A
    line written before spec 138 may hold due, read as before and dropped (S-138-14)"""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {PRECHECK_WHY, PRECHECK_RUN_GONE} != PRECHECK_RUN_KEYS:
        raise ValueError(
            f"precheck: expected exactly {', '.join(sorted(PRECHECK_RUN_KEYS))}, and {PRECHECK_WHY}"
            " when the change check ran, or null"
        )
    if value.get(PRECHECK_RUN_GONE) is not None:
        moment(value[PRECHECK_RUN_GONE], f"precheck.{PRECHECK_RUN_GONE}")  # read as before, then dropped
    moved, requests, not_modified = value["moved"], value["requests"], value["not_modified"]
    if not isinstance(moved, list):
        raise ValueError("precheck.moved must be a list of reads")
    counts = (requests, not_modified)
    if any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in counts):
        raise ValueError("precheck.requests and precheck.not_modified must be counts")
    why = value.get(PRECHECK_WHY, [])
    if not isinstance(why, list) or (PRECHECK_WHY in value and not why):
        raise ValueError(f"precheck.{PRECHECK_WHY} must be a list of reasons, written only with one")
    reasons = tuple(text(w, f"precheck.{PRECHECK_WHY}") for w in why)
    return PrecheckRun(tuple(text(m, "precheck.moved") for m in moved), requests, not_modified, reasons)


def phases_of(value: object) -> Phases:
    """tick.json's phases, as record writes it"""
    if not isinstance(value, dict):
        raise ValueError("phases must be an object of seconds by phase")
    return Phases(tuple((str(name), seconds) for name, seconds in value.items()))


def load_tick(path: Path) -> TickRecord | None:
    """tick.json; None before a real tick wrote one. A malformed file fails, as the gate's other
    state files do, and stays for a person to read. A key it doesn't know is ignored: the gate
    may run on an older release than the one that wrote the file (D-164), while a known key's
    malformed value or a missing required key still fails"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        # D-164: a key this release doesn't know, from a newer one, is ignored
        if not isinstance(data, dict) or not set(data) >= TICK_KEYS:
            raise ValueError(
                f"expected an object with {', '.join(sorted(TICK_KEYS))}, and {READS_AS}, {REFUSED} with a"
                f" refusal, {PRECHECKED} after a pre-check, {SANDBOX_REFUSALS} with a sandbox refusal,"
                f" {SANDBOX_GRANT} with a sandbox grant, {PATCH_DRIFTED} after a patch drift,"
                f" {SWITCHED_KEY} after a re-exec on the plugin's version,"
                f" {LIVE} with {MAX_SESSIONS} above max_sessions 1, {SWEPT_KEY} and {PHASES_KEY},"
                f" {PRUNE_KEY} with {CATCH_UP_KEY} once they ran, and {NOT_TAKEN} with tier 6's readings"
            )
        if len(LIVE_KEYS & set(data)) == 1:
            raise ValueError(f"{LIVE} and {MAX_SESSIONS} go together")
        if len(AFTER_KEYS & set(data)) == 1:
            raise ValueError(f"{PRUNE_KEY} and {CATCH_UP_KEY} go together")
        after = After(prune_run_of(data[PRUNE_KEY]), catch_up_of(data[CATCH_UP_KEY])) if PRUNE_KEY in data else None
        drift = data.get(PATCH_DRIFTED, [])
        if not isinstance(drift, list) or (not drift and PATCH_DRIFTED in data):
            raise ValueError(f"{PATCH_DRIFTED} must be a list of issue numbers, written only with one")
        if not all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in drift):
            raise ValueError(f"{PATCH_DRIFTED} must be a list of issue numbers")
        run = data["failing"]
        if run is not None and (not isinstance(run, dict) or set(run) != {"since", "count"}):
            raise ValueError("failing: expected exactly since and count, or null")
        found = None if run is None else Failing(moment(run["since"], "failing.since"), run["count"])
        fix = data["fix"]
        return TickRecord(
            moment(data["at"], "at"),
            text(data["action"], "action"),
            text(data["reason"], "reason"),
            None if fix is None else text(fix, "fix"),
            found,
            running_of(data["running"]),
            in_flight_of(data["in_flight"]),
            refused_of(data.get(REFUSED, [])),
            reads_as_of(data.get(READS_AS)),  # S-093-12: absent in one written before spec 093
            precheck_run_of(data.get(PRECHECKED)),  # spec 103: absent unless the tick ran the pre-check
            sandbox_refused_of(data[SANDBOX_REFUSALS]) if SANDBOX_REFUSALS in data else None,
            sandbox_grant_of(data[SANDBOX_GRANT]) if SANDBOX_GRANT in data else (),
            tuple(drift),  # spec 103: absent unless the tick's tier 6 read found a patch drift
            live_of(data[LIVE], data[MAX_SESSIONS]) if LIVE in data else None,  # S-116-16: absent at max_sessions 1
            sweep_mark_of(data[SWEPT_KEY]) if SWEPT_KEY in data else None,
            phases_of(data[PHASES_KEY]) if PHASES_KEY in data else None,
            after,
            switch_of(data[SWITCHED_KEY]) if SWITCHED_KEY in data else None,  # D-164: absent with no re-exec
            not_taken=not_taken_of(data[NOT_TAKEN]) if NOT_TAKEN in data else None,  # #2486: absent without them
            items=items_of(data),  # S-149-10: absent without them
        )
    except ValueError as exc:  # json.JSONDecodeError is one
        raise malformed(path, exc) from None


def save_tick(path: Path, record: TickRecord) -> None:
    """Written to a temporary file and moved into place, so a reader never sees half of one. A
    switch refused for the floor stays out of it (D-164): the older plugin's strict load_tick, in
    its status or a later tick on it, would refuse the key; the journal line and --json keep it.
    S-149-10's items and next stay out too, keys that load_tick refuses as well"""
    found = record.record()
    if record.switched is not None and record.switched.below_floor:
        for key in (SWITCHED_KEY, ITEMS, NEXT):
            found.pop(key, None)
    write(path, found, ordered=False)


# -- ticks.jsonl and sessions.jsonl: the journals ---------------------------------------------------


TICKS = "ticks.jsonl"  # one line per real tick (S-113-1)
SESSIONS_JOURNAL = "sessions.jsonl"  # one line per ended session (S-113-3)


def append(path: Path, record: Mapping[str, object]) -> None:
    """One JSON object on its own line, appended: a reader never sees a rewritten file"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, separators=(",", ":")) + "\n")


def journal_moment(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be an ISO time")
    found = dt.datetime.fromisoformat(value)
    if found.tzinfo is None:
        raise ValueError(f"{what} must carry its offset")
    return found


def lines_of(path: Path, complete: bool = False) -> Iterator[tuple[int, dict[str, object]]]:
    """Each line's object, numbered from 1; a line that isn't a JSON object fails, naming it. With
    complete, as --follow reads a journal a tick may be appending to, a last line with no newline
    yet is left for the next read (S-138-7)"""
    if not path.is_file():
        return
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if complete and not line.endswith("\n"):
                return
            if not line.strip():
                continue
            try:
                found = json.loads(line)
            except json.JSONDecodeError as exc:
                raise malformed_line(path, number, str(exc)) from None
            if not isinstance(found, dict):
                raise malformed_line(path, number, "not a JSON object")
            yield number, found


def malformed_line(path: Path, number: int, why: str) -> ShipmillError:
    return ShipmillError(f"{path} line {number} is malformed ({why}); delete it to start over", f"rm {path}")


TICK_REQUIRED = ("at", "ended", "action", "reason")
STARTS = "starts"  # #2484: a LAUNCH tick's line, when each session it started began
WAITS = "waits"  # spec 136: a LAUNCH tick's line, when each subject it handed became ready
WAIT_KEYS = frozenset({"session", "subject", "ready", "from", "seconds"})
STATES = "states"  # S-129-1: a tier 6 walk's line, the open issues each triage state held
LAUNCHES = "launches"  # a LAUNCH tick's line above max_sessions 1 (S-116-18)
LAUNCH_KEYS = frozenset({"session", "item"})


def prune_journal(path: Path, key: str, now: dt.datetime, keep: dt.timedelta = RETENTION) -> int:
    """Drop the lines whose key is older than keep, rewriting the file through a temporary one
    only when its first line is; returns how many it dropped"""
    lines = list(lines_of(path))
    if not lines:
        return 0
    cutoff = now - keep

    def old(data: Mapping[str, object], number: int) -> bool:
        try:
            return journal_moment(data.get(key), key) < cutoff
        except ValueError as exc:
            raise malformed_line(path, number, str(exc)) from None

    if not old(lines[0][1], lines[0][0]):
        return 0
    kept = [data for number, data in lines if not old(data, number)]
    put(path, "".join(json.dumps(d, separators=(",", ":")) + "\n" for d in kept).encode("utf-8"))
    return len(lines) - len(kept)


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


def line_waits(data: Mapping[str, object], started: Iterable[str]) -> tuple[Wait, ...]:
    """S-136-7: a line's waits, strictly: a list of objects holding exactly session, subject,
    ready, from, and seconds, each of a session the line started; none without the key"""
    if WAITS not in data:
        return ()
    listed = data[WAITS]
    if not isinstance(listed, list):
        raise ValueError("waits must be a list")
    sessions = set(started)
    found = []
    for entry in listed:
        if not isinstance(entry, dict) or set(entry) != WAIT_KEYS:
            raise ValueError(f"each wait must hold exactly {', '.join(sorted(WAIT_KEYS))}")
        session, subject, source, seconds = entry["session"], entry["subject"], entry["from"], entry["seconds"]
        if not isinstance(session, str) or session not in sessions:
            raise ValueError(f"a wait names session {session!r}, which the line didn't start")
        if subject is not None and (isinstance(subject, bool) or not isinstance(subject, int)):
            raise ValueError("a wait's subject must be a number or null")
        if not isinstance(source, str) or source not in {w.value for w in WaitFrom}:
            raise ValueError(f"a wait's from must be one of {', '.join(WaitFrom)}, got {source!r}")
        found.append(
            Wait(session, subject, journal_moment(entry["ready"], "a wait's ready"), WaitFrom(source), seconds)
        )
    return tuple(found)


def line_why(data: Mapping[str, object]) -> tuple[str, ...]:
    """#2484: why a line's change check ran, its precheck's why; none on a tick that ran none,
    ran no pre-check, or was written before the key"""
    pre = data.get("precheck")
    why = pre.get("why", []) if isinstance(pre, dict) else []
    if not isinstance(why, list) or not all(isinstance(w, str) and w for w in why):
        raise ValueError("precheck.why must be a list of reasons")
    return tuple(why)


def line_launches(data: Mapping[str, object], at: dt.datetime) -> tuple[Launched, ...] | None:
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


def line_starts(data: Mapping[str, object]) -> dict[str, dt.datetime] | None:
    """A line's starts key, strictly: an object of ISO times by session; None without the key"""
    if STARTS not in data:
        return None
    found = data[STARTS]
    if not isinstance(found, dict) or not all(isinstance(k, str) and k for k in found):
        raise ValueError("starts must be an object of times by session")
    return {k: journal_moment(v, f"starts.{k}") for k, v in found.items()}


def line_states(data: Mapping[str, object]) -> dict[str, int] | None:
    """S-129-1: a line's states key, strictly: an object of positive whole counts by state
    name; None without the key, on a line whose walk read no tier 6 or written before it"""
    if STATES not in data:
        return None
    found = data[STATES]
    if not isinstance(found, dict) or not all(isinstance(k, str) and k for k in found):
        raise ValueError("states must be an object of counts by triage state")
    if not all(type(v) is int and v > 0 for v in found.values()):
        raise ValueError("each state's count must be a positive whole number")
    return dict(found)


def load_ticks(path: Path, complete: bool = False) -> list[TickLine]:
    """ticks.jsonl, in the order the ticks wrote it; with complete, its whole lines alone (lines_of)"""
    found = []
    for number, data in lines_of(path, complete):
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
            at = journal_moment(data["at"], "at")
            line = TickLine(
                at,
                journal_moment(data["ended"], "ended"),
                action,
                reason,
                session,
                item,
                data,
                tuple(launched_numbers(data)),
                line_launches(data, at),
                line_starts(data),
                line_why(data),
            )
            line = replace(line, waits=line_waits(data, (o.session for o in line.started())), states=line_states(data))
        except ValueError as exc:
            raise malformed_line(path, number, str(exc)) from None
        found.append(line)
    return found


UNPUSHED_KEYS = ("path", "branch", "head", "ahead")


def unpushed_of(data: object) -> Unpushed:
    if not isinstance(data, dict) or set(data) != set(UNPUSHED_KEYS):
        raise ValueError(f"an unpushed worktree has exactly {', '.join(UNPUSHED_KEYS)}")
    return Unpushed(data["path"], data["branch"], data["head"], data["ahead"])


SESSION_KEYS = ("session", "item", "launched", "ended", "seconds", "subtype", "cost_usd")
SESSION_LATER = ("end", "is_error")  # #2484: both on a line written since, neither on one before
SESSION_DID = ("summary", "touched")  # spec 138: both on a line written since, neither on one before


def load_sessions(path: Path, complete: bool = False) -> dict[str, SessionEnd]:
    """sessions.jsonl by session; a session recorded twice keeps its first line. Each pair of
    later keys, SESSION_LATER and SESSION_DID, is on a line whole or not at all, and unpushed on
    a limit end's line alone (S-157-4). With complete, its whole lines alone (lines_of)"""
    found: dict[str, SessionEnd] = {}
    pairs = (set(SESSION_LATER), set(SESSION_DID))
    later = set().union(*pairs, {UNPUSHED})
    for number, data in lines_of(path, complete):
        try:
            keys = set(data)
            if keys - later != set(SESSION_KEYS) or any(len(pair & keys) == 1 for pair in pairs):
                raise ValueError(
                    f"expected exactly {', '.join(SESSION_KEYS)}, and {' and '.join(SESSION_LATER)},"
                    f" and {' and '.join(SESSION_DID)}"
                )
            end = session_of(data)
        except ValueError as exc:
            raise malformed_line(path, number, str(exc)) from None
        found.setdefault(end.session, end)
    return found


def session_of(data: Mapping[str, object]) -> SessionEnd:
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
    if cost is not None and (
        isinstance(cost, bool) or not isinstance(cost, int | float) or not math.isfinite(cost) or cost < 0
    ):
        raise ValueError("cost_usd must be a number or null")
    how, is_error = data.get("end"), data.get("is_error")
    if how is not None and not isinstance(how, str):
        raise ValueError("end must be a string or null")
    if is_error is not None and not isinstance(is_error, bool):
        raise ValueError("is_error must be true, false, or null")
    summary, touched = data.get("summary"), data.get("touched")
    if summary is not None and not isinstance(summary, str):
        raise ValueError("summary must be a string or null")
    if touched is not None and not isinstance(touched, list):
        raise ValueError("touched must be a list of numbers or null")
    left = data.get(UNPUSHED)
    if UNPUSHED in data and (how != End.LIMIT.value or not isinstance(left, list)):
        raise ValueError("unpushed must be a list, on a limit end's line alone")
    unpushed = None if not isinstance(left, list) else tuple(unpushed_of(u) for u in left)
    ended = data["ended"]
    return SessionEnd(
        session,
        item,
        journal_moment(data["launched"], "launched"),
        None if ended is None else journal_moment(ended, "ended"),
        seconds,
        subtype,
        None if cost is None else float(cost),
        how,
        is_error,
        summary,
        None if touched is None else tuple(touched),
        unpushed,
    )


# -- the gate's own state of a repo, as `items show` combines it with the facts ----------------------


def walk_reading(record: Mapping[str, object]) -> WalkReading | None:
    """A tick record's walk reading of one item (spec 149's `items`), None for one that tick didn't
    walk; a record this release can't read is refused"""
    walk = record.get("walk")
    if walk is None:
        return None
    if not isinstance(walk, str) or walk not in set(Walk):
        raise ShipmillError(f"tick.json: an item's walk is one of the walk's statuses, got {walk!r}")
    own, reason, until, session = (record.get(k) for k in ("own", "reason", "until", "session"))
    if not isinstance(own, str) or own not in set(Holder):
        raise ShipmillError(f"tick.json: an item's own holder is a holder, got {own!r}")
    for name, value in (("reason", reason), ("until", until), ("session", session)):
        if value is not None and not isinstance(value, str):
            raise ShipmillError(f"tick.json: an item's {name} is text or null, got {value!r}")
    clause = None
    if Walk(walk) is Walk.HELD:
        said = record.get("clause")
        if not isinstance(said, str) or said not in set(Clause):
            raise ShipmillError(f"tick.json: a held item names its clause, got {said!r}")
        clause = ClauseHold(Clause(said))
    try:
        at = None if until is None else dt.datetime.fromisoformat(str(until))
    except ValueError:
        raise ShipmillError(f"tick.json: an item's until is an ISO time, got {until!r}") from None
    if at is not None and at.tzinfo is None:
        raise ShipmillError(f"tick.json: an item's until carries its offset, got {until!r}")
    at = None if at is None else at.astimezone(dt.UTC)
    return WalkReading(
        Walk(walk),
        reason if isinstance(reason, str) else None,
        Holder(own),
        at,
        session if isinstance(session, str) else None,
        clause,
    )


def gate_record(state: Path, repo: str, own_repo: bool) -> GateRecord:
    """S-158-8: the gate's own state of repo from its state folder: the last tick's time and walk
    readings (tick.json's `items`) and its hands (handed.json's subjects); empty for a repo the
    folder's gate doesn't tick (own_repo false) and before any tick"""
    if not own_repo:
        return GateRecord()

    tick = load_tick_seen(state / TICK)
    walked: dict[ItemRef, WalkReading] = {}
    if tick is not None and tick.items is not None:
        records = tick.items.get(ITEMS)
        if not isinstance(records, list):
            raise ShipmillError(f"{state / TICK}: items is a list of records")
        for record in records:
            number = record.get("number") if isinstance(record, dict) else None
            if isinstance(number, bool) or not isinstance(number, int) or number < 1:
                raise ShipmillError(f"{state / TICK}: an item record names its number, got {record!r}")
            found = walk_reading(record)
            if found is not None:
                walked[ItemRef(repo, number)] = found
    handed: dict[ItemRef, dt.datetime] = {}
    for key, hand in load_handed(state / HANDED).hands.items():
        if SUBJECT_KEY.fullmatch(key) is not None:
            number = ItemRef(repo, int(key.rsplit("#", 1)[1]))
            handed[number] = max(handed.get(number, hand.at), hand.at).astimezone(dt.UTC)
    return GateRecord(None if tick is None else tick.at.astimezone(dt.UTC), walked, handed)
