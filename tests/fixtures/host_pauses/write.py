"""Writes the host's pauses as the installed shipmill writes them, into the folder it is given. The files
in `files/` are shipmill 0.417.0's, the last release before these pauses moved to v2 (spec 173, S-173-8), made
with

    uv run --no-project --python 3.14 --with shipmill==0.417.0 python write.py host_pauses

`python write.py --read <folder>` prints which gates the pauses in a folder hold, as that release's tick asks,
and with what reason. `read.txt` is its answer for these files, and for the same pauses as this tree writes
them. It calls only names that release has, so it doesn't run on this tree. Every value is made up"""

import datetime as dt
import sys
from pathlib import Path

from shipmill.host_pause import (  # type: ignore[import-not-found]
    HostSeams,
    Preflight,
    PreflightPause,
    PreflightReads,
    Rate,
    bucket_held,
    ended_held,
    github_held,
    host_paused,
    lift_host_pause,
    lift_preflight,
    noted_host,
    noted_network,
    noted_refused,
    preflight_held,
    start_preflight,
)

from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.gate_records import End

NOW = dt.datetime(2026, 12, 26, 9, 15, tzinfo=dt.UTC)
MINUTE = dt.timedelta(minutes=1)
HOST, APP, LIFTED = Bucket("host"), Bucket("app-7-acme"), Bucket("app-7-lifted")
KEY, OTHER = "00000000000000b1", "00000000000000b2"
REPO, CHECKOUT = "acme/widgets", Path("/made-up/checkout")
SESSIONS = [f"0b5f7c1e-{n}{n}{n}{n}-4{n}{n}{n}-8{n}{n}{n}-{str(n) * 12}" for n in range(1, 8)]
FULL = 5 * 1024**3 // 4


def seams(folder: Path, rate: Rate | None = None) -> HostSeams:
    return HostSeams(folder, lambda _: rate, lambda _: FULL)


def refusal(cause: Preflight, key: str | None, version: str | None = None) -> PreflightPause:
    return PreflightPause(cause, key, NOW, REPO, f"a made-up {cause.value} problem", "a made-up fix", version)


def written(folder: Path) -> None:
    """One pause of each cause that holds, and one of three causes that lifted, each by the function a
    tick calls"""
    spent = seams(folder, Rate(False, NOW + 40 * MINUTE))
    noted_host(spent, End.GITHUB_LIMIT, SESSIONS[0], NOW, False, HOST)
    noted_host(seams(folder), End.GITHUB_LIMIT, SESSIONS[1], NOW, False, APP)
    ended = noted_host(seams(folder), End.GITHUB_LIMIT, SESSIONS[2], NOW, False, LIFTED)
    lift_host_pause(folder, ended, NOW + 2 * MINUTE, "a made-up reason")
    noted_host(seams(folder), End.DISK, SESSIONS[3], NOW, False, HOST)
    start_preflight(folder, refusal(Preflight.HOOKS, None, "0.417.0"))
    for key in ("login", KEY, OTHER):
        start_preflight(folder, refusal(Preflight.CLAUDE, key))
    lift_preflight(folder, refusal(Preflight.CLAUDE, OTHER), NOW + 3 * MINUTE, "claude auth status passes")
    start_preflight(folder, refusal(Preflight.GITHUB, APP.name))
    noted_network(folder, HOST, SESSIONS[4], NOW, REPO, False)
    noted_refused(folder, KEY, SESSIONS[5], NOW - MINUTE, NOW, REPO, NOW, False)
    noted_refused(folder, OTHER, SESSIONS[6], NOW - MINUTE, NOW, REPO, NOW, False)
    # the gate of REPO finds the probe due, and is it
    reads = PreflightReads(lambda: None, lambda: True)
    preflight_held(folder, OTHER, reads, NOW + 31 * MINUTE, False, True, REPO)


def read(folder: Path) -> list[str]:
    """What holds a gate one minute on, by each question its tick asks, each a dry run that writes nothing"""
    now, found = NOW + MINUTE, []

    def say(asked: str, held: object) -> None:
        found.append(f"{asked}: {'nothing holds' if held is None else held.reason}")  # type: ignore[attr-defined]

    for bucket in (HOST, APP, LIFTED):
        say(f"bucket_held {bucket}", bucket_held(seams(folder), bucket, now, True))
        say(f"bucket_held {bucket}, room", bucket_held(seams(folder, Rate(True, None)), bucket, now, True))
        say(f"host_paused {bucket}", host_paused(seams(folder), None, CHECKOUT, now, True, bucket))
        say(f"github_held {bucket}", github_held(folder, bucket, lambda: True, now, True))
    for credential in ("login", KEY, OTHER):
        for version in ("0.417.0", None):
            reads = PreflightReads(lambda version=version: version, lambda: False)
            say(f"preflight_held {credential}, plugin {version}", preflight_held(folder, credential, reads, now, True))
        passes = PreflightReads(lambda: None, lambda: True)
        for repo in (REPO, "acme/gadgets"):
            say(
                f"preflight_held {credential}, {repo}",
                preflight_held(folder, credential, passes, now, True, True, repo),
            )
            say(f"ended_held {credential}, {repo}", ended_held(folder, credential, None, repo, now))
    say(f"ended_held {HOST}", ended_held(folder, None, HOST, REPO, now))
    return found


if __name__ == "__main__":
    if sys.argv[1] == "--read":
        print("\n".join(read(Path(sys.argv[2]))))
    else:
        written(Path(sys.argv[1]))
