"""Spec 169 slice 19 (S-169-30): the watch's rows of what the gate waits for on this host: a hand
marked idle or unchanged since (specs 061 and 092), a credential's or the host's pause (specs 089, 095 and
100), a hand in backoff, and a session that never reached GitHub. Lifted from `state/watch.py`.
`store.watch_host` reads the gate's files and `forge.watch_reads` the subjects.
"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.gate_records import End, Hand, age
from shipmill.domain.gate.taken_again import AgainOn, Seen, taken_again
from shipmill.domain.gate.walk_records import CURSOR_OVERLAP
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_host import NO_GITHUB_WORDS
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.grammar import SUBJECT_KEY


def moment_of(value: object) -> dt.datetime | None:
    """An ISO 8601 time with its offset, None for anything else"""
    try:
        when = dt.datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return when if when is not None and when.tzinfo is not None else None


def idle_ending(hand: Hand, now: dt.datetime, idle_days: int, retry: dt.timedelta) -> str:
    """Spec 092 (S-092-14): what a GATE_IDLE row says after its `<age> ago): `. A hand with waits
    waits on that item; one with wake was handed after idle_days and wrote nothing; one that will
    be due is handed again when `taken_again` says (#4032), its subject unchanged, or on the next
    walk once that time passed. With idle_days 0 and no waits, spec 061's words (S-061-20)"""
    waits = "waits for a change" if hand.waits is None else f"waits on {hand.waits}"
    if idle_days and hand.wake:
        return f"session {hand.session}, handed it after {idle_days} d idle, wrote nothing on it; {waits}"
    again = taken_again(hand, now, retry, idle_days, Seen(unchanged=True, waits=hand.waits))
    if again.at is not None:  # S-092-14's words, a row's time in UTC as its `idle since` has it
        waits += f", or is handed again {again.at.astimezone(dt.UTC):%Y-%m-%d %H:%M} UTC to name what it waits on"
    elif again.on is AgainOn.NOW:
        waits += f", or is handed again {again.said} to name what it waits on"
    return f"session {hand.session} wrote nothing on it; {waits}"


@dataclass(frozen=True)
class Subject:
    """A handed subject as GitHub has it now (#2085): when it was last updated, and a pull
    request's head SHA and its check rollup state (None with no checks); head None for an issue"""

    updated: dt.datetime
    head: str | None = None
    rollup: str | None = None


def ended_hand(key: str, hand: Hand) -> bool:
    """#2085: a subject's hand, `<kind> #<N>`, not marked idle, whose session ended ok (#2093
    records it on the tick that finds the session gone): it may be idle before a walk past
    retry_hours marks it so; one still running, or ended any other way, is not"""
    return SUBJECT_KEY.fullmatch(key) is not None and hand.ended is End.OK and not hand.idle


def ended_subjects(hands: Mapping[str, Hand]) -> list[int]:
    """#2085: the numbers of handed.json's ended hands (ended_hand), each once, ascending: the
    subjects whose updatedAt idle_rows reads"""
    return sorted({int(key.rsplit("#", 1)[1]) for key, hand in hands.items() if ended_hand(key, hand)})


def unchanged(hand: Hand, subject: Subject | None) -> bool:
    """#2085: nothing changed on a hand's subject since the hand, as `hands.idle` reads
    it (D-87): its updatedAt earlier than the hand's at less CURSOR_OVERLAP, and a pull
    request's head and check rollup the hand's. One GitHub didn't answer for reads changed"""
    if subject is None or subject.updated >= hand.at - CURSOR_OVERLAP:
        return False
    if hand.head is None:
        return subject.head is None
    return subject.head == hand.head.sha and subject.rollup == hand.head.rollup


def idle_rows(
    hands: Mapping[str, Hand],
    now: dt.datetime,
    idle_days: int,
    reads: Mapping[int, Subject],
    retry: dt.timedelta = dt.timedelta(0),
) -> list[WatchRow]:
    """Spec 061: one GATE_IDLE row per hand in the gate's handed.json marked idle, oldest
    first. #2085: with reads, the subjects of its ended hands (ended_subjects,
    read by subject_reads), also one per ended hand whose subject is unchanged since the hand,
    before a walk past retry_hours marks it idle: its session ended ok and wrote nothing on it.
    Reported, never an action: the subject waits on someone or something outside the gate. Its
    end is spec 092's for the config's [agents] idle_days (idle_ending). retry: [agents]
    retry_hours, which holds an ended hand not yet marked idle; 0 reads every hand past it, as a
    hand marked idle is"""
    idle = [
        (hand.at.astimezone(dt.UTC), key, hand)
        for key, hand in hands.items()
        if hand.idle or (ended_hand(key, hand) and unchanged(hand, reads.get(int(key.rsplit("#", 1)[1]))))
    ]
    return [
        made(
            "GATE_IDLE",
            key,
            f"idle since {at:%Y-%m-%d %H:%M} UTC ({age(now - at)} ago): {idle_ending(hand, now, idle_days, retry)}",
        )
        for at, key, hand in sorted(idle, key=lambda found: (found[0], found[1]))
    ]


# -- the pauses -------------------------------------------------------------------------------


LOGIN_CREDENTIAL = "login"  # a gate with no token file: the host's Claude Code login
PAUSE_KEYS = frozenset({"cause", "session", "at", "resets_at", "notified", "lifted"})
HOST_KEYS = frozenset({"cause", "session", "at", "resets_at", "lifted", "bucket", "gate"})  # store.host_pause.KEYS
GITHUB_WINDOW_HOURS = 1  # domain.gate.host_pause.GITHUB_WINDOW
DISK_FLOOR_GIB = 2  # domain.gate.host_pause.DISK_FLOOR, in GiB


@dataclass(frozen=True)
class Pause:
    """A pause as the gate wrote it: a credential's (spec 089) or the host's (spec 095), whose bucket a
    github_limit one names (spec 114). gate: the repo whose tick GitHub's limit refused, in place of a session
    (S-155-12)"""

    cause: str
    session: str | None
    at: dt.datetime
    resets_at: dt.datetime | None = None
    lifted: dt.datetime | None = None
    bucket: str | None = None
    gate: str | None = None


def pause_times(path: Path, data: Mapping[str, object], keys: tuple[str, ...]) -> dict[str, dt.datetime]:
    """The times a pause's file holds under keys, in UTC; one that is no time is refused"""
    found = {}
    for key in keys:
        if key in data:
            when = moment_of(data[key])
            if when is None:
                raise WatchRefused(f"{path}: {key} must be an ISO 8601 time with its offset")
            found[key] = when.astimezone(dt.UTC)
    return found


def credential_pause(path: Path, data: object) -> Pause:
    """A credential's pause as store.credential_pauses.load_pause reads it, from its file's JSON;
    anything else the gate never writes is refused"""
    if not isinstance(data, dict) or not {"cause", "session", "at"} <= set(data) <= PAUSE_KEYS:
        raise WatchRefused(f"{path}: expected cause, session, at, and resets_at, notified, and lifted or not")
    if data["cause"] not in ("limit", "auth") or not isinstance(data["session"], str):
        raise WatchRefused(f"{path}: cause must be limit or auth, and session a string")
    times = pause_times(path, data, ("at", "resets_at", "notified", "lifted"))
    return Pause(data["cause"], data["session"], times["at"], times.get("resets_at"), times.get("lifted"))


def host_pause(path: Path, data: object, cause: str) -> Pause:
    """A host pause as store.host_pause.load_host_pause reads it, from its file's JSON; anything
    else the gate never writes is refused"""
    if not isinstance(data, dict) or not {"cause", "at"} <= set(data) <= HOST_KEYS:
        raise WatchRefused(f"{path}: expected cause, session or gate, at, and resets_at and lifted or not")
    session, gate = data.get("session"), data.get("gate")
    if data["cause"] != cause or not isinstance(gate if session is None else session, str):
        raise WatchRefused(f"{path}: cause must be {cause}, and session a string")
    if gate is not None and (session is not None or "resets_at" not in data):
        raise WatchRefused(f"{path}: a pause that names a gate has resets_at and names no session")
    bucket = path.stem if cause == "github_limit" else None  # spec 114: a github_limit pause is its bucket's
    if data.get("bucket") != bucket:
        wanted = f"bucket must be {bucket}" if bucket else f"a {cause} pause has no bucket"
        raise WatchRefused(f"{path}: {wanted}")
    times = pause_times(path, data, ("at", "resets_at", "lifted"))
    return Pause(cause, session, times["at"], times.get("resets_at"), times.get("lifted"), bucket, gate)


def paused_rows(
    credential: str, found: Pause | None, token: Path, retry: int, now: dt.datetime, *, key: bool
) -> list[WatchRow]:
    """Spec 089 (S-089-13): GATE_PAUSED while a pause holds for the credential the gate's
    sessions use, its subject the cause and its detail `until <when>`: a limit's resetsAt, or
    retry_hours after it began without one, or sooner once /usage shows room; an auth pause
    until the token changes, or for the login until claude auth status reports one. A limit
    whose time has passed lifts on the gate's next tick: no row. The fix is the token's for
    auth, none for a limit. Spec 100: with key, token is the gate's API key file, whose limit
    lifts by the clock alone (no /usage probe runs for a key) and whose auth pause holds until
    the key changes, its fix the key's (S-100-12, S-100-14). Reported, never an agent's.
    credential is the pause's name, found the pause, None without one"""
    if found is None or found.lifted is not None:
        return []
    session = found.session
    if found.cause == "limit":
        lifts = found.at + dt.timedelta(hours=retry) if found.resets_at is None else found.resets_at
        if lifts <= now:
            return []
        if key:
            detail = f"until {lifts:%Y-%m-%d %H:%M} UTC: a usage limit or the API credit stopped session {session}"
            return [made("GATE_PAUSED", "limit", detail)]
        detail = f"until {lifts:%Y-%m-%d %H:%M} UTC, or once /usage shows room: a usage limit stopped session {session}"
        return [made("GATE_PAUSED", "limit", detail)]
    if key:
        fix = f"the key in {token} was not accepted; create a Console API key and save it to {token}"
        return [made("GATE_PAUSED", "auth", f"until the key changes: its key was refused for session {session}", fix)]
    if credential == LOGIN_CREDENTIAL:
        detail = f"until claude auth status reports a login: Claude Code refused session {session}'s login"
        return [made("GATE_PAUSED", "auth", detail, "claude auth login")]
    fix = f"the token in {token} was not accepted; run claude setup-token and save it to {token}"
    return [made("GATE_PAUSED", "auth", f"until the token changes: its token was refused for session {session}", fix)]


def host_paused_rows(pauses: Sequence[Pause]) -> list[WatchRow]:
    """Spec 095 (S-095-8): GATE_PAUSED while the host's pause holds, its subject the cause:
    github_limit until gh api rate_limit shows room, or by the clock at its reset or GitHub's
    hour after it began, one row per bucket whose pause holds, naming it (spec 114, S-114-10);
    disk until the gate's checkout has the floor free, its fix freeing space. A lifted pause, no
    row. Reported, never an agent's"""
    rows = []
    for found in pauses:
        if found.lifted is not None:
            continue
        cause, session = found.cause, found.session
        if found.gate is not None and found.resets_at is not None:
            until = f"until {found.resets_at:%Y-%m-%d %H:%M} UTC"
            why = f"GitHub's rate limit refused a call of {found.gate}'s tick on {found.bucket}"
            rows.append(made("GATE_PAUSED", cause, f"{until}: {why}"))
        elif cause == "github_limit":
            window = dt.timedelta(hours=GITHUB_WINDOW_HOURS)
            lifts = found.at + window if found.resets_at is None else found.resets_at
            detail = (
                f"until gh api rate_limit shows room, {lifts:%Y-%m-%d %H:%M} UTC by the clock: "
                f"GitHub's rate limit stopped session {session} on {found.bucket}"
            )
            rows.append(made("GATE_PAUSED", cause, detail))
        else:
            detail = f"until {DISK_FLOOR_GIB}.0 GiB free: no space left on device stopped session {session}"
            fix = f"free space on the file system holding the gate's checkout, {DISK_FLOOR_GIB} GiB or more"
            rows.append(made("GATE_PAUSED", cause, detail, fix))
    return rows


# -- the hands --------------------------------------------------------------------------------


def hand_name(key: str, last: Mapping[str, object]) -> str:
    """The subject of a hand's row: its key, an item's fingerprint named by gate.json's item when it is
    the last launch's"""
    named = last.get("item")
    return named if last.get("fingerprint") == key and isinstance(named, str) else key


def retry_rows(hands: Mapping[str, Hand], last: Mapping[str, object], now: dt.datetime) -> list[WatchRow]:
    """Spec 089 (S-089-13): one GATE_RETRY row per hand in handed.json its backoff holds, its
    until still ahead, soonest first: the subject the hand's key (an item's fingerprint named
    by gate.json's item when it is the last launch's), the detail `after <time> UTC: <n> error
    ends in a row`. Reported, never an agent's: the gate hands it again by itself.
    last is gate.json's last launch"""
    held = []
    for key, hand in hands.items():
        if hand.until is None or hand.until <= now:
            continue
        held.append((hand.until.astimezone(dt.UTC), hand_name(key, last), hand.errors))
    return [
        made("GATE_RETRY", named, f"after {until:%Y-%m-%d %H:%M} UTC: {errors} error ends in a row")
        for until, named, errors in sorted(held)
    ]


def no_github_rows(hands: Mapping[str, Hand], last: Mapping[str, object], state: Path) -> list[WatchRow]:
    """S-095-9 (D-147): one GATE_NO_GITHUB row per hand in handed.json whose session ended
    no_github, oldest first: the subject named as retry_rows names it, the detail naming the
    session, and the fix shipmill's gate.no_github_fix gives, with the session's log in the
    gate's state folder. Reported, never an agent's: the maintainer fixes the gate's grants
    or token, and the gate hands the item again after retry_hours. state is
    the gate's state folder"""
    found = []
    for key, hand in hands.items():
        if hand.ended is not End.NO_GITHUB:
            continue
        found.append((hand.at, hand_name(key, last), hand.session))
    log = state / "sessions"  # shipmill's gate.session_log
    return [
        made(
            "GATE_NO_GITHUB",
            named,
            f"session {session} never reached GitHub: each of its gh calls was refused or failed",
            f"{NO_GITHUB_WORDS}{log / f'{session}.log'}",
        )
        for _, named, session in sorted(found)
    ]
