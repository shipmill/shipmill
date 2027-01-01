"""This host's gate for a repo, read: its launchd job and log, what its sessions authenticate with, its last
tick and sweep, and the CLI it last ran as (specs 009, 035, 044 and 048), for `status` and `factory`"""

import dataclasses
import datetime as dt
import plistlib
import re
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import Identity, default_key
from shipmill.domain.gate.checkout import DISPLACED, EDITS
from shipmill.domain.gate.launchd_job import label, plist_of
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.release.version import Version
from shipmill.policy.agents import AgentsConfig
from shipmill.policy.gate_job import CHECK_FAILURES, Gate, Job, JobFiles, first_line
from shipmill.store.gate_cli import CLI_RECORD, load_cli
from shipmill.store.gate_records import HANDED, TICK, load_handed, load_tick
from shipmill.store.gates import ReadCredential, for_mode, job_credential, job_key
from shipmill.store.launchd_jobs import cli_fix, floating, read_job
from shipmill.store.walk_records import SWEEP, load_swept

type Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]
"""A command's run: a test's stand-in, else `host.launchd.host_run`"""
# the gate log's decision lines (QUIET, LAUNCH, ...), and the lines a failed tick leaves:
# a refusal's "shipmill: <error>", uvx's "error: ...", or a traceback
DECISION = re.compile(r"^[A-Z][A-Z_]*: ")
FAILURE = re.compile(r"^(?:shipmill: |error: |Traceback )")
# #3841: the lines a refusal tells under its own: its fix, who's next, what it wrote; never the failure
TOLD = re.compile(r"^shipmill: (?:fix|next|written): ")
# spec 113 (S-113-7): the UTC time `shipmill gate` starts each of its text lines with
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00 ")
UV_CAUSE = re.compile(r"^\s+Caused by: (.*)$")  # the chain uv prints under its `error:` line
# #848: uv couldn't reach the index: its fetch failed on DNS or on the connection itself
UV_OFFLINE = re.compile(r"^(?:dns error\b|client error \(Connect\)$)")


def parse_job(
    plist: dict[str, object], printed: str | None, log: str | None, written: dt.datetime | None, files: JobFiles
) -> Job:
    """printed is `launchctl print`'s output (None when the job isn't loaded); log is the log's
    text and written its modification time (both None without a log)"""
    interval = plist.get("StartInterval")
    state = re.search(r"^\tstate = (.+)$", printed or "", re.MULTILINE)
    code = re.search(r"^\tlast exit code = (.+)$", printed or "", re.MULTILINE)
    last, traceback = None, False
    causes: list[str] | None = None  # an `error:` line's `Caused by:` chain, as uv prints it
    for stamped in (log or "").splitlines():
        line = STAMP.sub("", stamped, count=1)  # spec 113: a gate line's time, which no reader matches on
        if TOLD.match(line):
            continue
        if DECISION.match(line) or FAILURE.match(line):
            last, traceback = line, line.startswith("Traceback ")
            causes = [line.removeprefix("error: ")] if line.startswith("error: ") else None
        elif causes is not None and (cause := UV_CAUSE.match(line)):
            causes.append(cause.group(1))
        elif traceback and line.strip() and not line[0].isspace():
            last = line  # a traceback's last unindented line is its error
        elif line.strip() and not line[0].isspace():
            causes = None  # the chain ended: whatever printed this line came after uv
    return Job(
        interval=dt.timedelta(seconds=interval) if isinstance(interval, int) else None,
        loaded=printed is not None,
        running=state is not None and state.group(1).strip() == "running",
        last_exit=code.group(1).strip() if code else None,
        last_run=written,
        last=last,
        failed=traceback or (last is not None and FAILURE.match(last) is not None),
        files=files,
        offline=causes is not None and uv_offline(causes),
    )


def uv_offline(causes: Sequence[str]) -> bool:
    """#848: uv's error chain says it couldn't fetch from the index for want of a network:
    `Failed to fetch: <url>` caused by a DNS or a connect error, never an HTTP status"""
    return any(c.startswith("Failed to fetch: ") for c in causes) and any(UV_OFFLINE.match(c) for c in causes)


def parse_waketime(text: str) -> dt.datetime | None:
    """`sysctl -n kern.waketime`: "{ sec = N, usec = M } <date>"; sec 0 before any sleep"""
    found = re.match(r"^\{ sec = (\d+), usec = \d+ \}", text.strip())
    if found is None:
        raise ShipmillError(f"sysctl kern.waketime printed {text.strip()!r}")
    sec = int(found.group(1))
    return dt.datetime.fromtimestamp(sec, tz=dt.UTC) if sec else None


def _checked(proc: subprocess.CompletedProcess[str], what: str) -> str:
    if proc.returncode != 0:
        raise ShipmillError(f"{what} failed (exit {proc.returncode}): {proc.stderr.strip()[-500:]}")
    return proc.stdout


def launchctl_printed(repo: str, uid: int, run: Runner) -> str | None:
    """`launchctl print` of the repo's gate job: its output, or None when the job isn't loaded"""
    proc = run(["launchctl", "print", f"gui/{uid}/{label(repo)}"])
    return proc.stdout if proc.returncode == 0 else None


def _plist(path: Path) -> dict[str, object]:
    with path.open("rb") as handle:
        plist = plistlib.load(handle)
    if not isinstance(plist, dict):
        raise ShipmillError(f"{path} is not a launchd job")
    return plist


def gate_of(
    repo: str,
    agents: AgentsConfig | None,
    mode_set: bool,
    home: Path,
    platform: str,
    run: Runner,
    app: Callable[[int, Path], Identity] | None,
    uid: int,
    read: ReadCredential,
) -> Gate:
    """The gate of [agents] (None: the config has none), mode_set whether it names mode (D-20); on a
    Mac, the gate's launchd job, its log, and the last wake; with an app_id, the App check, with the
    key the job passes the gate (`--app-key`), else the App's default key, unless that key isn't on
    this host; app None runs no App check, as `shipmill factory --only gate` reads nothing of GitHub
    (#2592). With [agents], the credential file the gate would read: the job's --anthropic-api-key
    (spec 100), refused as the tick refuses it on an interactive gate or, unopened, on a job without
    --sandbox (S-100-23), else its --claude-token, else the default token file (spec 035), read
    with read"""
    launchd = platform == "darwin"
    job, key, woke = None, None, None
    job_args: list[str] | None = None
    job_error = None
    plist_path = plist_of(repo, home)
    if agents is not None and launchd and plist_path.is_file():
        try:  # spec 044: a job that can't be read is the gate check's error, never the report's end
            plist = _plist(plist_path)
            key = job_key(plist)
            found_args = plist.get("ProgramArguments")
            job_args = [str(a) for a in found_args] if isinstance(found_args, list) else None
            printed = launchctl_printed(repo, uid, run)
            log_path = plist.get("StandardOutPath")
            log = Path(log_path) if isinstance(log_path, str) else None
            files = JobFiles(plist_path, log, uid)
            if log is not None and log.is_file():
                written = dt.datetime.fromtimestamp(log.stat().st_mtime, tz=dt.UTC)
                job = parse_job(plist, printed, log.read_text(errors="replace"), written, files)
            else:
                job = parse_job(plist, printed, None, None, files)
            woke = parse_waketime(_checked(run(["sysctl", "-n", "kern.waketime"]), "sysctl kern.waketime"))
        except CHECK_FAILURES as exc:
            job, key, job_args, woke, job_error = None, None, None, None, first_line(exc)
    identity, error, absent = None, None, None
    if app is not None and agents is not None and agents.app_id is not None:
        path = key if key is not None else default_key(agents.app_id, home)
        if not path.is_file():
            absent = path
        else:
            try:
                identity = app(agents.app_id, path)
            except ShipmillError as exc:  # the check's failure is the report's finding (S-009-4)
                error = str(exc)
    credential = None if agents is None else for_mode(job_credential(job_args, home, repo, read), agents.mode)
    return Gate(
        agents,
        mode_set,
        launchd,
        job,
        woke,
        identity,
        error,
        absent,
        credential=credential,
        home=home,
        job_error=job_error,
    )


def with_tick(gate: Gate, state: Path | None) -> Gate:
    """Spec 048: the gate's last real tick, tick.json in its state folder, and spec 047: its last
    sweep's config-upgrade proposal, from sweep.json, for the gate check; one that can't be read is
    that check's error, never the report's end (D-55). #4028: when it takes each item it handed out again, from
    handed.json, save an idle one, which waits for a change. And the tracked changes its ticks set aside (D-251), in the
    private git dirs of the repo's worktrees, beside the state folder. A folder outside git keeps none"""
    if state is None:
        return gate
    saved = sorted(state.parent.glob(f"worktrees/*/{DISPLACED}/*{EDITS}"))
    gate = dataclasses.replace(gate, saved_edits=tuple(saved))
    try:
        gate = dataclasses.replace(gate, tick=load_tick(state / TICK))
    except CHECK_FAILURES as exc:
        gate = dataclasses.replace(gate, tick_error=first_line(exc))
    if gate.agents is not None:
        retry = dt.timedelta(hours=gate.agents.retry_hours)
        try:
            hands = load_handed(state / HANDED).hands
            gate = dataclasses.replace(gate, retries={k: h.retried(retry) for k, h in hands.items() if not h.idle})
        except CHECK_FAILURES as exc:
            gate = dataclasses.replace(gate, hands_error=first_line(exc))
    try:
        swept = load_swept(state / SWEEP)
    except CHECK_FAILURES as exc:
        return dataclasses.replace(gate, sweep_error=first_line(exc))
    return dataclasses.replace(gate, upgrades=None if swept is None else swept.upgrades)


def gate_cli(version: Version, job: dict[str, object] | None, repo: str) -> GateCli:
    """S-031-17: the gate's CLI at version, run by job (None: a tool install), with cli_fix's
    fix; a job on @v0 owes that rewrite whether or not its CLI lags (#597)"""
    return GateCli(version, cli_fix(job, repo), floating(job))


def gate_cli_of(repo: str, state: Path | None, home: Path) -> GateCli | None:
    """S-031-17: the version the repo's gate last ran as (None before one recorded it), with the
    fix for its install: its launchd job's, else uv's"""
    if state is None:
        return None
    version = load_cli(state / CLI_RECORD)
    return None if version is None else gate_cli(version, read_job(repo, home), repo)
