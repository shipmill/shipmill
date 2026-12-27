"""The preflights' pauses of the host (#2492, D-167) and those a session's end writes beside them (#2493):
`hooks_failed.json`, `hooks_timeout.json`, and `claude_auth/`, `claude_refused/`, `github_auth/` and
`network/`, a file per credential or bucket, in the host's folder. What each is and when it lifts is
`domain.gate.preflight_pause`'s.
Every gate on the host shares these files, a gate of an older release too, so each write is made under one
flock, and an ask that gates share is recorded before it is made"""

import datetime as dt
import fcntl
import json
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.host_pause import HostHeld
from shipmill.domain.gate.host_pauses import PauseLine
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.preflight_pause import (
    ANSWERED,
    HOOK_CAUSES,
    PLUGIN_NAMED,
    PROBLEM_SHOWN,
    Preflight,
    PreflightPause,
    PreflightReads,
    check_key,
    kept_out,
    network_pause,
    refused_pause,
)
from shipmill.domain.grammar import zoned as moment
from shipmill.store.gate_records import malformed, write
from shipmill.store.host_pauses import journal_line
from shipmill.store.session_log import SessionLog

PREFLIGHT_LOCK = "preflight.lock"  # the flock every write of a preflight's pause takes
PREFLIGHT_KEYS = frozenset(
    {"cause", "at", "repo", "problem", "fix", "version", "checked", "lifted", "session", "probe", "timeouts"}
)


def preflight_path(folder: Path, cause: Preflight, key: str | None) -> Path:
    """`hooks_failed.json`, `claude_auth/<credential>.json`, or `github_auth/<bucket>.json`; a
    key its cause doesn't take is refused"""
    check_key(cause, key)
    return folder / f"{cause.value}.json" if key is None else folder / cause.value / f"{key}.json"


def load_preflight(folder: Path, cause: Preflight, key: str | None = None) -> PreflightPause | None:
    """The preflight's pause of cause on key, lifted or not, None without one; a file shipmill
    doesn't write fails, naming it and its fix, rather than pause or launch on a guess"""
    path = preflight_path(folder, cause, key)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not {"cause", "at", "repo", "problem", "fix"} <= set(data) <= PREFLIGHT_KEYS:
            raise ValueError("expected cause, at, repo, problem, fix, and version, checked, and lifted or not")
        if data["cause"] != cause.value:
            raise ValueError(f"cause must be {cause.value}, got {data['cause']!r}")
        repo, problem, fix, version = data["repo"], data["problem"], data["fix"], data.get("version")
        session, probe = data.get("session"), data.get("probe")
        if not all(isinstance(v, str) for v in (repo, problem, fix)) or not all(
            isinstance(v, str | None) for v in (version, session, probe)
        ):
            raise ValueError("repo, problem, fix, version, session, and probe must be strings")
        timeouts = data.get("timeouts", 0)
        if ("timeouts" in data) is not (cause is Preflight.SLOW) or type(timeouts) is not int:
            raise ValueError("a hooks_timeout pause counts its timeouts as an integer, and only it does")
        checked = moment(data["checked"], "checked") if "checked" in data else None
        lifted = moment(data["lifted"], "lifted") if "lifted" in data else None
        at = moment(data["at"], "at")
        return PreflightPause(cause, key, at, repo, problem, fix, version, checked, lifted, session, probe, timeouts)
    except ValueError as exc:  # json.JSONDecodeError is a ValueError
        raise malformed(path, exc) from None


@contextmanager
def locked(folder: Path) -> Iterator[None]:
    """The exclusive flock on `host/preflight.lock`, so two gates never write one record at once"""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / PREFLIGHT_LOCK).open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def start_preflight(folder: Path, pause: PreflightPause) -> bool:
    """The first gate a preflight refuses writes its pause and journals its start (S-115-9);
    a pause of the cause and key that already holds is kept, written by the gate that found it
    first, and a session's end writes none over one that session wrote or that lifted after
    it (kept_out). A github_auth pause counts its refusal as GitHub's last ask. A hooks_failed
    pause's fix names its record's removal too, since a fix that needs no new plugin, such as
    installing uv, lifts nothing by itself. A hooks_timeout pause counts the timeouts in a row: one more
    than the last pause on the same plugin version, else the first. True when this one was written"""
    problem = pause.problem[:PROBLEM_SHOWN]
    path = preflight_path(folder, pause.cause, pause.key)
    fix = f"{pause.fix}, then rm {path}" if pause.cause is Preflight.HOOKS else pause.fix
    pause = replace(pause, problem=problem, fix=fix, checked=pause.at if pause.cause is Preflight.GITHUB else None)
    with locked(folder):
        found = load_preflight(folder, pause.cause, pause.key)
        if kept_out(found, pause):
            return False
        if pause.cause is Preflight.SLOW:
            before = found.timeouts if found is not None and found.version == pause.version else 0
            pause = replace(pause, timeouts=before + 1)
        write(path, pause.record())
        journal_line(folder, PauseLine(pause.at, "start", pause.cause.value, pause.bucket, f"{problem} ({pause.repo})"))
    return True


def lift_preflight(folder: Path, pause: PreflightPause, now: dt.datetime, why: str) -> None:
    """The pause kept, marked lifted at now, and its lift journalled with why, unless another
    gate lifted or replaced it meanwhile"""
    with locked(folder):
        found = load_preflight(folder, pause.cause, pause.key)
        if found is None or not found.holds or found.at != pause.at:
            return
        write(preflight_path(folder, pause.cause, pause.key), replace(found, lifted=now).record())
        journal_line(folder, PauseLine(now, "lift", pause.cause.value, pause.bucket, why))


def timeouts_over(folder: Path, version: Callable[[], str | None]) -> None:
    """#3739: a gate's self-test passed, so the host's count of timeouts in a row starts again when the test was
    of the install the count is for: version, read only with a count to end, gives the user- or managed-scope
    one a session here would load, None for another scope's. A pause that holds keeps its end"""
    found = load_preflight(folder, Preflight.SLOW)
    if found is None or not found.timeouts or version() != found.version:
        return
    with locked(folder):
        now_found = load_preflight(folder, Preflight.SLOW)
        if now_found is not None and now_found.at == found.at:
            write(preflight_path(folder, Preflight.SLOW, None), replace(now_found, timeouts=0).record())


def noted_network(
    folder: Path, bucket: Bucket, session: str, ended: dt.datetime, repo: str, dry_run: bool
) -> PreflightPause | None:
    """#2493: a session that ended network pauses the host on the gate's bucket, as an outage
    found by the preflight does (github_auth), lifted once GitHub answers; written once per
    session and never over a pause lifted after its end (kept_out), a pause that holds kept. A
    dry run writes nothing and returns the pause it would write. None when nothing is written"""
    pause = network_pause(bucket, session, ended, repo)
    if dry_run:
        return None if kept_out(load_preflight(folder, Preflight.NETWORK, bucket.name), pause) else pause
    return pause if start_preflight(folder, pause) else None


def noted_refused(
    folder: Path,
    credential: str,
    session: str,
    launched: dt.datetime,
    ended: dt.datetime,
    repo: str,
    now: dt.datetime,
    dry_run: bool,
) -> PreflightPause | None:
    """#2493: a session Claude's API refused with a 403 pauses the host on its credential. A
    session launched after the refusal the pause holds for, which only a probe gate starts while
    it holds, refused again: the pause stays, now for this refusal, no gate probes, and the next
    probe starts REFUSED_EVERY after now. Else as start_preflight writes it, once per session, a
    pause that holds kept. A dry run writes nothing. The pause written, None when none is"""
    pause = refused_pause(credential, session, ended, repo)
    with locked(folder):
        found = load_preflight(folder, Preflight.REFUSED, credential)
        if found is not None and found.holds and launched >= found.at:
            again = replace(found, at=ended, session=session, checked=now, probe=None)
            if not dry_run:
                write(preflight_path(folder, Preflight.REFUSED, credential), again.record())
            return again
    if dry_run:
        return None if kept_out(found, pause) else pause
    return pause if start_preflight(folder, pause) else None


def probe_passed(
    folder: Path, credential: str, repo: str, session: str, launched: dt.datetime, now: dt.datetime, dry_run: bool
) -> bool:
    """#2493: a session of the gate of repo, launched after the refusal the credential's
    claude_refused pause holds for, ended ok: Claude's API accepted it, so the pause lifts. While
    the pause holds only a probe gate starts one, and it lifts the pause however long it ran,
    though a later ask made another gate the probe or this one again (#2668's review). A dry run
    lifts nothing. True when it lifted, or would"""
    found = load_preflight(folder, Preflight.REFUSED, credential)
    if found is None or not found.holds or launched < found.at:
        return False
    if not dry_run:
        lift_preflight(folder, found, now, f"probe session {session} of {repo} ended ok")
    return True


@dataclass(frozen=True, slots=True)
class EndSeams:
    """#2493: what a session's end needs to pause the host: the host's folder, the gate's
    bucket and repo, and the credential its sessions run with now, for a launch gate.json
    recorded none for"""

    folder: Path
    bucket: Bucket
    repo: str
    credential: str


@dataclass(frozen=True, slots=True)
class EndReads:
    """What a session's log says of its end, each read only when the end needs it: when the session died,
    and whether Claude's API refused it with a 403"""

    died: Callable[[], dt.datetime]
    refused: Callable[[], bool]


def noted_by_end(
    seams: EndSeams, launch: Launch, end: End | None, read: EndReads, now: dt.datetime, dry_run: bool
) -> PreflightPause | None:
    """#2493: a network end pauses the host on the gate's bucket (noted_network), and an auth end
    that is Claude's API 403 on the launch's credential (noted_refused); an ok end of a headless
    session launched after the refusal the credential's claude_refused pause holds for, which
    only a probe gate starts, lifts it (probe_passed). The pause written, which a dry run didn't write"""
    if end is End.OK and launch.process is not None:
        credential = launch.credential or seams.credential
        probe_passed(seams.folder, credential, seams.repo, launch.session, launch.at, now, dry_run)
        return None
    if end is End.NETWORK:
        return noted_network(seams.folder, seams.bucket, launch.session, read.died(), seams.repo, dry_run)
    if end is End.AUTH and read.refused():
        credential = launch.credential or seams.credential
        return noted_refused(seams.folder, credential, launch.session, launch.at, read.died(), seams.repo, now, dry_run)
    return None


def ended_held(
    folder: Path, credential: str | None, bucket: Bucket | None, repo: str, now: dt.datetime
) -> HostHeld | None:
    """#2493: the network pause of bucket, then the claude_refused pause of credential, that
    holds this gate, read on the tick that recorded a session's end, with no probe or ask: a
    claude_refused pause holds every gate but the one probing it. None when neither holds"""
    if bucket is not None:
        found = load_preflight(folder, Preflight.NETWORK, bucket.name)
        if found is not None and found.holds:
            return found.held()
    if credential is not None:
        found = load_preflight(folder, Preflight.REFUSED, credential)
        if found is not None and found.holds and not found.probing(repo, now):
            return found.held()
    return None


def held_by_end(seams: EndSeams, written: Sequence[PreflightPause], now: dt.datetime, dry_run: bool) -> HostHeld | None:
    """#2493: the network or claude_refused pause that holds this gate on the tick that noted its sessions'
    ends: the first one written now, which a dry run didn't write, else the one on disk (ended_held)"""
    if dry_run and written:  # the pause a real tick would write holds it
        return written[0].held()
    return ended_held(seams.folder, seams.credential, seams.bucket, seams.repo, now)


def preflight_held(
    folder: Path,
    credential: str | None,
    reads: PreflightReads,
    now: dt.datetime,
    dry_run: bool,
    headless: bool = True,
    repo: str | None = None,
) -> HostHeld | None:
    """#2492 (D-167): the host's hooks_failed pause, read by a headless gate alone, since a
    failed self-test pauses no interactive one (S-026-16), then the credential's claude_auth
    pause; both leave GitHub answering, so a tick reads them after its running session's
    decision, which renews its claims (S-102-9). hooks_timeout, a self-test that only timed out, is
    read the same way and is lifted by the first tick past its end too (#3739). hooks_failed is written for a user- or
    managed-scope install's version, so it holds a gate whose sessions load that version and
    lifts once one loads another; a gate with no such install read (a project or local install,
    none, or a failed read) is neither held by it nor lifts it. claude_auth lifts once `claude
    auth status` passes. A lifted pause is kept, marked lifted; a dry run lifts nothing. Then
    the credential's claude_refused pause (#2493, refused_held). The first that still holds;
    None when none holds"""
    for cause in HOOK_CAUSES if headless else ():
        found = load_preflight(folder, cause)
        if found is None or not found.holds:
            continue
        if not found.holds_at(now):
            if not dry_run:
                lift_preflight(folder, found, now, "its time is over: the next launch tests the hooks again")
            continue
        version = reads.version()
        if version == found.version:
            return found.held()
        if version is not None and not dry_run:
            lift_preflight(folder, found, now, f"{PLUGIN_NAMED} {version} applies, not {found.version}")
    if credential is not None:
        found = load_preflight(folder, Preflight.CLAUDE, credential)
        if found is not None and found.holds:
            if reads.auth is None or not reads.auth():
                return found.held()
            if not dry_run:
                lift_preflight(folder, found, now, "claude auth status passes")
        return refused_held(folder, credential, reads.auth, repo, now, dry_run)
    return None


def refused_held(
    folder: Path,
    credential: str,
    auth: Callable[[], bool] | None,
    repo: str | None,
    now: dt.datetime,
    dry_run: bool,
) -> HostHeld | None:
    """#2493: the credential's claude_refused pause, which an organization's refusal can keep
    while `claude auth status` passes, so it lifts only once a probe session ends with no
    refusal (probe_passed). It holds every gate but the one probing it, until that probe's
    REFUSED_EVERY runs out. The gate that finds the next probe due records the ask under the
    flock, so a gate ticking meanwhile asks nothing, then asks `claude auth status`: when it
    passes, that gate is the probe, and its next session probes. A dry run asks nothing"""
    found = load_preflight(folder, Preflight.REFUSED, credential)
    if found is None or not found.holds or found.probing(repo, now):
        return None
    if dry_run or auth is None or repo is None or now < found.asks_at():
        return found.held()
    path = preflight_path(folder, Preflight.REFUSED, credential)
    with locked(folder):
        found = load_preflight(folder, Preflight.REFUSED, credential)
        if found is None or not found.holds or found.probing(repo, now):
            return None
        if now < found.asks_at():  # another gate asked meanwhile
            return found.held()
        found = replace(found, checked=now, probe=None)
        write(path, found.record())
    if not auth():
        return found.held()
    with locked(folder):
        now_found = load_preflight(folder, Preflight.REFUSED, credential)
        if now_found != found:  # lifted, written again, or asked by another gate meanwhile
            return None if now_found is None or not now_found.holds else now_found.held()
        write(path, replace(found, probe=repo).record())
    return None


def github_held(
    folder: Path, bucket: Bucket, answers: Callable[[], bool] | None, now: dt.datetime, dry_run: bool
) -> HostHeld | None:
    """#2492 (D-167), before a tick's first GitHub read, right after the bucket's own pause: the
    bucket's github_auth pause, then its network pause (#2493), each of which lifts once GitHub
    answers, asked at most once every PROBE_EVERY across the host. The gate that finds the ask
    due records it under the flock before it asks, so a gate ticking meanwhile asks nothing,
    then lifts the pause when GitHub answered; a dry run asks GitHub nothing. The first that
    still holds"""
    for cause in ANSWERED:
        held = bucket_answered(folder, cause, bucket, answers, now, dry_run)
        if held is not None:
            return held
    return None


def bucket_answered(
    folder: Path,
    cause: Preflight,
    bucket: Bucket,
    answers: Callable[[], bool] | None,
    now: dt.datetime,
    dry_run: bool,
) -> HostHeld | None:
    """github_held for one cause"""
    found = load_preflight(folder, cause, bucket.name)
    if found is None or not found.holds:
        return None
    if dry_run or answers is None or now < found.asks_at():
        return found.held()
    with locked(folder):
        found = load_preflight(folder, cause, bucket.name)
        if found is None or not found.holds:
            return None
        if now < found.asks_at():  # another gate asked meanwhile
            return found.held()
        found = replace(found, checked=now)
        write(preflight_path(folder, cause, bucket.name), found.record())
    if not answers():
        return found.held()
    lift_preflight(folder, found, now, f"GitHub answered on {bucket}")
    return None


def preflight_pauses(
    folder: Path, credential: str | None, bucket: Bucket | None, now: dt.datetime, headless: bool = True
) -> list[PreflightPause]:
    """The preflight pauses that hold a gate on credential and bucket at now, as doctor names them,
    hooks_failed and hooks_timeout for a headless gate alone, as preflight_held reads it, and the pauses a
    session's end wrote (#2493); reads the records, never writes one"""
    found = [load_preflight(folder, cause) for cause in (HOOK_CAUSES if headless else ())]
    if credential is not None:
        found.append(load_preflight(folder, Preflight.CLAUDE, credential))
        found.append(load_preflight(folder, Preflight.REFUSED, credential))
    if bucket is not None:
        found.extend(load_preflight(folder, cause, bucket.name) for cause in ANSWERED)
    return [p for p in found if p is not None and p.holds_at(now)]


def end_reads(state: Path, launch: Launch) -> EndReads:
    """#2493: what a launch's log says of its end, for noted_by_end"""
    log = SessionLog.of(state, launch.session)
    return EndReads(lambda: log.written(launch.at), log.account_refused)
