"""Spec 095's pauses of the host: `disk.json`, and `github_limit/<bucket>.json` (spec 114), in the folder
every gate on the host shares, a gate of an older release too. What a pause is and when it lifts is
`domain.gate.host_pause`'s; each start and lift goes to the journal `store.host_pauses` keeps (S-115-9)"""

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.host_pause import (
    HOST_CAUSES,
    FreeSpace,
    HostHeld,
    HostPause,
    RateProbe,
    pauses_host,
    still_held,
)
from shipmill.domain.gate.host_pauses import PauseLine
from shipmill.domain.grammar import zoned as moment
from shipmill.store.gate_records import malformed, write
from shipmill.store.host_lock import locked
from shipmill.store.host_pauses import journal_line

KEYS = frozenset({"cause", "session", "at", "resets_at", "lifted", "bucket", "gate"})
HOST_PAUSE_LOCK = "host_pause.lock"  # the flock every write of the host's pause takes (#3871)


@dataclass(frozen=True, slots=True)
class HostSeams:
    """What the host's pause reads: its folder, the rate probe, and the free space reader"""

    folder: Path
    rate: RateProbe
    free: FreeSpace


def pause_path(folder: Path, cause: End, bucket: Bucket | None = None) -> Path:
    """`disk.json`, or a github_limit pause's `github_limit/<bucket>.json` (S-114-8)"""
    if cause not in HOST_CAUSES:
        raise ValueError(f"a host pause's cause is github_limit or disk, got {cause!r}")
    if (bucket is None) is (cause is End.GITHUB_LIMIT):
        raise ValueError("a github_limit pause is read by its bucket, and a disk pause by none")
    return folder / f"{cause.value}.json" if bucket is None else folder / cause.value / f"{bucket}.json"


def load_host_pause(folder: Path, cause: End, bucket: Bucket | None = None) -> HostPause | None:
    """The host's pause for cause (and a github_limit's bucket), lifted or not, None without one;
    a file shipmill doesn't write is refused"""
    path = pause_path(folder, cause, bucket)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not {"cause", "at"} <= set(data) <= KEYS:
            raise ValueError("expected cause, session or gate, at, and resets_at and lifted or not")
        if data["cause"] != cause.value:
            raise ValueError(f"cause must be {cause.value}, got {data['cause']!r}")
        for key in ("session", "gate"):
            if key in data and not isinstance(data[key], str):
                raise ValueError(f"{key} must be a string")
        if data.get("bucket", None if bucket is None else bucket.name) != (None if bucket is None else bucket.name):
            raise ValueError(f"bucket must be {bucket}")
        resets = moment(data["resets_at"], "resets_at") if "resets_at" in data else None
        lifted = moment(data["lifted"], "lifted") if "lifted" in data else None
        at = moment(data["at"], "at")
        return HostPause(cause, data.get("session"), at, resets, lifted, bucket, data.get("gate"))
    except ValueError as exc:
        raise malformed(path, exc) from None


def save_host_pause(folder: Path, pause: HostPause) -> None:
    """The host's pause written under the folder's flock, which every gate on the host takes"""
    with locked(folder, HOST_PAUSE_LOCK):
        write(pause_path(folder, pause.cause, pause.bucket), pause.record())


def lift_host_pause(folder: Path, pause: HostPause, now: dt.datetime, why: str) -> None:
    """The pause kept, marked lifted at now, and its lift journalled with why (S-115-9). One a tick's refusal wrote
    is dropped: no later tick writes it again for a session's end. Under the folder's flock, and only while the
    record is still the pause read: one another gate lifted or replaced since is left as it is (#3871)"""
    path = pause_path(folder, pause.cause, pause.bucket)
    with locked(folder, HOST_PAUSE_LOCK):
        if load_host_pause(folder, pause.cause, pause.bucket) != pause:
            return
        if pause.gate is None:
            write(path, pause.lifting(now).record())
        else:
            path.unlink(missing_ok=True)
        journal_pause(folder, pause, "lift", now, why)


def journal_pause(folder: Path, pause: HostPause, event: str, at: dt.datetime, why: str) -> None:
    """S-115-9: a pause's start or lift, one line of the journal"""
    journal_line(folder, PauseLine(at, event, pause.cause.value, pause.bucket, why))


def noted_host(
    seams: HostSeams, cause: End | None, session: str | None, ended: dt.datetime, dry_run: bool, bucket: Bucket
) -> HostPause | None:
    """Spec 095 (S-095-3): the last headless session ended github_limit or disk, so the host
    pauses: the cause, the session, when it ended, and for github_limit the reset the rate probe
    reads now, on bucket, the budget the gate's sessions spend, with its own token (S-114-8).
    Written once per session, as spec 089's credential pause is: while gate.json keeps naming it,
    a later tick finds the record, lifted or not, and writes nothing; a pause of the cause (and
    bucket) that holds is kept. A dry run writes nothing and returns the pause it would write.
    None when nothing is written. The record is read again and written, and its start journalled, under the
    folder's flock, so a pause another gate wrote since the first read is neither lost nor started twice (#3871)"""
    if cause is None or cause not in HOST_CAUSES or session is None:
        return None
    named = bucket if cause is End.GITHUB_LIMIT else None
    if not pauses_host(load_host_pause(seams.folder, cause, named), session):
        return None
    rate = None if named is None else seams.rate(named)
    pause = HostPause(cause, session, ended, None if rate is None else rate.resets, bucket=named)
    if dry_run:
        return pause
    with locked(seams.folder, HOST_PAUSE_LOCK):
        if not pauses_host(load_host_pause(seams.folder, cause, named), session):  # another gate wrote one meanwhile
            return None
        write(pause_path(seams.folder, cause, named), pause.record())
        journal_pause(seams.folder, pause, "start", ended, pause.started())
    return pause


def noted_refusal(seams: HostSeams, repo: str, bucket: Bucket, now: dt.datetime, dry_run: bool) -> HostPause:
    """S-155-12: GitHub's limit refused a call of repo's tick and named no reset, so the bucket pauses for
    SECONDARY_HOLD from now, the refusal's own time; one that holds already is kept. A dry run writes nothing.
    Read, written and journalled under the folder's flock, so two gates refused at once start it once (#3871)"""
    if dry_run:
        found = load_host_pause(seams.folder, End.GITHUB_LIMIT, bucket)
        return found if found is not None and found.holds else HostPause.by_tick(repo, bucket, now)
    with locked(seams.folder, HOST_PAUSE_LOCK):
        found = load_host_pause(seams.folder, End.GITHUB_LIMIT, bucket)
        if found is not None and found.holds:
            return found
        pause = HostPause.by_tick(repo, bucket, now)
        write(pause_path(seams.folder, End.GITHUB_LIMIT, bucket), pause.record())
        journal_pause(seams.folder, pause, "start", now, pause.started())
    return pause


def host_paused(
    seams: HostSeams, noted: HostPause | None, checkout: Path, now: dt.datetime, dry_run: bool, bucket: Bucket
) -> HostHeld | None:
    """Spec 095 (S-095-4 to S-095-6): a tick of any gate on the host reads both host pauses
    before it launches, the github_limit one of bucket, the gate's (S-114-8). A github_limit
    pause lifts on the first tick the bucket's rate probe shows room, else, the probe unread, at
    its reset or GitHub's hour after the end; a disk pause on the first tick the checkout's file
    system has DISK_FLOOR free. A lifted pause is kept, marked lifted (a dry run marks nothing).
    noted is the pause this tick wrote, which a dry run didn't. The first that still holds is the
    tick's PAUSED; None when none holds"""
    for cause in HOST_CAUSES:
        named = bucket if cause is End.GITHUB_LIMIT else None
        found = noted if noted is not None and noted.cause is cause else load_host_pause(seams.folder, cause, named)
        held = held_or_lifted(seams, found, checkout, now, dry_run)
        if held is not None:
            return held
    return None


def bucket_paused(seams: HostSeams, bucket: Bucket, now: dt.datetime, dry_run: bool) -> HostHeld | None:
    """Spec 114 (S-114-9), before a tick's first GitHub read: bucket's github_limit pause, lifted as
    host_paused lifts it; None when it doesn't hold"""
    return held_or_lifted(seams, load_host_pause(seams.folder, End.GITHUB_LIMIT, bucket), seams.folder, now, dry_run)


def held_or_lifted(
    seams: HostSeams, found: HostPause | None, checkout: Path, now: dt.datetime, dry_run: bool
) -> HostHeld | None:
    """The PAUSED of a pause that still holds; None without one, or once it lifts, which is kept marked
    lifted and journalled with why (a dry run marks nothing)"""
    if found is None or not found.holds:
        return None
    held = still_held(found, seams.rate, seams.free, checkout, now)
    if not isinstance(held, str):
        return held
    if not dry_run:
        lift_host_pause(seams.folder, found, now, held)
    return None
