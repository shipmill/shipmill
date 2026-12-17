#!/usr/bin/env python3
"""Gather a repo's weekly retro, and check its proposals against the open issues.

Usage: retro.py gather <owner/repo> [--days 7] [--environment NAME ...]
                       [--incident-label incident] [--bot LOGIN ...] [--json]
                       [--goals [--checkout DIR] [--stalled-weeks 3] [--met-weeks 4]]
                       [--decisions [--checkout DIR] [--raise-at 2] [--lower-after 4]
                                    [--lower-rate 90] [--lower-min 10] [--revert-days 14]
                                    [--role NAME=FILLER[,FILLER...] ...]]
                       [--reviews]
       retro.py findings <owner/repo> [--days 28] [--bot LOGIN ...] [--json]
       retro.py proposal <body-file> --repo <owner/repo> [--bot LOGIN ...] [--max-open 3]
       retro.py dedupe <owner/repo> --title TITLE [--title TITLE ...] [--json]

gather   runs metrics.py (with --since and --until) over this week, from the UTC midnight
         --days before today's to now, and over the --days before that, so every earlier
         week starts and ends at a UTC midnight (spec 112), and prints each measure for both
         windows; then the pull requests of the window that were refused (closed without a
         merge) or reworked (merged after a review requested changes). Read-only on GitHub.
         A closed week (ended at least an hour ago) is read once: its metrics.py JSON is
         kept in <git rev-parse --git-common-dir of --checkout>/shipmill/metrics/<key>.json,
         written by rename, and read there by the next gather; <key> is the SHA-256 of the
         repo, the week's bounds, metrics.py's arguments but --json, --since, and --until,
         and metrics.py's own SHA-256. A malformed file, or one whose key doesn't hash to
         its name, exits 2 naming it; files of weeks that ended over 60 days ago are
         deleted; with --checkout outside a git checkout nothing is kept.
         One gather runs at a time on a host (spec 112): it holds an exclusive lock on
         $XDG_CACHE_HOME/shipmill/locks/report.lock (else ~/.cache/...), which holds its
         repo and pid and frees when its process exits, killed or not. A second gather waits
         for it, saying so on stderr; after 10 minutes waiting it exits 2 with `another report
         holds this host's lock: <repo> (pid <pid>) for <minutes> min`
         --goals adds the report per goal of the direction (spec 027), read at origin/HEAD's
         commit of DIR, a checkout of the repo on any branch or HEAD (no origin/HEAD: exit 2;
         #1876), through `shipmill product show --json --local` (as `uvx shipmill==<version>`,
         the version in the plugin's .claude-plugin/plugin.json, spec 031; a direction it
         refuses exits 2; --local: the repo's own goals, never a component's product home's,
         spec 071); without
         docs/product.md it says so and exits 0. "A week" is one --days window. Per goal: the
         issues closed as completed and the pull requests merged that served it, this week
         and the week before (an issue by its latest trusted verdict comment's `Serves:`, or
         the `serves:` of a spec listing it under Issues; a pull request by its `## Plan`
         `Serves:`); its measure met, not met, no data, or no measure, from metrics.py, and
         the weeks in a row it was met (metrics.py runs for earlier weeks, up to
         --met-weeks, only while a measured goal is still met); for a not-met
         issue_to_release_* or lead_time_* measure, grew_most: the stage whose same statistic
         grew most in hours from the week before (spec 066); stalled when nothing served
         it in each of the last --stalled-weeks weeks, unless its id entered the direction
         (git log in DIR) fewer weeks ago. Then the `quality bar` row, the off-direction
         verdicts (postponed for no goal, won't fix for a non-goal, the most-cited N-n, ties
         to the lowest id), and the agent-made merged pull requests whose plan names no
         listed goal. A verdict comment counts only when a verdict pair opens it (spec 160:
         postponed for no goal, word=postponed with no serves and docs/product.md among its
         revisit paths; won't fix for a non-goal, word=wont-fix with its hits) and an OWNER,
         MEMBER, or COLLABORATOR or a --bot login wrote it (D-29)
         --decisions adds the report per zone of the decision policy (spec 030), the levels
         read from .github/shipmill.toml [decisions] at DIR's origin/HEAD (none: exit 2;
         the zones, defaults, and floors from github-issue-triage's decisions.py). Per zone,
         on the issues' and pull requests' comments posted in this --days window by a
         trusted author as above: the decided markers, the veto-handled markers, the
         needs-decision questions naming a zone, those answered, and those answered with
         the recommended option: the needs-decision marker's answer= when it has one, else the first
         answer after the question (a trusted person's reply without the agent marker, or a
         --bot login's relay `Decision by @<login>` naming the maintainer the --role flags
         give), its first non-blank line taking the option marked (recommended) as it stands,
         its number or its text alone or both as listed (`1. <text>`); an answer that can't be
         read is answered and not recommended, a question with no answer yet is not answered;
         and the same over the last --lower-after windows, with the rate, the percent
         recommended of answered, rounded down. Questions whose marker names no zone
         are counted apart (`unzoned`, with their items) and with the rest under `all`, never
         in a zone. Per zone, the decided markers over the windows and what became of each
         item (spec 058): vetoed (a veto-handled marker for the zone after it), else reverted
         (within --revert-days after it, an issue reopened, or a merged pull request reverted
         by another merged one: a body line `Reverts <owner/repo>#N` or `Reverts #N`, or the
         title `Revert "<its title>"`), else held once the marker is --revert-days old. It
         proposes `Decision policy: <zone> from notify to ask` for a zone at notify with
         --raise-at vetoes or more this window (reverted items count for nothing), and
         `<zone> from ask to notify` for a zone at ask, above its floor, whose answered
         questions over the --lower-after windows number at least --lower-min (10) with at
         least --lower-rate (90, 1 to 100) percent recommended; never notify to act. A marker
         naming no zone id is listed apart
         --reviews adds the review records (spec 075): the reviews submitted in the window by
         a --bot login (needed) whose first line is `<!-- shipmill:review merge|refuse -->`,
         read from GitHub alone. The refuse records, `verified` when the line right after the
         marker is exactly `<!-- shipmill:findings confirmed=N rejected=N minor=N -->`, else
         `unverified` (with their pull requests); the merge records with that line,
         `overturned`; the confirmed, rejected, and minor totals over every record with it; and
         `first_reviewer_wrong`, the percent rejected of the three, rounded down, or `no data`
         when there are none. --json holds them under `reviews`. Anyone else's review counts
         for nothing
findings what reviews raised on the pull requests closed, merged or not, in the last --days
         (spec 077), newest pull request first, each item with an F-n id: `record`, a --bot
         login's review whose first line is `<!-- shipmill:review merge|refuse -->`; `review`,
         a review that requested changes, and `comment`, an inline review comment (with its
         path:line), by an OWNER, MEMBER, or COLLABORATOR who is no --bot login, without the
         agent marker; `refusal`, the newest comment at or before the close of a pull request
         closed unmerged, by a --bot login or an OWNER, MEMBER, or COLLABORATOR. Each names its
         author, the head it was raised on, the I-n, N-n, Q-n, and D-n ids it cites, and its
         text cut at 600 characters. Anyone else's is left out whole (D-16), and a pull request
         with no item is not listed. Then Proposed: every `rule-proposal` issue, of any age,
         whose body opens with the `rule-proposal pulls=N,M place=P` pair (spec 160) and whose
         author is trusted as above, as open, accepted (closed as completed), or declined
         (closed as not planned). --json prints {window, findings, proposed}. Read-only
proposal checks a rule proposal's body before it is filed (spec 077). Exit 2, naming the
         first fault: the body doesn't open with a well-formed `rule-proposal` pair, the pair
         `shipmill marker render rule-proposal` prints (a place outside lint, type, import,
         test, prose is malformed), or it names fewer than two distinct pull requests; Rule,
         Raised in, or Place is missing or empty; Rule is more than one line or over 200 characters; Raised
         in has no `- #N` line for a pull request of the pair. For a place other than prose:
         Enforced by has no fenced block; Shown failing lacks `Command:`, `Head:` with a
         40-character SHA, a non-zero `Exit:`, or fenced output of 1 to 30 lines; On the
         default branch is missing. A prose proposal needs a non-empty Why prose. Exit 1 with
         `DUPLICATE #N (<state>): <title>` when `Rule: <the rule>` matches a Proposed issue's
         title in any state (as dedupe compares), or `FULL: K proposals wait on an answer`
         when --max-open (3) or more open Proposed issues carry needs-decision. Exit 0
         printing the title. Read-only
dedupe   each proposed issue title against the repo's open issues: DUPLICATE with the open
         issue whose title matches (ignoring case, punctuation, and spacing); else, searching
         the closed issues by the title's words, DECLINED with the newest one closed as not
         planned whose title matches (a declined proposal is never proposed again, D-10; one
         closed as completed doesn't count); else NEW. --json adds `declined`, that issue's
         number or null. Read-only: the retro opens only the NEW ones

Exit 0 on success (dedupe: every title is new), 1 when dedupe finds a duplicate or a declined
title, or proposal
refuses a well-formed body, 2 on bad
input or a gh, git, shipmill, or metrics.py failure. A gh read GitHub refuses with its
secondary rate limit waits 60, 120, then 240 seconds, one stderr line per wait, and fails on
the fourth refusal; one refused with the primary limit fails at once (spec 112). Needs the
gh CLI, authenticated, and for --goals git and uvx.

Moved here from skills/github-ship-watch/scripts/retro.py, as it was (spec 148, S-148-9). That
file keeps the guard and a shim: a script that loads it by its path gets this module's names as
the same objects, and run as a program, or as `shipmill script retro`, it calls main. metrics.py
runs as the module shipmill.scripts.metrics of the package this one is in (METRICS_COMMAND), and
its cache key hashes that module's file.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Container, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from shipmill import (
    cli_command,
    item_marks,
    marker_text,
    model,
    pool_marks,
    question_family,
    readings,
    review_marks,
    thread_marks,
    verdicts,
)
from shipmill.agent_marker import unsigned
from shipmill.question_family import AGENT_LINE, is_question
from shipmill.question_family import NOTE_START as NOTE_START
from shipmill.question_family import first_line as first_line
from shipmill.scripts import gh_call as _gh_call
from shipmill.scripts import metrics as _metrics
from shipmill.scripts.metrics import (
    PULL_COMMITS,
    Runner,
    Variables,
    advance,
    agent_made,
    dig,
    gh_graphql,
    pages,
    patient,
    pull_commits,
    resource_limited,
    sized,
    span,
)

# shipmill.scripts.metrics's own file, whose content the metrics cache key hashes (spec 112), so
# the key changes when its logic does; the module runs as METRICS_COMMAND
METRICS = Path(_metrics.__file__).resolve()
# The child imports the package this process runs: run through its skill script with shipmill
# not installed, the guard made it importable only by appending its parent folder to sys.path,
# which a child doesn't inherit, so the child appends it too, after the standard library's and
# site's entries as the guard does, then runs the module as `-m` would
METRICS_BOOT = (
    "import runpy, sys; sys.path.append(sys.argv.pop(1)); "
    "runpy.run_module('shipmill.scripts.metrics', run_name='__main__', alter_sys=True)"
)
METRICS_COMMAND = (sys.executable, "-P", "-c", METRICS_BOOT, str(METRICS.parents[2]))
PR_LIMIT = 500  # closed pull requests in one window; more is refused, not truncated
ISSUE_LIMIT = 1000


@dataclass(frozen=True)
class Change:
    measure: str
    previous: str
    current: str


@dataclass(frozen=True)
class Pull:
    number: int
    title: str
    url: str
    why: str


@dataclass(frozen=True)
class Verdict:
    title: str
    duplicate: int | None  # the open issue it matches
    existing: str
    declined: int | None = None  # with no open match, the issue closed as not planned it matches


def fail(message: str) -> SystemExit:
    sys.stderr.write(f"error: {message}\n")
    return SystemExit(2)


REPORT_PRIORITY = {"SHIPMILL_GH_PRIORITY": "report"}  # spec 114: a report's gh goes last on its bucket


# shipmill.scripts.gh_call: the one way shipmill's scripts run gh, a read that failed on a
# transient error run once more (S-011-11, #2117)


def gh_call_module() -> ModuleType:
    """shipmill.scripts.gh_call, the one each skill script registers as shipmill_gh_call"""
    loaded = sys.modules.get("shipmill_gh_call")
    if loaded is not None:
        return loaded
    sys.modules["shipmill_gh_call"] = _gh_call
    return _gh_call


gh_call = gh_call_module()


def run_command(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    found: subprocess.CompletedProcess[str] = gh_call.run(cmd, env={**os.environ, **REPORT_PRIORITY})
    return found


def gh_output(
    cmd: list[str],
    fix: str = "",
    run: Callable[[list[str]], Any] = run_command,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """gh's stdout for a command, waiting out GitHub's secondary limit; any failure exits 2"""
    proc = patient(lambda: run(["gh", *cmd]), sleep)
    if proc.returncode != 0:
        raise fail(f"gh {' '.join(cmd[:2])}: {proc.stderr.strip()}{fix}")
    return str(proc.stdout)


def gh(cmd: list[str]) -> Any:
    return json.loads(gh_output(cmd))


GH_FIX = "; check `gh auth status` and the repo's name, then run findings again"


def gh_read(cmd: list[str], run: Callable[[list[str]], Any] = run_command) -> Any:
    """gh's JSON for a command, naming the fix when it fails; a `gh api --paginate ... --jq .[]`
    read gives one JSON value per line, returned as a list"""
    out = gh_output(cmd, GH_FIX, run)
    if "--paginate" in cmd:
        return [json.loads(line) for line in out.splitlines() if line.strip()]
    return json.loads(out)


def timestamp(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)  # noqa: UP017 (runs under 3.10 too)


# -- one report at a time on a host (spec 112) -------------------------------------------------

REPORT_WAIT = 600.0  # seconds a gather waits for the host's report lock before it exits 2
LOCK_POLL = 1.0

if sys.platform == "win32":
    import msvcrt

    # msvcrt.locking locks one byte at the current position; every process locks byte 0
    def try_lock(handle: Any) -> bool:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

else:
    import fcntl

    def try_lock(handle: Any) -> bool:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True


def report_lock_path() -> Path:
    """$XDG_CACHE_HOME/shipmill/locks/report.lock, else ~/.cache's, beside suite_lock.py's"""
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "shipmill" / "locks" / "report.lock"


def lock_holder(handle: Any, now: dt.datetime) -> str:
    """`<repo> (pid <pid>) for <minutes> min` from the holder's line, or what the file lacks"""
    handle.seek(0)
    try:
        text = handle.read().strip()
    except PermissionError:  # on Windows the holder's lock on byte 0 denies other processes a read
        text = ""
    # Empty or cut short: the holder has the lock but hasn't written its line yet (or, on
    # Windows, its lock keeps the line from being read)
    unnamed = "a holder that hasn't named itself yet"
    try:
        held = json.loads(text)
    except ValueError:
        return unnamed
    if not isinstance(held, dict) or not {"repo", "pid", "since"} <= held.keys():
        return unnamed
    minutes = int((now - timestamp(str(held["since"]))).total_seconds() // 60)
    return f"{held['repo']} (pid {held['pid']}) for {minutes} min"


@contextmanager
def report_lock(
    repo: str,
    path: Path,
    wait: float = REPORT_WAIT,
    poll: float = LOCK_POLL,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[None]:
    """Hold the host's report lock while a gather runs: wait for another holder up to `wait`
    seconds, then exit 2 naming it. The lock is the open file's, so it frees when this process
    exits, killed or not; the file's contents only name the holder"""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+")  # noqa: SIM115 - held until the gather ends
    try:
        deadline = clock() + wait
        waiting = False
        while not try_lock(handle):
            if clock() >= deadline:
                raise fail(f"another report holds this host's lock: {lock_holder(handle, utc_now())}")
            if not waiting:
                sys.stderr.write(
                    f"waiting for this host's report lock ({path}), held by {lock_holder(handle, utc_now())}\n"
                )
                sys.stderr.flush()
                waiting = True
            sleep(poll)
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps({"repo": repo, "pid": os.getpid(), "since": utc_now().isoformat()}) + "\n")
        handle.flush()
        yield
    finally:
        handle.close()  # never LOCK_UN before close: closing frees it, and only once the gather ends


# -- gather ---------------------------------------------------------------------------------


def compare(previous: dict[str, Any], current: dict[str, Any]) -> list[Change]:
    """Each measure of the current window beside the previous window's, in metrics.py's order"""
    before = {m["measure"]: m["text"] for m in previous["measures"]}
    missing = [m["measure"] for m in current["measures"] if m["measure"] not in before]
    if missing:
        raise fail(f"the earlier window has no {', '.join(missing)}")
    return [Change(m["measure"], before[m["measure"]], m["text"]) for m in current["measures"]]


def classify(pulls: list[dict[str, Any]], start: dt.datetime, end: dt.datetime) -> tuple[list[Pull], list[Pull]]:
    """The window's refused pull requests (closed unmerged) and reworked ones (merged after a
    review requested changes), each newest first as gh lists them"""
    refused, reworked = [], []
    for p in pulls:
        if p["mergedAt"] is None:
            if p["closedAt"] is not None and start <= timestamp(p["closedAt"]) <= end:
                refused.append(Pull(p["number"], p["title"], p["url"], "closed without a merge"))
            continue
        if not start <= timestamp(p["mergedAt"]) <= end:
            continue
        asked = sorted(
            {(r["author"] or {}).get("login", "ghost") for r in p["reviews"] if r["state"] == "CHANGES_REQUESTED"}
        )
        if asked:
            reworked.append(Pull(p["number"], p["title"], p["url"], "changes requested by @" + ", @".join(asked)))
    return refused, reworked


@dataclass(frozen=True)
class Sources:
    """Everything gather reads from outside, injectable for tests: gh's JSON for a command,
    metrics.py's JSON for a window, GitHub's GraphQL, a command run (git, shipmill), how
    shipmill is run, and the time gather reads as now"""

    gh: Callable[[list[str]], Any]
    metrics: Callable[[Window], dict[str, Any]]
    graphql: Runner = gh_graphql
    command: Callable[[list[str]], subprocess.CompletedProcess[str]] = run_command
    shipmill: tuple[str, ...] = field(default_factory=tuple)
    now: Callable[[], dt.datetime] = utc_now


def sources_for(args: argparse.Namespace) -> Sources:
    extra = [f"--environment={e}" for e in args.environment] + [f"--bot={b}" for b in args.bot]
    extra.append(f"--incident-label={args.incident_label}")
    shipmill = pinned_shipmill() if args.goals else ()
    now = utc_now()
    reader = MetricsReader(args.repo, tuple(extra), cache_folder(args.checkout), now)
    reader.prune()
    return Sources(gh, reader, shipmill=shipmill, now=lambda: now)


# -- the metrics windows and their cache (spec 112) --------------------------------------------

CLOSED_AFTER = dt.timedelta(hours=1)  # a window this long past its end is closed: GitHub indexes late
CACHE_KEEP = dt.timedelta(days=60)  # a cached window that ended longer ago is deleted
CACHE_DIR = "metrics"  # in the checkout's state folder, beside the gate's sweep.json
KEY_FIELDS = ("arguments", "end", "metrics", "repo", "start")
REPORT_FIELDS = ("end", "measures", "start")


def open_window(now: dt.datetime, days: int) -> Window:
    """This week: from the UTC midnight days before today's to now"""
    midnight = now.astimezone(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)  # noqa: UP017
    return Window(midnight - dt.timedelta(days=days), now)


def week_before(window: Window, days: int) -> Window:
    """The days before the window's start, so it ends where the window starts"""
    return Window(window.start - dt.timedelta(days=days), window.start)


def run_metrics(cmd: list[str]) -> dict[str, Any]:
    """metrics.py run with the report priority, which its gh inherits (spec 114)"""
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env={**os.environ, **REPORT_PRIORITY})
    if proc.returncode != 0:
        raise fail(f"metrics.py: {proc.stderr.strip()}")
    found: dict[str, Any] = json.loads(proc.stdout)
    return found


def cache_folder(checkout: Path) -> Path | None:
    """<git rev-parse --git-common-dir of checkout>/shipmill/metrics, the gate's state folder's;
    None for a missing folder or one outside git, where nothing is kept"""
    if not checkout.is_dir():
        return None
    cmd = ["git", "-C", str(checkout), "rev-parse", "--path-format=absolute", "--git-common-dir"]
    # LC_ALL=C: the "not a git repository" check reads git's message, which a localized git translates
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env={**os.environ, "LC_ALL": "C"})
    if proc.returncode != 0 and "not a git repository" in proc.stderr:
        return None
    if proc.returncode != 0:
        raise fail(f"git rev-parse in {checkout}: {proc.stderr.strip()}")
    return Path(proc.stdout.strip()) / "shipmill" / CACHE_DIR


def key_name(key: dict[str, Any]) -> str:
    """The SHA-256 of the key's canonical JSON: the cache file's name"""
    canonical = json.dumps(key, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def read_cached(path: Path) -> dict[str, Any]:
    """A cache file as gather writes it, `{"key": {...}, "report": {...}}` whose key hashes to
    its name; anything else exits 2 naming the file"""
    fix = "; delete it and gather again"
    try:
        found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as broken:
        raise fail(f"{path}: not a metrics cache file: {broken}{fix}") from None
    shaped = isinstance(found, dict) and sorted(found) == ["key", "report"]
    key = found.get("key") if shaped else None
    report = found.get("report") if shaped else None
    if not (
        isinstance(key, dict)
        and tuple(sorted(key)) == KEY_FIELDS
        and all(isinstance(key[k], str) for k in ("end", "metrics", "repo", "start"))
        and isinstance(key["arguments"], list)
        and all(isinstance(a, str) for a in key["arguments"])
        and isinstance(report, dict)
        and all(k in report for k in REPORT_FIELDS)
    ):
        raise fail(f'{path}: not the metrics cache file gather writes, {{"key": {{...}}, "report": {{...}}}}{fix}')
    try:
        ended = timestamp(key["end"])
    except ValueError:
        ended = None
    if ended is None or ended.tzinfo is None:
        raise fail(f"{path}: its key's end is not a time with its offset: {key['end']!r}{fix}")
    if key_name(key) != path.stem:
        raise fail(f"{path}: its key doesn't hash to its name{fix}")
    if not (
        isinstance(report["start"], str)
        and isinstance(report["end"], str)
        and isinstance(report["measures"], list)
        and same_moment(report["start"], key["start"])
        and same_moment(report["end"], key["end"])
    ):
        raise fail(f"{path}: its report is not metrics.py's JSON for its key's window{fix}")
    return found


def same_moment(text: str, other: str) -> bool:
    """Whether two times with their offsets name the same instant; a malformed one names none"""
    try:
        moment, then = timestamp(text), timestamp(other)
    except ValueError:
        return False
    return moment.tzinfo is not None and then.tzinfo is not None and moment == then


@dataclass
class MetricsReader:
    """metrics.py's JSON for a window, run with --since and --until; a closed window (ended at
    least CLOSED_AFTER before now) is read from its cache file in folder, or run once and
    written there by rename; the open window, or any with no folder, always runs"""

    repo: str
    extra: tuple[str, ...]  # metrics.py's arguments but the repo, --json, --since, and --until
    folder: Path | None
    now: dt.datetime
    run: Callable[[list[str]], dict[str, Any]] = run_metrics
    script: Path = METRICS  # the file whose content the key hashes: the module METRICS_COMMAND runs
    _digest: str = field(default="", init=False)

    def __post_init__(self) -> None:
        self._digest = hashlib.sha256(self.script.read_bytes()).hexdigest()

    def key(self, window: Window) -> dict[str, Any]:
        return {
            "repo": self.repo.lower(),
            "start": iso_z(window.start),
            "end": iso_z(window.end),
            "arguments": sorted(self.extra),
            "metrics": self._digest,
        }

    def __call__(self, window: Window) -> dict[str, Any]:
        since, until = iso_z(window.start), iso_z(window.end)
        cmd = [*METRICS_COMMAND, self.repo, "--since", since, "--until", until, "--json", *self.extra]
        if self.folder is None or window.end > self.now - CLOSED_AFTER:
            return self.run(cmd)
        key = self.key(window)
        path = self.folder / f"{key_name(key)}.json"
        if path.exists():
            cached: dict[str, Any] = read_cached(path)["report"]
            return cached
        report = self.run(cmd)
        self.folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=self.folder, prefix=f".{path.stem}.", suffix=".tmp", delete=False
        ) as out:
            json.dump({"key": key, "report": report}, out, indent=2, sort_keys=True)
            written = Path(out.name)
        os.replace(written, path)
        return report

    def prune(self) -> None:
        """Delete the cache files of windows that ended more than CACHE_KEEP before now"""
        if self.folder is None or not self.folder.is_dir():
            return
        for path in sorted(self.folder.glob("*.json")):
            if timestamp(read_cached(path)["key"]["end"]) < self.now - CACHE_KEEP:
                path.unlink()


def watch_state_module() -> ModuleType:
    """watch_state.py's logic: the package's shipmill.state.watch (S-148-7), loading no file"""
    return importlib.import_module("shipmill.state.watch")


def pinned_shipmill(plugin: Path | None = None) -> tuple[str, ...]:
    """`uvx shipmill==<version>`, the version in the plugin's .claude-plugin/plugin.json, as
    every skill runs the CLI (spec 031); a missing or malformed one exits 2 naming it"""
    watch_state = watch_state_module()  # loaded only for --goals, the one read that runs shipmill

    try:
        return tuple(watch_state.shipmill_cli(None, plugin or watch_state.PLUGIN_JSON))
    except watch_state.Refused as refused:
        raise fail(str(refused).removeprefix("error: ")) from None


def gather(args: argparse.Namespace, sources: Sources) -> int:
    """--goals and --decisions read the checkout's origin/HEAD commit, copied into a folder
    that lives as long as the gather (#1876)"""
    if not (args.goals or args.decisions):
        return gather_at(args, sources, None)
    with tempfile.TemporaryDirectory(prefix="shipmill-retro-") as folder:
        return gather_at(args, sources, snapshot(sources, args.checkout, Path(folder)))


def gather_at(args: argparse.Namespace, sources: Sources, at: Snapshot | None) -> int:
    maintainers = maintainer_logins(args.role) if args.decisions else frozenset()
    direction = read_direction(sources, at) if args.goals and at is not None else None
    levels = read_policy(at) if args.decisions and at is not None else None
    this_week = open_window(sources.now(), args.days)
    current = sources.metrics(this_week)
    previous = sources.metrics(week_before(this_week, args.days))
    start, end = timestamp(current["start"]), timestamp(current["end"])
    fields = "number,title,url,mergedAt,closedAt,reviews"
    search = f"closed:>={start:%Y-%m-%d}"
    cmd = [
        "pr",
        "list",
        "-R",
        args.repo,
        "--state",
        "closed",
        "--search",
        search,
        "-L",
        str(PR_LIMIT),
        "--json",
        fields,
    ]
    pulls = sources.gh(cmd)
    if len(pulls) >= PR_LIMIT:
        raise fail(f"{args.repo} closed {PR_LIMIT}+ pull requests since {start:%Y-%m-%d}; use a shorter --days")
    refused, reworked = classify(pulls, start, end)
    changes = compare(previous, current)
    goals: dict[str, Any] | None = None
    if args.goals:
        goals = {"direction": False}
        if direction is not None and at is not None:
            goals = goals_report(args, at, sources, direction, [current, previous])
    decisions = decisions_report(args, sources, levels, end, maintainers) if levels is not None else None
    reviews = None
    if args.reviews:
        reviews = reviews_report(fetch_reviews(sources, args.repo, start), frozenset(args.bot), start, end)
    if args.json:
        window = {"start": current["start"], "end": current["end"], "previous_start": previous["start"]}
        report = {
            "window": window,
            "metrics": [asdict(c) for c in changes],
            "refused": [asdict(p) for p in refused],
            "reworked": [asdict(p) for p in reworked],
        }
        if goals is not None:
            report["goals"] = goals
        if decisions is not None:
            report["decisions"] = decisions
        if reviews is not None:
            report["reviews"] = reviews
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    print(f"{args.repo}: the {args.days} days to {end:%Y-%m-%d %H:%M} UTC, against the {args.days} days before")
    for c in changes:
        print(f"  {c.measure:<22} {c.previous:<28} -> {c.current}")
    for name, found in (("Refused", refused), ("Reworked", reworked)):
        print(f"{name}: {len(found) or 'none'}")
        for p in found:
            print(f"  #{p.number} {p.title} ({p.why}) {p.url}")
    if goals is not None:
        print("\n".join(goals_text(goals)))
    if decisions is not None:
        print("\n".join(decisions_text(decisions)))
    if reviews is not None:
        print("\n".join(reviews_text(reviews)))
    return 0


# -- goals (spec 027) -------------------------------------------------------------------------

DIRECTION = "docs/product.md"
DIRECTION_DIR = "docs/product"
SPECS_DIR = "docs/specs"
QUALITY_BAR = "quality bar"
TRUSTED = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})  # D-16, D-29
_NAME = r"(?:G-[1-9][0-9]*|quality bar)"
# A pull request's plan, read as pr_gate.py reads it: the one `## Plan` section's `Serves:`
_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_PLAN_SERVES = re.compile(r"^\s*(?:[-*]\s+)?Serves:(.*)$")
_PLAN_QUALITY = re.compile(r"Q-[1-9][0-9]*")
_PLAN_QUALITY_IDS = re.compile(r"quality bar \(([^()]*)\)")
# A spec (docs/specs/NNN-<slug>.md): its `serves:` line and its `## Issues` items
_SPEC_NAME = re.compile(r"^\d{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
_SPEC_SERVES = re.compile(r"^serves:(.*)$")
_SPEC_ISSUE = re.compile(r"^- (?:([\w.-]+/[\w.-]+))?#(\d+)\b")
# Each registry metric (src/shipmill/product.py): metrics.py's measure and the key holding its value
METRIC_MEASURES = {
    "deploy_frequency": ("Deploy frequency", "value"),
    "lead_time_median": ("Lead time for changes", "value"),
    "lead_time_p90": ("Lead time for changes", "p90"),
    "change_failure_rate": ("Change failure rate", "value"),
    "time_to_restore_median": ("Time to restore", "value"),
    "issue_to_release_median": ("Issue to release", "value"),
    "issue_to_release_p90": ("Issue to release", "p90"),
    "human_touch": ("Human touch", "value"),
    "agent_share": ("Agent share", "value"),
    # Decided work GitHub credits to its deciders (spec 109)
    "decided_credited": ("Decided work credited", "value"),
    "decided_written_as_decider": ("Decided work written as the decider", "value"),
    # Issue to release by stage (spec 066)
    "issue_to_agent_comment_median": ("Issue to first agent comment", "value"),
    "issue_to_agent_comment_p90": ("Issue to first agent comment", "p90"),
    "issue_to_pr_median": ("Issue to PR opened", "value"),
    "issue_to_pr_p90": ("Issue to PR opened", "p90"),
    "issue_to_pr_person_median": ("Issue to PR opened, person-filed", "value"),
    "issue_to_pr_person_p90": ("Issue to PR opened, person-filed", "p90"),
    "issue_to_pr_agent_median": ("Issue to PR opened, agent-filed", "value"),
    "issue_to_pr_agent_p90": ("Issue to PR opened, agent-filed", "p90"),
    "pr_to_merge_median": ("PR opened to merged", "value"),
    "pr_to_merge_p90": ("PR opened to merged", "p90"),
    "merge_to_release_median": ("Merged to release", "value"),
    "merge_to_release_p90": ("Merged to release", "p90"),
    # Agent quality (spec 078)
    "first_pass_merge_rate": ("First-pass merge rate", "value"),
    "plan_match": ("Plan match", "value"),
    "review_time_median": ("Review time", "value"),
    "review_time_p90": ("Review time", "p90"),
}
MET, NOT_MET, NO_DATA, NO_MEASURE = "met", "not met", "no data", "no measure"
# A lead-time metric's stages (spec 066), in order: a not-met goal names the one that grew most
ISSUE_STAGES = ("Issue to PR opened", "PR opened to merged", "Merged to release")
LEAD_TIME_STAGES = {
    "issue_to_release_median": ISSUE_STAGES,
    "issue_to_release_p90": ISSUE_STAGES,
    "lead_time_median": ISSUE_STAGES[1:],
    "lead_time_p90": ISSUE_STAGES[1:],
}
STATISTICS = {"value": "median", "p90": "p90"}

ISSUES = """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $since: DateTime!) {
  repository(owner: $owner, name: $name) {
    issues(first: $size, after: $cursor, filterBy: {since: $since}, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number state stateReason closedAt
        comments(last: 50) {
          pageInfo { hasPreviousPage startCursor }
          nodes { databaseId body createdAt lastEditedAt url authorAssociation author { __typename login } }
        }
      }
    }
  }
}
"""
ISSUE_COMMENTS = """
query($owner: String!, $name: String!, $size: Int!, $cursor: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      comments(last: $size, before: $cursor) {
        pageInfo { hasPreviousPage startCursor }
        nodes { databaseId body createdAt lastEditedAt url authorAssociation author { __typename login } }
      }
    }
  }
}
"""
MERGED = """
query($owner: String!, $name: String!, $size: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: MERGED, first: $size, after: $cursor, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title url body updatedAt mergedAt
        commits(first: 100) { pageInfo { hasNextPage endCursor } nodes { commit { message } } }
      }
    }
  }
}
"""


@dataclass(frozen=True)
class Window:
    """One week: after start, up to and including end"""

    start: dt.datetime
    end: dt.datetime

    def __contains__(self, moment: dt.datetime) -> bool:
        return self.start < moment <= self.end


def weeks(end: dt.datetime, days: int, count: int) -> list[Window]:
    """count windows of days, back from end: this week first"""
    span = dt.timedelta(days=days)
    return [Window(end - (k + 1) * span, end - k * span) for k in range(count)]


@dataclass(frozen=True)
class Snapshot:
    """origin/HEAD's commit of the checkout (the git store), and a folder holding the files
    gather reads as that commit has them"""

    store: Path
    commit: str
    folder: Path

    def named(self, text: str) -> str:
        """text with the folder's paths named as git names the commit's files"""
        return text.replace(f"{self.folder}/", f"{self.store}: origin/HEAD:")


_COMMIT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def snapshot(sources: Sources, checkout: Path, folder: Path) -> Snapshot:
    """Copy the direction, the specs, and the config at the checkout's origin/HEAD into folder,
    so neither the checkout's HEAD nor its working tree matters: a shared main copy lags a
    fetch another worktree made (#1876). Exit 2 when origin/HEAD names no commit"""
    git = ["git", "-C", str(checkout)]
    proc = sources.command([*git, "rev-parse", "--verify", "--quiet", "origin/HEAD^{commit}"])
    commit = proc.stdout.strip()
    if proc.returncode != 0 or not _COMMIT.fullmatch(commit):
        why = proc.stderr.strip() or "origin/HEAD names no commit"
        raise fail(
            f"{checkout}: {why}; run `git -C {checkout} fetch origin` and "
            f"`git -C {checkout} remote set-head origin --auto`, then gather again"
        )
    paths = (DIRECTION, DIRECTION_DIR, SPECS_DIR, CONFIG)
    proc = sources.command([*git, "ls-tree", "-r", "-z", "--name-only", "--full-tree", commit, "--", *paths])
    if proc.returncode != 0:
        raise fail(f"git ls-tree in {checkout}: {proc.stderr.strip()}")
    for name in proc.stdout.split("\0"):
        if not name or not (name == CONFIG or name.endswith(".md")):
            continue
        shown = sources.command([*git, "show", f"{commit}:{name}"])
        if shown.returncode != 0:
            raise fail(f"git show {commit}:{name} in {checkout}: {shown.stderr.strip()}")
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(shown.stdout, encoding="utf-8")
    return Snapshot(checkout, commit, folder)


def read_direction(sources: Sources, at: Snapshot) -> dict[str, Any] | None:
    """The direction at origin/HEAD as `shipmill product show --json --local` gives it, None
    without docs/product.md; exit 2 when shipmill refuses the direction. --local: the report
    per goal reads only the repo's own goals, so a component never reads its product home's
    here, and a home it can't read doesn't stop it (spec 071, #1417)"""
    if not (at.folder / DIRECTION).is_file():
        return None
    proc = sources.command([*sources.shipmill, "product", "show", "--json", "--local", "--repo", str(at.folder)])
    if proc.returncode != 0:
        raise fail(
            f"shipmill product show refused {at.store}: origin/HEAD:{DIRECTION}: {at.named(proc.stderr.strip())}; "
            f"run `shipmill product check --ref origin/HEAD --repo {at.store}`"
        )
    direction: dict[str, Any] = json.loads(proc.stdout)
    if not isinstance(direction.get("goals"), list):
        raise fail(f"shipmill product show --json gave no goals list for {at.store}: origin/HEAD")
    return direction


def login_names(author: dict[str, Any] | None) -> set[str]:
    """An author's login as GraphQL and REST spell it, a Bot's with and without "[bot]", lowercase"""
    if not author or not author.get("login"):
        return set()
    name = str(author["login"]).lower()
    return {name, name + "[bot]"} if author.get("__typename") == "Bot" else {name}


def trusted(comment: dict[str, Any], bots: frozenset[str]) -> bool:
    """D-29's rule: an OWNER, MEMBER, or COLLABORATOR, or a --bot login"""
    if str(comment.get("authorAssociation") or "NONE") in TRUSTED:
        return True
    return bool(login_names(comment.get("author")) & {b.lower() for b in bots})


def latest_verdict(comments: list[dict[str, Any]], bots: frozenset[str]) -> dict[str, Any] | None:
    """The newest comment, of those oldest first, a verdict pair opens (spec 160) by a trusted author"""
    for comment in reversed(comments):
        if verdicts.is_verdict(comment["body"]) and trusted(comment, bots):
            return comment
    return None


def names(text: str) -> set[str]:
    """The comma-separated names of a `Serves:` or `serves:` line"""
    return {part.strip() for part in text.split(",") if part.strip()}


def verdict_serves(body: str) -> set[str]:
    """The goal ids a verdict marker's `serves` names (spec 160); the quality bar is no goal it
    names, so only a pull request's plan serves it"""
    found = verdicts.read(body, verdicts.REPO)
    return set() if found is None else {goal.goal for goal in found.serves}


def plan_serves(body: str | None) -> set[str]:
    """What the body's one `## Plan` names in its one `Serves:` line; nothing without one"""
    plans: list[list[str]] = []
    current: list[str] | None = None
    fence: str | None = None
    for line in (body or "").splitlines():
        opened = _FENCE.match(line)
        if fence is not None:
            if opened is not None and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = None
        elif opened is not None:
            fence = opened.group(1)
        else:
            heading = _HEADING.match(line)
            if heading is not None and len(heading.group(1)) <= 2:
                plan = len(heading.group(1)) == 2 and (heading.group(2) or "").strip() == "Plan"
                current = [] if plan else None
                if current is not None:
                    plans.append(current)
                continue
        if current is not None:
            current.append(line)
    if len(plans) != 1:
        return set()
    serves = [m.group(1) for m in (_PLAN_SERVES.match(line) for line in plans[0]) if m]
    if len(serves) != 1:
        return set()
    # #1016: a quality-bar id, alone or in `quality bar (Q-4, Q-6)`, counts as the quality bar
    named = names(_PLAN_QUALITY_IDS.sub(QUALITY_BAR, serves[0]))
    return {QUALITY_BAR if _PLAN_QUALITY.fullmatch(name) else name for name in named}


def spec_goals(checkout: Path, repo: str) -> dict[int, set[str]]:
    """Each build issue a spec lists under `## Issues`, with what its `serves:` line names"""
    found: dict[int, set[str]] = {}
    folder = checkout / SPECS_DIR
    if not folder.is_dir():
        return found
    for path in sorted(folder.glob("*.md")):
        if not _SPEC_NAME.match(path.name):
            continue
        serves: set[str] = set()
        section: str | None = None
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            heading = _SPEC_SERVES.match(line) if section is None else None
            if heading:
                serves = names(heading.group(1))
            item = _SPEC_ISSUE.match(line) if section == "Issues" and serves else None
            if item and (item.group(1) is None or item.group(1).lower() == repo.lower()):
                found.setdefault(int(item.group(2)), set()).update(serves)
    return found


def fetch_issues(sources: Sources, repo: str, since: dt.datetime, bots: frozenset[str]) -> list[dict[str, Any]]:
    """Issues updated since, each with its comments paged back to its latest trusted verdict"""
    owner, _, name = repo.partition("/")
    base: Variables = {"owner": owner, "name": name}
    sizes = {ISSUES: 50, ISSUE_COMMENTS: 100}
    variables: Variables = {**base, "since": since.isoformat().replace("+00:00", "Z")}
    issues = pages(sources.graphql, ISSUES, variables, sizes, ["issues"], "issues updated in the weeks")
    for issue in issues:
        comments = issue["comments"]
        seen: set[str] = set()
        while comments["pageInfo"]["hasPreviousPage"] and latest_verdict(comments["nodes"], bots) is None:
            cursor = comments["pageInfo"]["startCursor"]
            if not cursor or cursor in seen:
                raise fail(f"GitHub reported more comments on #{issue['number']}, but the cursor did not advance")
            seen.add(cursor)
            what = f"the comments of #{issue['number']}"
            page = sized(
                sources.graphql, ISSUE_COMMENTS, {**base, "number": issue["number"], "cursor": cursor}, sizes, what
            )
            older = page["issue"]["comments"]
            comments["nodes"] = older["nodes"] + comments["nodes"]
            comments["pageInfo"] = older["pageInfo"]
    return issues


def fetch_merged(sources: Sources, repo: str, since: dt.datetime) -> list[dict[str, Any]]:
    """Pull requests merged since, newest update first (a merge updates its pull request)"""
    owner, _, name = repo.partition("/")
    sizes = {MERGED: 50}
    found = pages(
        sources.graphql,
        MERGED,
        {"owner": owner, "name": name},
        sizes,
        ["pullRequests"],
        "merged pull requests",
        lambda n: timestamp(n["updatedAt"]) < since,
    )
    return [p for p in found if p["mergedAt"] and timestamp(p["mergedAt"]) > since]


@dataclass
class Served:
    """The work that served each goal id (and `quality bar`) in one week"""

    issues: dict[str, list[int]] = field(default_factory=dict)
    pulls: dict[str, list[int]] = field(default_factory=dict)

    def any(self, name: str) -> bool:
        return bool(self.issues.get(name) or self.pulls.get(name))

    def row(self, name: str) -> dict[str, list[int]]:
        return {"issues": self.issues.get(name, []), "pulls": self.pulls.get(name, [])}

    def counts(self, name: str) -> dict[str, int]:
        return {"issues": len(self.issues.get(name, [])), "pulls": len(self.pulls.get(name, []))}


def served(
    issues: list[dict[str, Any]],
    pulls: list[dict[str, Any]],
    windows: list[Window],
    specs: dict[int, set[str]],
    bots: frozenset[str],
) -> list[Served]:
    """Per week, the issues closed as completed and the pull requests merged under each name
    they serve, numbers ascending"""
    found = [Served() for _ in windows]
    for issue in issues:
        if issue["state"] != "CLOSED" or issue["stateReason"] != "COMPLETED" or not issue["closedAt"]:
            continue
        closed = timestamp(issue["closedAt"])
        verdict = latest_verdict(issue["comments"]["nodes"], bots)
        serves = (verdict_serves(verdict["body"]) if verdict else set()) | specs.get(issue["number"], set())
        for week, window in zip(found, windows, strict=True):
            if closed in window:
                for name in serves:
                    week.issues.setdefault(name, []).append(issue["number"])
    for pull in pulls:
        merged = timestamp(pull["mergedAt"])
        for week, window in zip(found, windows, strict=True):
            if merged in window:
                for name in plan_serves(pull["body"]):
                    week.pulls.setdefault(name, []).append(pull["number"])
    for week in found:
        for numbers in (*week.issues.values(), *week.pulls.values()):
            numbers.sort()
    return found


def off_direction(issues: list[dict[str, Any]], window: Window, bots: frozenset[str]) -> dict[str, Any]:
    """The issues whose latest trusted verdict, posted in the window, postponed them for no
    goal or declined them for a non-goal, and the most-cited non-goal (ties: the lowest id)"""
    postponed: list[int] = []
    wont_fix: list[dict[str, Any]] = []
    for issue in issues:
        verdict = latest_verdict(issue["comments"]["nodes"], bots)
        if verdict is None or timestamp(verdict["createdAt"]) not in window:
            continue
        read = verdicts.read(verdict["body"], verdicts.REPO)
        if read is None:
            continue
        if read.word == "postponed" and not read.serves and DIRECTION in read.revisit:
            postponed.append(issue["number"])
        elif read.word == "won't fix" and read.hits is not None:
            wont_fix.append({"number": issue["number"], "non_goal": read.hits})
    cited: dict[str, int] = {}
    for w in wont_fix:
        cited[w["non_goal"]] = cited.get(w["non_goal"], 0) + 1
    top = min(cited, key=lambda n: (-cited[n], int(n[2:]))) if cited else None
    return {
        "postponed": sorted(postponed),
        "wont_fix": sorted(wont_fix, key=lambda w: w["number"]),
        "top_non_goal": top,
    }


def measure_value(measure: dict[str, Any], report: dict[str, Any]) -> tuple[float | None, str]:
    """The measure's value in its metric's unit for the report's window, and metrics.py's
    text for it (`median 2.4 d`); None and "no data" when metrics.py has none"""
    metric = measure["metric"]
    if metric not in METRIC_MEASURES:
        raise fail(f"a measure names {metric!r}, which retro.py doesn't read; update the skills")
    name, key = METRIC_MEASURES[metric]
    found = [m for m in report["measures"] if m["measure"] == name]
    if len(found) != 1:
        raise fail(f"metrics.py gave {len(found)} {name!r} measures, not one")
    value = found[0]
    if value["unit"] != measure["unit"]:
        raise fail(f"metrics.py gives {name} in {value['unit']}, the measure {measure['text']!r} in {measure['unit']}")
    if value["value"] is None:
        return None, value["text"]
    text = str(value["text"])
    if value["unit"] == "hours":  # "median 1.2 d, p90 3.0 d": the part for this value
        prefix = "p90 " if key == "p90" else "median "
        text = next((part for part in text.split(", ") if part.startswith(prefix)), text)
    return float(value[key]), text


def holds(value: float, comparison: str, target: float) -> bool:
    checks = {"<": value < target, "<=": value <= target, ">": value > target, ">=": value >= target}
    if comparison not in checks:
        raise fail(f"a measure's comparison is <, <=, >, or >=; got {comparison!r}")
    return checks[comparison]


def status(measure: dict[str, Any] | None, report: dict[str, Any]) -> tuple[str, float | None, str | None]:
    """met, not met, no data, or no measure; the value and metrics.py's text for it"""
    if measure is None:
        return NO_MEASURE, None, None
    value, text = measure_value(measure, report)
    if value is None:
        return NO_DATA, None, text
    return (MET if holds(value, measure["comparison"], float(measure["target"])) else NOT_MET), value, text


def stage_value(name: str, key: str, report: dict[str, Any]) -> float | None:
    """A stage's median (key "value") or p90 in hours from metrics.py's JSON; None for no data"""
    found = [m for m in report["measures"] if m["measure"] == name]
    if len(found) != 1:
        raise fail(f"metrics.py gave {len(found)} {name!r} measures, not one")
    if found[0]["unit"] != "hours":
        raise fail(f"metrics.py gives {name} in {found[0]['unit']}, not hours")
    return None if found[0]["value"] is None else float(found[0][key])


def grew_most(metric: str, current: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any] | None:
    """Spec 066: among the lead-time metric's stages, the one whose same statistic grew most in
    hours from the week before; a stage with no data in either week is skipped, a tie goes to the
    earlier stage, and None when no stage can be compared"""
    key = METRIC_MEASURES[metric][1]
    best: dict[str, Any] | None = None
    for name in LEAD_TIME_STAGES[metric]:
        value, before = stage_value(name, key, current), stage_value(name, key, previous)
        if value is None or before is None:
            continue
        change = value - before
        if best is None or change > best["change"]:
            best = {"measure": name, "statistic": STATISTICS[key], "value": value, "previous": before, "change": change}
    return best


def met_streaks(goals: list[dict[str, Any]], report: Callable[[int], dict[str, Any]], limit: int) -> dict[str, int]:
    """Per measured goal, the weeks in a row back from this one it was met, up to limit;
    report(k) is metrics.py's JSON k weeks back, asked only while a goal is still met"""
    streaks = {g["id"]: 0 for g in goals if g.get("measure")}
    going = set(streaks)
    for k in range(limit):
        if not going:
            break
        week = report(k)
        for goal in goals:
            if goal["id"] in going:
                if status(goal["measure"], week)[0] == MET:
                    streaks[goal["id"]] += 1
                else:
                    going.discard(goal["id"])
    return streaks


def first_listed(sources: Sources, at: Snapshot, goal: str) -> dt.datetime | None:
    """When the goal's item line first entered the direction's history at the snapshot's
    commit, by git log"""
    cmd = ["git", "-C", str(at.store), "log", "--reverse", "--format=%cI", "-G", f"^- {goal}: "]
    proc = sources.command([*cmd, at.commit, "--", DIRECTION, DIRECTION_DIR])
    if proc.returncode != 0:
        raise fail(f"git log in {at.store}: {proc.stderr.strip()}")
    lines = proc.stdout.split()
    return timestamp(lines[0]) if lines else None


def goals_report(
    args: argparse.Namespace,
    at: Snapshot,
    sources: Sources,
    direction: dict[str, Any],
    reports: list[dict[str, Any]],
) -> dict[str, Any]:
    """The JSON `goals` key of spec 027; reports holds metrics.py's runs for this week and the
    week before, and gains the earlier weeks it asks for"""
    bots = frozenset(args.bot)
    goals: list[dict[str, Any]] = direction["goals"]
    end = timestamp(reports[0]["end"])
    this_week = Window(timestamp(reports[0]["start"]), end)  # from a UTC midnight to now (spec 112)
    windows = [this_week, *weeks(this_week.start, args.days, max(2, args.stalled_weeks) - 1)]
    with ThreadPoolExecutor(max_workers=1) as side:  # #2256: two paged reads, neither needing the other
        merged = side.submit(fetch_merged, sources, args.repo, windows[-1].start)
        issues = fetch_issues(sources, args.repo, windows[-1].start, bots)
        pulls = merged.result()  # a failed issues read above is raised once this one ends
    work = served(issues, pulls, windows, spec_goals(at.folder, args.repo), bots)

    def report(k: int) -> dict[str, Any]:
        while len(reports) <= k:
            later = Window(timestamp(reports[-1]["start"]), timestamp(reports[-1]["end"]))
            reports.append(sources.metrics(week_before(later, args.days)))
        return reports[k]

    streaks = met_streaks(goals, report, max(2, args.met_weeks))
    listed = {g["id"] for g in goals}
    young = end - dt.timedelta(days=args.days * args.stalled_weeks)
    rows = []
    for goal in goals:
        measure = goal.get("measure")  # a shipmill before spec 027 gives no measure key
        state, value, text = status(measure, reports[0])
        unserved = 0
        while unserved < len(work) and not work[unserved].any(goal["id"]):
            unserved += 1
        stalled = False
        if unserved >= args.stalled_weeks:
            entered = first_listed(sources, at, goal["id"])
            stalled = entered is not None and entered <= young
        row = {
            "id": goal["id"],
            "text": goal["text"],
            "measure": measure,
            "status": state,
            "value": value,
            "value_text": text,
            "met_weeks": streaks.get(goal["id"], 0),
            **work[0].row(goal["id"]),
            "previous": work[1].counts(goal["id"]),
            "stalled": stalled,
            "weeks_unserved": unserved,
        }
        if measure is not None and state == NOT_MET and measure["metric"] in LEAD_TIME_STAGES:
            row["grew_most"] = grew_most(measure["metric"], reports[0], reports[1])
        rows.append(row)
    now, before = off_direction(issues, windows[0], bots), off_direction(issues, windows[1], bots)
    unlinked = []
    owner, _, name = args.repo.partition("/")
    for pull in sorted(pulls, key=lambda p: p["number"]):
        if timestamp(pull["mergedAt"]) not in windows[0] or plan_serves(pull["body"]) & (listed | {QUALITY_BAR}):
            continue
        pull_commits(sources.graphql, {"owner": owner, "name": name}, {PULL_COMMITS: 100}, pull)
        if agent_made(pull):
            unlinked.append({"number": pull["number"], "title": pull["title"], "url": pull["url"]})
    return {
        "direction": True,
        "goals": rows,
        "quality_bar": {**work[0].row(QUALITY_BAR), "previous": work[1].counts(QUALITY_BAR)},
        "off_direction": {
            **now,
            "previous": {
                "postponed": len(before["postponed"]),
                "wont_fix": len(before["wont_fix"]),
                "top_non_goal": before["top_non_goal"],
            },
        },
        "unlinked": unlinked,
    }


def numbered(numbers: list[int]) -> str:
    return " ".join(f"#{n}" for n in numbers) or "none"


def grew_most_text(grew: dict[str, Any] | None) -> str:
    """The goal row's `grew most:` line (spec 066)"""
    if grew is None:
        return "grew most: no stage to compare"
    return f"grew most: {grew['measure']}, {grew['statistic']} {span(grew['previous'])} to {span(grew['value'])}"


def goals_text(goals: dict[str, Any]) -> list[str]:
    if not goals["direction"]:
        return [f"No direction ({DIRECTION}): no per-goal report"]
    lines = [f"Goals ({DIRECTION}):"]
    for g in goals["goals"]:
        before = g["previous"]
        lines.append(f"  {g['id']}: {g['text']}")
        lines.append(
            f"    served: issues {numbered(g['issues'])}, pulls {numbered(g['pulls'])};"
            f" the week before {before['issues']} issues, {before['pulls']} pulls"
        )
        if g["measure"] is None:
            lines.append(f"    measure: {NO_MEASURE}")
        else:
            shown = f" ({g['value_text']})" if g["status"] != NO_DATA else ""
            lines.append(
                f"    measure {g['measure']['text']}: {g['status']}{shown}, met {g['met_weeks']} weeks in a row"
            )
        if "grew_most" in g:
            lines.append(f"    {grew_most_text(g['grew_most'])}")
        if g["stalled"]:
            lines.append(f"    stalled: nothing served it for {g['weeks_unserved']} weeks")
    q = goals["quality_bar"]
    lines.append(
        f"  Quality bar: issues {numbered(q['issues'])}, pulls {numbered(q['pulls'])};"
        f" the week before {q['previous']['issues']} issues, {q['previous']['pulls']} pulls"
    )
    o = goals["off_direction"]
    wont = " ".join(f"#{w['number']} ({w['non_goal']})" for w in o["wont_fix"]) or "none"
    p = o["previous"]
    lines.append(
        f"  Off direction: postponed for no goal {numbered(o['postponed'])}; won't fix {wont};"
        f" most cited {o['top_non_goal'] or 'none'}; the week before {p['postponed']} postponed,"
        f" {p['wont_fix']} won't fix, most cited {p['top_non_goal'] or 'none'}"
    )
    lines.append(f"  Unlinked agent pull requests: {len(goals['unlinked']) or 'none'}")
    lines += [f"    #{u['number']} {u['title']} {u['url']}" for u in goals["unlinked"]]
    return lines


# -- decisions (spec 030) ---------------------------------------------------------------------

# github-issue-triage's decisions.py holds the zone table (ids, defaults, floors) and reads [decisions]
# (the package's shipmill.scripts.decisions since S-148-8, imported: no load from a file)
CONFIG = ".github/shipmill.toml"
ASKED_FOR = "Asked for:"  # a question's line naming an ask the gate holds the pull request on
# A question's option (needs-decision.md, Asking): "1. <option> (recommended): <why>"
OPTION = re.compile(r"^\s*([1-9][0-9]*)\.\s+(.+)$")
RECOMMENDED = " (recommended)"
NUMBER_ALONE = re.compile(r"(?:option\s*)?#?([1-9][0-9]*)")  # "1", "1.", "Option 1", read after plain()
# "1. <text>", "1) <text>", "1: <text>", "Option 1: <text>": the option as listed, read after plain()
NUMBER_AND_TEXT = re.compile(r"(?:option\s*)?#?([1-9][0-9]*)[.):]\s+(.+)")
SESSION_ANSWER = "Answered in the session:"  # the relay's answer line (needs-decision.md)
# The relay grammar (needs-decision.md, Answered in the session; D-93): past the header, the answer
# line may say `own: <text>`, an optional `Basis:` line follows it, and a `Note:` line ends what is read
OWN = "own:"
BASIS = re.compile(r"Basis:\s*(item|round|standing)")
BASIS_START = "basis:"
FORMAT = "format"  # the reason a relay out of its grammar is not counted
WORD = re.compile(r"\w+")  # a word as relay_refusal compares an answer to an option, punctuation left out
# A relay's first line (D-68, D-70), the login bare or in a code span (D-61), the agent marker
# (spec 050), and the relay's `Note:` line (D-93) are question_family's
# An organization's login in @org/team keeps the sign-up grammar: the shapes GitHub serves past it
# (#2926) are users' logins, which model.LOGIN reads (#2934)
LOGIN_PATTERN = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"
AGENT_MARKER = AGENT_LINE
# #2625: a relay's hidden line naming the question it answers, by the question comment's id, as
# `shipmill decision answer` writes it; a comment's id is the end of its url, `#issuecomment-<id>`
ANSWERS_MARK = re.compile(r"<!-- shipmill:answers ([1-9][0-9]*) -->")
COMMENT_URL = re.compile(r"#issuecomment-([1-9][0-9]*)$")
# The --role flags, as triage_state.py takes them (spec 036): only the maintainer's logins are read
MAINTAINER = "maintainer"
ROLE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,44}")
USER = model.PERSON  # a role is filled by people, never an App's bot
TEAM = re.compile(r"@" + LOGIN_PATTERN + r"/[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
COUNTS = ("decided", "vetoes", "asks", "answered", "recommended")
QUESTION_COUNTS = ("asks", "answered", "recommended")
OUTCOMES = ("decided", "vetoed", "reverted", "held")  # what became of a decided item (spec 058)
# The line GitHub's Revert button writes in a revert pull request's body, and its title
REVERTS = re.compile(r"^\s*Reverts (?:([\w.-]+/[\w.-]+))?#([1-9][0-9]*)\s*$")
REVERT_TITLE = 'Revert "{}"'
REOPENINGS = 100  # an issue's reopenings since the windows' start; more is refused, not truncated

THREAD_FIELDS = """
        number updatedAt
        comments(last: 50) {
          pageInfo { hasPreviousPage startCursor }
          nodes { databaseId body createdAt lastEditedAt url authorAssociation author { __typename login } }
        }
"""
ISSUE_THREADS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $since: DateTime!) {
  repository(owner: $owner, name: $name) {
    issues(first: $size, after: $cursor, filterBy: {since: $since}, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {"""
    + THREAD_FIELDS
    + """        timelineItems(itemTypes: [REOPENED_EVENT], since: $since, first: """
    + str(REOPENINGS)
    + """) {
          pageInfo { hasNextPage }
          nodes { ... on ReopenedEvent { createdAt } }
        }
      }
    }
  }
}
"""
)
PULL_THREADS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(first: $size, after: $cursor, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {"""
    + THREAD_FIELDS
    + """        title body mergedAt
      }
    }
  }
}
"""
)
PULL_COMMENTS = """
query($owner: String!, $name: String!, $size: Int!, $cursor: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      comments(last: $size, before: $cursor) {
        pageInfo { hasPreviousPage startCursor }
        nodes { databaseId body createdAt lastEditedAt url authorAssociation author { __typename login } }
      }
    }
  }
}
"""


def decisions_module() -> ModuleType:
    """decisions.py's logic, for the zone table and its reading of [decisions]: the package's
    shipmill.scripts.decisions (S-148-8), loading no file"""
    return importlib.import_module("shipmill.scripts.decisions")


@dataclass(frozen=True)
class Levels:
    """The policy gather judges by: each zone's level and floor, and the veto window"""

    levels: dict[str, str]
    floors: dict[str, str | None]
    veto_hours: int


def read_policy(at: Snapshot) -> Levels:
    """The [decisions] levels of the config at origin/HEAD: levels are read from the default
    branch (D-48); a malformed table exits 2"""
    module = decisions_module()
    try:
        found = module.policy(at.folder / CONFIG)
    except module.LogError as refused:
        raise fail(at.named(str(refused))) from None
    floors = {zone: floor for zone, (_, floor) in module.ZONES.items()}
    return Levels(dict(found.levels), floors, int(found.veto_hours))


def fetch_threads(sources: Sources, repo: str, since: dt.datetime) -> list[dict[str, Any]]:
    """Issues and pull requests updated since, each with its comments paged back past since;
    an issue with its reopenings since then, a pull request with its title, body, and merge
    time (spec 058)"""
    owner, _, name = repo.partition("/")
    base: Variables = {"owner": owner, "name": name}
    sizes = {ISSUE_THREADS: 50, PULL_THREADS: 50, ISSUE_COMMENTS: 100, PULL_COMMENTS: 100}
    issues = pages(
        sources.graphql,
        ISSUE_THREADS,
        {**base, "since": since.isoformat().replace("+00:00", "Z")},
        sizes,
        ["issues"],
        "issues updated in the windows",
    )
    pulls = pages(
        sources.graphql,
        PULL_THREADS,
        base,
        sizes,
        ["pullRequests"],
        "pull requests updated in the windows",
        lambda n: timestamp(n["updatedAt"]) < since,
    )
    threads = []
    for kind, query, key, found in (
        ("issue", ISSUE_COMMENTS, "issue", issues),
        ("pull", PULL_COMMENTS, "pullRequest", pulls),
    ):
        for thread in found:
            if timestamp(thread["updatedAt"]) < since:
                continue
            comments = thread["comments"]
            seen: set[str] = set()
            while comments["pageInfo"]["hasPreviousPage"] and (
                not comments["nodes"] or timestamp(comments["nodes"][0]["createdAt"]) >= since
            ):
                cursor = comments["pageInfo"]["startCursor"]
                if not cursor or cursor in seen:
                    raise fail(f"GitHub reported more comments on #{thread['number']}, but the cursor did not advance")
                seen.add(cursor)
                variables: Variables = {**base, "number": thread["number"], "cursor": cursor}
                page = sized(sources.graphql, query, variables, sizes, f"the comments of #{thread['number']}")
                older = dig(page, [key, "comments"], f"the comments of #{thread['number']}")
                comments["nodes"] = older["nodes"] + comments["nodes"]
                comments["pageInfo"] = older["pageInfo"]
            found_thread: dict[str, Any] = {"kind": kind, "number": thread["number"], "comments": comments["nodes"]}
            if kind == "issue":
                timeline = thread["timelineItems"]
                if timeline["pageInfo"]["hasNextPage"]:
                    raise fail(f"#{thread['number']} was reopened {REOPENINGS}+ times since {since:%Y-%m-%d}")
                found_thread["reopened"] = [timestamp(e["createdAt"]) for e in timeline["nodes"]]
            else:
                found_thread.update(title=thread["title"], body=thread["body"], mergedAt=thread["mergedAt"])
            threads.append(found_thread)
    return threads


def marker(body: str) -> tuple[str, str, bool] | None:
    """The kind of decision marker a comment carries (decided, vetoes, or asks), its zone, and
    whether its needs-decision marker states answer=recommended; None for any other comment"""
    decided = question_family.decided(body)
    if decided is not None:
        return "decided", decided.zone, False
    handled = thread_marks.veto_handled(body)
    if handled is not None:
        return "vetoes", handled, False
    zone = question_family.zone(body)
    if zone is not None:
        return "asks", zone, question_family.stated_answer(body) == "recommended"
    return None


def maintainer_logins(values: list[str]) -> frozenset[str]:
    """The maintainer's logins, lowercased, from --role NAME=FILLER[,FILLER...] flags checked as
    triage_state.py's parse_roles checks them (one per role, maintainer among them); a team is
    no login and names nobody here. Empty without flags; exit 2 naming what is wrong"""
    if not values:
        return frozenset()
    roles: dict[str, list[str]] = {}
    for value in values:
        name, sep, fillers = value.partition("=")
        if not sep or not ROLE_NAME.fullmatch(name):
            raise fail(f"--role wants NAME=FILLER[,FILLER...] with NAME matching {ROLE_NAME.pattern}, got {value!r}")
        if name in roles:
            raise fail(f"--role {name} is given twice")
        if not fillers:
            raise fail(f"--role {name} has no fillers")
        roles[name] = []
        for filler in fillers.split(","):
            if USER.fullmatch(filler):
                roles[name].append(filler.lower())
            elif not TEAM.fullmatch(filler):
                raise fail(f"--role {name}: {filler!r} is neither a GitHub login nor @org/team")
    if MAINTAINER not in roles:
        raise fail(f"--role flags must include {MAINTAINER}=FILLER[,FILLER...]")
    return frozenset(roles[MAINTAINER])


def by_agent(body: str) -> bool:
    return any(AGENT_MARKER.fullmatch(line.strip()) for line in body.splitlines())


@dataclass(frozen=True)
class Relay:
    """A relay's body as the relay grammar reads it (D-93): its answer line past `Answered in the
    session:` and `own:` ("" with none), whether that line is the person's own words (`own:`),
    the `Basis:` it names (recorded only: it changes no zone's outcome), why the relay is not
    counted (FORMAT), None when it is, and the id of the question comment its hidden answers line
    names (#2625), None without one"""

    answer: str
    own: bool
    basis: str | None
    refused: str | None
    answers: str | None = None

    @property
    def option(self) -> str:
        """The answer as takes_recommended reads it: "" for the person's own words or a relay
        not counted, which take no option"""
        return "" if self.own or self.refused else self.answer


def parse_relay(body: str) -> Relay:
    """The legacy relay's reading (D-93), before spec 160 moved a relay onto its `relay` marker:
    no reader calls it, part 4's migration does (spec 160 section 6, S-160-24). Past its
    first line, the header, and leaving out the agent marker, an optional `Answered in the
    session:` line (its rest, when it has one, is the answer line), the answer line (the first
    non-blank line: an option as listed, or `own: <text>`), an optional `Basis: item|round|
    standing` line, then nothing or a line starting `Note:`, after which nothing is read. Any
    other line before `Note:` (a paragraph, an HTML comment, a second `Basis:`), a malformed
    `Basis:`, or an empty `own:` refuses the relay with FORMAT. A header and one line reads as
    before: that line is the answer. The hidden `<!-- shipmill:answers <id> -->` line naming the
    question it answers (#2625) is left out wherever it stands, as the agent marker is, and read
    into answers; lines naming two questions refuse the relay with FORMAT"""
    # spec 160 part 3b-1: past the agent marker's visible line; 3b-2 moves the relay onto its marker
    lines = [line.strip() for line in unsigned(body).strip().splitlines()[1:]]
    lines = [line for line in lines if line and not AGENT_MARKER.fullmatch(line)]
    named = {found.group(1) for found in map(ANSWERS_MARK.fullmatch, lines) if found is not None}
    lines = [line for line in lines if ANSWERS_MARK.fullmatch(line) is None]
    answers = next(iter(named)) if len(named) == 1 else None
    if lines and lines[0].startswith(SESSION_ANSWER):
        lines = [said for said in (lines[0][len(SESSION_ANSWER) :].strip(), *lines[1:]) if said]
    if not lines:
        return Relay("", False, None, FORMAT if len(named) > 1 else None, answers)
    answer, rest = lines[0], lines[1:]
    own = answer.casefold().startswith(OWN)
    if own:
        answer = answer[len(OWN) :].strip()
    basis = None
    if rest and rest[0].casefold().startswith(BASIS_START):
        found = BASIS.fullmatch(rest[0])
        basis = found.group(1) if found else None
        rest = rest[1:] if found else rest
    malformed = (own and not answer) or (bool(rest) and not rest[0].casefold().startswith(NOTE_START))
    return Relay(answer, own, basis, FORMAT if malformed or len(named) > 1 else None, answers)


def bare_words(text: str) -> list[str]:
    """Text's words as plain() reads them, punctuation stripped: `recommendation: more` and
    `recommendation and more` start with the same word (#1261)"""
    return WORD.findall(plain(text))


def option_names(question: str) -> list[list[str]]:
    """The words of each option's name in a question, as bare_words reads them: an option's
    text before ` (recommended)`, or before its first `: ` when it has no mark"""
    names = []
    for line in question.splitlines():
        option = OPTION.match(line)
        if option is None:
            continue
        text = option.group(2)
        name = text.split(RECOMMENDED, 1)[0] if RECOMMENDED in text else text.split(": ", 1)[0]
        names.append(bare_words(name))
    return names


def relay_refusal(question: str, relay: Relay) -> str | None:
    """Why pr_gate.py doesn't count a relay to the question (D-93), or None when it does: its
    own refusal, or an answer line of a number followed by words (`1. <words>`, read as
    takes_recommended reads it) that is no option as listed, its words naming no option's name,
    the start of one, or one followed by more words, word for word with punctuation stripped
    (bare_words); `own:` is never refused here"""
    if relay.refused is not None or relay.own:
        return relay.refused
    listed = NUMBER_AND_TEXT.fullmatch(plain(relay.answer))
    if listed is None:
        return None
    words = bare_words(listed.group(2))
    named = bool(words) and any(words[: len(name)] == name[: len(words)] for name in option_names(question) if name)
    return None if named else FORMAT


def comment_id(comment: dict[str, Any]) -> str | None:
    """The id of a comment as the end of its url names it (`#issuecomment-<id>`, #2625); None
    for a comment read without its url"""
    url = comment.get("url")
    found = COMMENT_URL.search(url) if isinstance(url, str) else None
    return None if found is None else found.group(1)


def relay_of(comment: dict[str, Any], bots: frozenset[str]) -> question_family.Relay | None:
    """The relay marker a comment by a --bot login opens with (spec 160 section 2), None for any
    other comment; a question's relay names no item, so the family's repo reads it"""
    if not login_names(comment.get("author")) & {b.lower() for b in bots}:
        return None
    return question_family.relay(str(comment.get("body") or ""), question_family.REPO)


def relay_refused(comment: dict[str, Any], bots: frozenset[str]) -> str | None:
    """S-160-24: why a --bot login's relay isn't counted (D-93), its marker's refused=, or None
    when it counts or the comment is no relay"""
    found = relay_of(comment, bots)
    return None if found is None else found.refused


def relayed_answer(
    comment: dict[str, Any], bots: frozenset[str], maintainers: Container[str], question: str | None = None
) -> str | None:
    """D-68, D-70, spec 160 section 2: from a comment by a --bot login that opens with a relay
    marker whose by= is a maintainer (the lowercased login in maintainers, asked only for a
    relay: pr_gate.py's reads GitHub then, spec 055), the option it takes, its number (option=),
    or "" for none: the person's own answer (own=yes), a relay not counted (refused=, D-93), or
    one with no option; None for any other comment, and, with question the id of the question
    comment, for a relay whose question= names another comment (#2625): a relay without it, or a
    question whose id wasn't read, reads as before"""
    relay = relay_of(comment, bots)
    if relay is None or relay.by.lower() not in maintainers:
        return None
    if question is not None and relay.question is not None and str(relay.question) != question:
        return None
    return "" if relay.refused is not None or relay.option is None else str(relay.option)


def takes(said: str) -> bool:
    """Spec 160 section 4: whether an answer, as answers_at gives it, takes the question's
    recommended option: `shipmill decision ask` writes the recommended option first (S-055-19), so
    option 1, a relay's option=1 or a reading's `question= option=1`, is the recommended one, any
    other is `other`, and own=yes or a relay not counted ("") takes none. No question's text is
    read"""
    return said == "1"


def readings_of(comments: Sequence[dict[str, Any]], bots: frozenset[str]) -> dict[int, model.Marker]:
    """Spec 160 section 3: the reading bound to each comment of a thread, by its databaseId, from
    the thread's readings comment by a --bot login (or, where shipmill writes as a person, a
    trusted author); a comment read without its databaseId has none. Read over the whole thread,
    before live drops a withdrawn question and what follows it"""
    named = sorted(bots, key=lambda b: (not b.endswith("[bot]"), b))
    nodes = [c for c in comments if type(c.get("databaseId")) is int]
    read = readings.node_each(nodes, item_marks.HOME, named[0] if named else None)
    return {int(node["databaseId"]): reading for node, reading in zip(nodes, read, strict=True) if reading}


def person_answer(comment: dict[str, Any], read: Mapping[int, model.Marker], question: str | None) -> str | None:
    """A person's direct answer to a question (S-055-8) as its reading records it (spec 160 section
    3): its `option=`, "" for its own answer (`own=yes`), None with no reading of an answer, or,
    with question the id of the question comment, one whose `question=` names another comment
    (#2625). A typed reply no reading covers answers nothing"""
    found = comment.get("databaseId")
    reading = read.get(found) if type(found) is int else None
    named = None if reading is None else reading.values.get("question")
    if question is not None and isinstance(named, model.CommentRef) and str(named.id) != question:
        return None
    return readings.option(reading)


def answers_at(
    later: list[dict[str, Any]],
    bots: frozenset[str],
    maintainers: Container[str],
    question: str | None = None,
    *,
    read: Mapping[int, model.Marker],
) -> Iterator[tuple[int, str]]:
    """The answers to a question from the comments after it, oldest first, up to a newer trusted
    question, each with its index in later and its option as relayed_answer gives one: a person's
    reply (an OWNER, MEMBER, or COLLABORATOR, readable, without the needs-decision marker or the
    agent marker, D-62) by the reading bound to it in read (readings_of, person_answer); or a
    maintainer's relay, as relayed_answer reads it. One naming another comment than question (the
    question comment's id, comment_id) is skipped (#2625)"""
    for i, comment in enumerate(later):
        body = comment.get("body") or ""
        if is_question(body) and trusted(comment, bots):
            return
        relayed = relayed_answer(comment, bots, maintainers, question)
        if relayed is not None:
            yield i, relayed
            continue
        logins = login_names(comment.get("author"))
        person = bool(logins) and not logins & {b.lower() for b in bots}
        if person and str(comment.get("authorAssociation") or "NONE") in TRUSTED and not by_agent(body):
            said = person_answer(comment, read, question)
            if said is not None:
                yield i, said


def answer_at(
    later: list[dict[str, Any]],
    bots: frozenset[str],
    maintainers: Container[str],
    question: str | None = None,
    *,
    read: Mapping[int, model.Marker],
) -> tuple[int, str] | None:
    """The first of answers_at, the answer the retro counts (S-030-18); None while there is none"""
    return next(answers_at(later, bots, maintainers, question, read=read), None)


def newest_answer_at(
    later: list[dict[str, Any]],
    bots: frozenset[str],
    maintainers: Container[str],
    question: str | None = None,
    *,
    read: Mapping[int, model.Marker],
) -> tuple[int, str] | None:
    """The newest of answers_at, the answer pr_gate.py's acceptance judges (D-89, S-055-5): a
    later trusted reply replaces an earlier one, a relay naming another comment than question
    replacing nothing (#2625); None while there is none"""
    found = None
    for answer in answers_at(later, bots, maintainers, question, read=read):
        found = answer
    return found


def live(comments: list[dict[str, Any]], bots: frozenset[str]) -> list[dict[str, Any]]:
    """The comments with each withdrawn question left out (D-182, #2737): a trusted comment
    carrying the withdrawn marker (question_family.withdrawn) takes back the newest trusted
    question before it that no other withdrawn marker took back, and that question, what came
    after it, and the marker go, so every reader of the open question skips it alike. A marker
    with no question before it takes back nothing and stays"""
    kept: list[dict[str, Any]] = []
    asked: list[int] = []  # the indexes in kept of the trusted questions still standing
    for comment in comments:
        body = str(comment.get("body") or "")
        if question_family.withdrawn(body) and trusted(comment, bots) and asked:
            del kept[asked.pop() :]
            continue
        if is_question(body) and trusted(comment, bots):
            asked.append(len(kept))
        kept.append(comment)
    return kept


def asked_for(question: str) -> frozenset[str]:
    """The asks a question names on its `Asked for: <ask>` lines (needs-decision.md, Asking)"""
    return frozenset(
        line.strip()[len(ASKED_FOR) :].strip() for line in question.splitlines() if line.strip().startswith(ASKED_FOR)
    )


def repeats(newer: str, older: str) -> bool:
    """Whether the question newer asks again what older asked (D-182, #2737): both name the same
    zone in their needs-decision marker, and either newer names its asks on `Asked for:` lines and
    older names each of them too, or newer names none and both name the same head in it (the
    gate's asks at one head are one set). A question naming no ask on an issue, which names no
    head, is never a repeat, since a zone holds many asks"""
    zone = question_family.zone(newer)
    if zone is None or zone != question_family.zone(older):
        return False
    asks = asked_for(newer)
    if asks:
        return asks <= asked_for(older)
    head = question_family.head(newer)
    return head is not None and head == question_family.head(older)


def answered_before(
    comments: list[dict[str, Any]],
    asked: int,
    bots: frozenset[str],
    maintainers: Container[str],
    *,
    read: Mapping[int, model.Marker],
) -> int | None:
    """For the question at asked in comments (live's), while no answer follows it, the index of the
    newest trusted question before it that it repeats and whose newest answer (newest_answer_at, a
    relay naming another comment skipped) takes that question's recommended option: the answer the
    maintainer already gave to the same ask (D-182, #2737). The look stops at the first question
    it doesn't repeat, so an answer to another ask never stands for it, and at the first repeat
    with an answer, so the maintainer's newest answer to the ask decides. None when an answer follows
    asked, or no such question stands before it; a relay not counted (relay_refused) counts as
    none"""
    if newest_answer_at(comments[asked + 1 :], bots, maintainers, comment_id(comments[asked]), read=read) is not None:
        return None
    newer = str(comments[asked]["body"])
    for i in range(asked - 1, -1, -1):
        older = str(comments[i]["body"])
        if not is_question(older) or not trusted(comments[i], bots):
            continue
        if not repeats(newer, older):
            return None  # another ask stands between: its answer is that question's, not this one's
        later = comments[i + 1 : asked]
        found = newest_answer_at(later, bots, maintainers, comment_id(comments[i]), read=read)
        if found is None:
            continue
        reply = later[found[0]]
        if relay_refused(reply, bots) is not None:
            return None  # its newest answer isn't counted: the ask stands open, not an older answer
        return i if takes(found[1]) else None  # the newest answer to the ask decides
    return None


def plain(text: str) -> str:
    """Text as an answer is compared: no emphasis or code marks, one space, any case, no end stop"""
    return " ".join(text.replace("`", "").replace("*", "").split()).casefold().rstrip(".!").strip()


def takes_recommended(question: str, answer: str) -> bool:
    """Whether an answer takes the question's option marked (recommended) as it stands: its
    number alone ("1", "1.", "Option 1"), its text alone, or both as listed ("1. <text>",
    "1) <text>", "1: <text>", "Option 1: <text>", S-055-19); an answer that narrows or departs
    from it, another option, a number and a text naming different options, or one that can't
    be read, does not"""
    for line in question.splitlines():
        option = OPTION.match(line)
        if option is None or RECOMMENDED not in option.group(2):
            continue
        said = plain(answer)
        number = NUMBER_ALONE.fullmatch(said)
        name = plain(option.group(2).split(RECOMMENDED, 1)[0])
        if number is not None:
            return number.group(1) == option.group(1)
        texts = (name, name + RECOMMENDED)
        listed = NUMBER_AND_TEXT.fullmatch(said)
        both = listed is not None and listed.group(1) == option.group(1) and listed.group(2) in texts
        return bool(name) and (said in texts or both)
    return False


@dataclass(frozen=True)
class Tally:
    """What decision_counts finds: per window, per zone, the markers and questions; the markers
    naming no zone id; per window, the questions with no zone line and every question; and
    this window's questions with no zone line"""

    counts: list[dict[str, dict[str, int]]]
    unknown: list[dict[str, Any]]
    unzoned: list[dict[str, int]]
    every: list[dict[str, int]]
    unzoned_items: list[dict[str, Any]]


def decision_counts(
    threads: list[dict[str, Any]],
    windows: list[Window],
    zones: list[str],
    bots: frozenset[str],
    maintainers: frozenset[str] = frozenset(),
) -> Tally:
    """Per window, per zone, the trusted markers posted in it: decided markers, veto-handled
    markers, zoned needs-decision questions, those answered (the needs-decision marker's
    answer= when it has one, else the first answer after the question, a relay counting only when it names one
    of maintainers), and those answered with the recommended option; and the markers naming no
    zone id, so a mistyped zone shows instead of vanishing. A trusted question whose
    needs-decision marker names no zone is counted apart, read for its answer the same way (spec 058)"""
    counts = [{zone: dict.fromkeys(COUNTS, 0) for zone in zones} for _ in windows]
    unzoned = [dict.fromkeys(QUESTION_COUNTS, 0) for _ in windows]
    every = [dict.fromkeys(QUESTION_COUNTS, 0) for _ in windows]
    unknown: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    for thread in threads:
        read = readings_of(thread["comments"], bots)
        for i, comment in enumerate(thread["comments"]):
            found = marker(comment["body"])
            question = found is None and is_question(comment["body"])
            if (found is None and not question) or not trusted(comment, bots):
                continue
            kind, zone, recommended = found if found is not None else ("asks", None, False)
            stated = question_family.stated_answer(comment["body"])
            answered = kind == "asks" and stated is not None
            if kind == "asks" and stated is None:
                later = thread["comments"][i + 1 :]
                answer = answer_at(later, bots, maintainers, comment_id(comment), read=read)
                answered = answer is not None
                recommended = answer is not None and takes(answer[1])
            posted = timestamp(comment["createdAt"])
            for k, (week, window) in enumerate(zip(counts, windows, strict=True)):
                if posted not in window:
                    continue
                if kind == "asks":
                    every[k]["asks"] += 1
                    every[k]["answered"] += int(answered)
                    every[k]["recommended"] += int(recommended)
                if zone is None:
                    unzoned[k]["asks"] += 1
                    unzoned[k]["answered"] += int(answered)
                    unzoned[k]["recommended"] += int(recommended)
                    if k == 0:
                        items.append({"kind": thread["kind"], "number": thread["number"]})
                    continue
                if zone not in week:
                    unknown.append({"kind": thread["kind"], "number": thread["number"], "zone": zone})
                    continue
                week[zone][kind] += 1
                week[zone]["answered"] += int(answered)
                week[zone]["recommended"] += int(recommended)
    return Tally(
        counts,
        sorted(unknown, key=lambda u: (u["number"], u["zone"])),
        unzoned,
        every,
        sorted(items, key=lambda u: (u["number"], u["kind"])),
    )


def rate(recommended: int, answered: int) -> int | None:
    """The percent of answered questions that took the recommended option, rounded down; None
    with no answered question"""
    return recommended * 100 // answered if answered else None


def reverted(
    thread: dict[str, Any], posted: dt.datetime, until: dt.datetime, merged: list[dict[str, Any]], repo: str
) -> bool:
    """Spec 058: whether the item a decided marker posted at posted sits on was undone by until:
    an issue reopened after it, or a merged pull request that another pull request merged after
    it reverts (a body line `Reverts <owner/repo>#N` or `Reverts #N`, or the title
    `Revert "<its title>"`)"""
    if thread["kind"] == "issue":
        return any(posted < moment <= until for moment in thread["reopened"])
    if not thread["mergedAt"]:
        return False
    for pull in merged:
        if pull["number"] == thread["number"] or not posted < timestamp(pull["mergedAt"]) <= until:
            continue
        if pull["title"] == REVERT_TITLE.format(thread["title"]):
            return True
        for line in (pull["body"] or "").splitlines():
            found = REVERTS.match(line)
            same_repo = found is not None and (found.group(1) is None or found.group(1).lower() == repo.lower())
            if found is not None and same_repo and int(found.group(2)) == thread["number"]:
                return True
    return False


def decided_outcomes(
    threads: list[dict[str, Any]],
    windows: list[Window],
    zones: list[str],
    bots: frozenset[str],
    repo: str,
    revert_days: int,
    end: dt.datetime,
) -> dict[str, dict[str, int]]:
    """Per zone, the trusted decided markers posted in the windows, and what became of each
    item they sit on: vetoed (a trusted veto-handled marker for the zone after it), else
    reverted within revert_days after it, else held once the marker is revert_days old; a
    younger one is counted in none of the three (spec 058)"""
    found = {zone: dict.fromkeys(OUTCOMES, 0) for zone in zones}
    span = dt.timedelta(days=revert_days)
    merged = [t for t in threads if t["kind"] == "pull" and t["mergedAt"]]
    for thread in threads:
        comments = thread["comments"]
        for i, comment in enumerate(comments):
            mark = marker(comment["body"])
            if mark is None or mark[0] != "decided" or mark[1] not in found or not trusted(comment, bots):
                continue
            posted = timestamp(comment["createdAt"])
            if not any(posted in window for window in windows):
                continue
            row = found[mark[1]]
            row["decided"] += 1
            if any(marker(c["body"]) == ("vetoes", mark[1], False) and trusted(c, bots) for c in comments[i + 1 :]):
                row["vetoed"] += 1
            elif reverted(thread, posted, posted + span, merged, repo):
                row["reverted"] += 1
            elif end - posted >= span:
                row["held"] += 1
    return found


def decision_proposals(
    policy: Levels,
    counts: list[dict[str, dict[str, int]]],
    raise_at: int,
    lower_after: int,
    lower_rate: int,
    lower_min: int,
) -> list[dict[str, str]]:
    """A zone at notify with raise_at vetoes or more this window goes up to ask (reverted
    items count for nothing); a zone at ask, above its floor, whose answered questions over the
    last lower_after windows number lower_min or more, at least lower_rate percent of them
    answered with the recommended option, goes down to notify (spec 058)"""
    found = []
    for zone, level in policy.levels.items():
        now = counts[0][zone]
        answered = sum(week[zone]["answered"] for week in counts[:lower_after])
        recommended = sum(week[zone]["recommended"] for week in counts[:lower_after])
        floor = policy.floors[zone]
        above_floor = floor is None or floor in ("act", "notify")
        if level == "notify" and now["vetoes"] >= raise_at:
            why = f"{now['vetoes']} vetoes this window, at least {raise_at}"
            found.append(proposal(zone, "notify", "ask", why))
        elif level == "ask" and above_floor and answered >= lower_min and recommended * 100 >= lower_rate * answered:
            why = (
                f"{recommended} of {answered} answered questions ({rate(recommended, answered)}%) over {lower_after}"
                f" windows took the recommended option, at least {lower_rate}% of at least {lower_min}"
            )
            found.append(proposal(zone, "ask", "notify", why))
    return found


def proposal(zone: str, before: str, after: str, why: str) -> dict[str, str]:
    title = f"Decision policy: {zone} from {before} to {after}"
    return {"zone": zone, "from": before, "to": after, "title": title, "why": why}


def decisions_report(
    args: argparse.Namespace, sources: Sources, policy: Levels, end: dt.datetime, maintainers: frozenset[str]
) -> dict[str, Any]:
    """The JSON `decisions` key of spec 030: per zone this window's counts, the questions over
    --lower-after windows with their rate, and what became of the decided items (spec 058);
    the questions with no zone line and every question; and the proposed level changes"""
    windows = weeks(end, args.days, max(1, args.lower_after))
    threads = fetch_threads(sources, args.repo, windows[-1].start)
    zones = list(policy.levels)
    bots = frozenset(args.bot)
    tally = decision_counts(threads, windows, zones, bots, maintainers)
    counts = tally.counts
    outcomes = decided_outcomes(threads, windows, zones, bots, args.repo, args.revert_days, end)
    rows = []
    for zone in zones:
        over = {key: sum(week[zone][key] for week in counts) for key in QUESTION_COUNTS}
        rows.append(
            {
                "zone": zone,
                "level": policy.levels[zone],
                "floor": policy.floors[zone],
                **counts[0][zone],
                **{f"{key}_over_windows": value for key, value in over.items()},
                "rate_over_windows": rate(over["recommended"], over["answered"]),
                **{f"{key}_over_windows": value for key, value in outcomes[zone].items()},
            }
        )
    return {
        "veto_hours": policy.veto_hours,
        "windows": len(windows),
        "zones": rows,
        "unzoned": {**questions(tally.unzoned), "items": tally.unzoned_items},
        "all": questions(tally.every),
        "proposals": decision_proposals(
            policy, counts, args.raise_at, args.lower_after, args.lower_rate, args.lower_min
        ),
        "unknown_zones": tally.unknown,
    }


def questions(per_window: list[dict[str, int]]) -> dict[str, int | None]:
    """This window's asks, answered, and recommended, the same over the windows, and the rate"""
    over = {key: sum(week[key] for week in per_window) for key in QUESTION_COUNTS}
    return {
        **per_window[0],
        **{f"{key}_over_windows": value for key, value in over.items()},
        "rate_over_windows": rate(over["recommended"], over["answered"]),
    }


def rate_text(value: int | None) -> str:
    return "no answered question" if value is None else f"rate {value}%"


def decisions_text(decisions: dict[str, Any]) -> list[str]:
    lines = [f"Decisions (veto window {decisions['veto_hours']} h; questions over {decisions['windows']} windows):"]
    for z in decisions["zones"]:
        lines.append(
            f"  {z['zone']} ({z['level']}): decided {z['decided']}, vetoes {z['vetoes']},"
            f" asks {z['asks']} ({z['recommended']} recommended);"
            f" over the windows {z['asks_over_windows']} asks ({z['recommended_over_windows']} recommended),"
            f" {z['answered_over_windows']} answered, {rate_text(z['rate_over_windows'])};"
            f" decided {z['decided_over_windows']} over the windows: {z['vetoed_over_windows']} vetoed,"
            f" {z['reverted_over_windows']} reverted, {z['held_over_windows']} held"
        )
    unzoned, every = decisions["unzoned"], decisions["all"]
    listed = ", ".join(f"#{item['number']}" for item in unzoned["items"]) or "none"
    lines.append(
        f"  no zone line: asks {unzoned['asks']} ({unzoned['answered']} answered,"
        f" {unzoned['recommended']} recommended): {listed}"
    )
    lines.append(
        f"  every question over the windows: asks {every['asks_over_windows']}"
        f" ({every['answered_over_windows']} answered, {every['recommended_over_windows']} recommended),"
        f" {rate_text(every['rate_over_windows'])}"
    )
    for u in decisions["unknown_zones"]:
        lines.append(f"  a marker on #{u['number']} names no zone id: {u['zone']}")
    lines.append(f"  Proposals: {len(decisions['proposals']) or 'none'}")
    lines += [f"    {p['title']} ({p['why']})" for p in decisions["proposals"]]
    return lines


# -- review records (spec 075) ----------------------------------------------------------------

REVIEW_FIELDS = "pageInfo { hasPreviousPage startCursor } nodes { state body submittedAt author { __typename login } }"
REVIEW_PULLS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(first: $size, after: $cursor, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number updatedAt reviews(last: 50) { """
    + REVIEW_FIELDS
    + """ } }
    }
  }
}
"""
)
PULL_REVIEWS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) { reviews(last: $size, before: $cursor) { """
    + REVIEW_FIELDS
    + """ } }
  }
}
"""
)


def fetch_reviews(sources: Sources, repo: str, since: dt.datetime) -> dict[int, list[dict[str, Any]]]:
    """Each pull request updated since (a review updates its pull request), with its reviews,
    oldest first, paged back past since: one query pages the pull requests, and a pull request
    with more reviews than its page reads the older ones alone"""
    owner, _, name = repo.partition("/")
    base: Variables = {"owner": owner, "name": name}
    sizes = {REVIEW_PULLS: 50, PULL_REVIEWS: 100}
    pulls = pages(
        sources.graphql,
        REVIEW_PULLS,
        base,
        sizes,
        ["pullRequests"],
        "pull requests updated in the window",
        lambda n: timestamp(n["updatedAt"]) < since,
    )
    found: dict[int, list[dict[str, Any]]] = {}
    for pull in pulls:
        if timestamp(pull["updatedAt"]) < since:
            continue
        number = int(pull["number"])
        reviews = pull["reviews"]
        nodes = list(reviews["nodes"])
        seen: set[str] = set()
        while reviews["pageInfo"]["hasPreviousPage"] and (
            not nodes or not nodes[0].get("submittedAt") or timestamp(nodes[0]["submittedAt"]) >= since
        ):
            what = f"the reviews of #{number}"
            cursor = advance(reviews["pageInfo"]["startCursor"], seen, what)
            page = sized(sources.graphql, PULL_REVIEWS, {**base, "number": number, "cursor": cursor}, sizes, what)
            reviews = dig(page, ["pullRequest", "reviews"], what)
            nodes = list(reviews["nodes"]) + nodes
        found[number] = nodes
    return found


def findings_counts(body: str) -> tuple[int, int, int] | None:
    """The confirmed, rejected, and minor counts of a record's `findings` pair among its opening
    pairs, as pr_gate.py reads it (spec 160 D16), or None for a record without one"""
    record = review_marks.read(body)
    found = None if record is None else record.findings
    return None if found is None else (found.confirmed, found.rejected, found.minor)


def reviews_report(
    pulls: dict[int, list[dict[str, Any]]], bots: frozenset[str], start: dt.datetime, end: dt.datetime
) -> dict[str, Any]:
    """S-075-8: the --bot logins' review records submitted in the window: refusals verified by a
    second look (a findings line) or not, merges that overturned a refusal (a findings line), and
    the findings' totals; anyone else's review, or one outside the window, counts for nothing"""
    verified = unverified = overturned = 0
    unverified_pulls: set[int] = set()
    totals = [0, 0, 0]
    for number, reviews in pulls.items():
        for review in reviews:
            submitted = review.get("submittedAt")
            if review.get("state") == "PENDING" or not submitted or not start <= timestamp(submitted) <= end:
                continue
            body = str(review.get("body") or "")
            mark = review_marks.verdict(body)
            if not bot_login(review, bots) or mark is None:
                continue
            counts = findings_counts(body)
            if counts is not None:
                totals = [total + count for total, count in zip(totals, counts, strict=True)]
            if mark == "refuse" and counts is None:
                unverified += 1
                unverified_pulls.add(number)
            elif mark == "refuse":
                verified += 1
            elif counts is not None:
                overturned += 1
    confirmed, rejected, minor = totals
    every = confirmed + rejected + minor
    return {
        "refused": verified + unverified,
        "verified": verified,
        "unverified": unverified,
        "unverified_pulls": sorted(unverified_pulls),
        "overturned": overturned,
        "confirmed": confirmed,
        "rejected": rejected,
        "minor": minor,
        "first_reviewer_wrong": rejected * 100 // every if every else NO_DATA,
    }


def reviews_text(reviews: dict[str, Any]) -> list[str]:
    listed = ", ".join(f"#{n}" for n in reviews["unverified_pulls"])
    wrong = reviews["first_reviewer_wrong"]
    return [
        f"Review records: {reviews['refused']} refusals, {reviews['verified']} verified, "
        f"{reviews['unverified']} unverified{f' ({listed})' if listed else ''}; {reviews['overturned']} overturned",
        f"  findings: {reviews['confirmed']} confirmed, {reviews['rejected']} rejected, {reviews['minor']} minor; "
        f"first reviewer wrong: {wrong if wrong == NO_DATA else f'{wrong}%'}",
    ]


# -- findings (spec 077) ----------------------------------------------------------------------

PROPOSAL_LABEL = "rule-proposal"
SHIPMILL_LINE = re.compile(r"^\s*<!-- shipmill:[^>]*-->\s*$")  # a marker line, left out of an item's text
CITED = re.compile(r"(?<![\w-])([DINQ]-[1-9][0-9]*)(?![\w-])")
TEXT_LIMIT = 600
FINDINGS_DAYS = 28
DECLINED = frozenset({"not_planned", "duplicate"})  # GitHub files "duplicate" under not planned


@dataclass(frozen=True)
class Finding:
    """One thing a review raised: its kind (record, review, comment, refusal), author, the head it
    was raised on (None when GitHub no longer holds that commit), a comment's path and line, the
    rule ids it cites, its text, and when"""

    kind: str
    author: str
    head: str | None
    path: str | None
    line: int | None
    cites: list[str]
    text: str
    at: str


def rest_author(record: dict[str, Any]) -> dict[str, Any]:
    """A REST record's author and association as trusted() reads a GraphQL comment's: an App's
    login without its "[bot]" suffix, typed Bot; no author when the login can't be read"""
    user = record.get("user") or {}
    login = str(user.get("login") or "")
    bot = user.get("type") == "Bot"
    author = {"__typename": "Bot" if bot else "User", "login": login.removesuffix("[bot]") if bot else login}
    return {"author": author if login else None, "authorAssociation": record.get("author_association")}


def bot_login(node: dict[str, Any], bots: frozenset[str]) -> bool:
    """A GraphQL review or comment by a --bot login"""
    return bool(login_names(node.get("author")) & {b.lower() for b in bots})


def persons(node: dict[str, Any], bots: frozenset[str]) -> bool:
    """A GraphQL review or comment written by an OWNER, MEMBER, or COLLABORATOR who is no --bot
    login, without the agent marker (D-62); anyone else's is left out whole (D-16)"""
    return (
        bool((node.get("author") or {}).get("login"))
        and str(node.get("authorAssociation") or "NONE") in TRUSTED
        and not bot_login(node, bots)
        and not by_agent(str(node.get("body") or ""))
    )


def rest_login(author: dict[str, Any]) -> str:
    """A GraphQL author's login as REST spells it, an App's with its "[bot]" suffix"""
    login = str(author["login"])
    return login + "[bot]" if author.get("__typename") == "Bot" else login


def cleaned(body: str | None) -> str:
    """A body without shipmill's marker lines, stripped"""
    return "\n".join(line for line in (body or "").splitlines() if not SHIPMILL_LINE.match(line)).strip()


def cut(text: str) -> str:
    return text if len(text) <= TEXT_LIMIT else text[:TEXT_LIMIT] + "…"


def cited(text: str) -> list[str]:
    """The I-n, N-n, Q-n, and D-n ids a text cites, in the order they first appear"""
    return list(dict.fromkeys(CITED.findall(text)))


def oid(commit: dict[str, Any] | None) -> str | None:
    """A review's or review comment's commit; GraphQL gives None for one force-pushed away and
    no longer held, as REST gives a null commit_id"""
    return None if commit is None else str(commit["oid"])


def raised(
    kind: str, node: dict[str, Any], head: str | None, at: str, path: str | None = None, line: Any = None
) -> Finding:
    text = cleaned(node.get("body"))
    login = rest_login(node["author"])
    return Finding(kind, login, head, path, None if line is None else int(line), cited(text), cut(text), at)


def api_list(repo: str, path: str, query: str = "") -> list[str]:
    """A `gh api` read of every page of a REST list, one record per line"""
    return ["api", "--paginate", f"repos/{repo}/{path}?{query}per_page=100", "--jq", ".[]"]


def findings_graphql(
    query: str,
    variables: Variables,
    run: Callable[[list[str]], Any] = run_command,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """One `gh api graphql` call, waiting out GitHub's secondary limit; a response GitHub
    rejected for its resource limits is handed back for a smaller page, any other failure exits
    2 naming the fix"""
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        # -F sends an int as a number; -f keeps a string a string (a cursor, a numeric repo name)
        cmd += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    proc = patient(lambda: run(cmd), sleep)
    if proc.returncode != 0:
        try:
            rejected = json.loads(proc.stdout)
        except ValueError:
            rejected = None
        if isinstance(rejected, dict) and resource_limited(rejected):
            return rejected
        raise fail(f"gh api graphql: {proc.stderr.strip()}{GH_FIX}")
    response: dict[str, Any] = json.loads(proc.stdout)
    return response


# A pull request's reviews, review threads with their comments, and conversation, read for
# FINDINGS_BATCH pull requests per query; a connection longer than its page is paged on alone.
# At 50 pull requests and 50 per page the query asks for about 132,500 nodes, inside GitHub's
# 500,000, and `sized` halves the page while GitHub rejects it for its resource limits
FINDINGS_BATCH = 50
FINDINGS_PAGE = 50
FINDINGS_MORE = 100  # the page of a connection paged on alone
PAGE = "pageInfo { hasNextPage endCursor }"
AUTHOR = "authorAssociation author { __typename login }"
REVIEW = f"state body submittedAt commit {{ oid }} {AUTHOR}"
REVIEW_COMMENT = f"fullDatabaseId state body createdAt path line originalLine originalCommit {{ oid }} {AUTHOR}"
TALK = f"body createdAt {AUTHOR}"
THREAD_COMMENTS = f"comments(first: $size) {{ {PAGE} nodes {{ {REVIEW_COMMENT} }} }}"
THREADS = f"{PAGE} edges {{ cursor node {{ id {THREAD_COMMENTS} }} }}"
PULL_ITEMS = f"""
fragment items on PullRequest {{
  reviews(first: $size) {{ {PAGE} nodes {{ {REVIEW} }} }}
  reviewThreads(first: $size) {{ {THREADS} }}
  comments(first: $size) {{ {PAGE} nodes {{ {TALK} }} }}
}}
"""
ONE_PULL = """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      %s
    }
  }
}
"""
MORE_REVIEWS = ONE_PULL % f"reviews(first: $size, after: $cursor) {{ {PAGE} nodes {{ {REVIEW} }} }}"
MORE_TALK = ONE_PULL % f"comments(first: $size, after: $cursor) {{ {PAGE} nodes {{ {TALK} }} }}"
MORE_THREADS = ONE_PULL % f"reviewThreads(first: $size, after: $cursor) {{ {THREADS} }}"
# One thread, addressed by the cursor of the thread before it ($thread left out for the first)
MORE_THREAD_COMMENTS = (
    ONE_PULL.replace("$cursor: String)", "$cursor: String, $thread: String)")
    % f"reviewThreads(first: 1, after: $thread) {{ nodes {{ id comments(first: $size, after: $cursor)"
    f" {{ {PAGE} nodes {{ {REVIEW_COMMENT} }} }} }} }}"
)


def batch_query(count: int) -> str:
    """The query for count pull requests, numbers $p0 to $p<count-1>, each under its alias"""
    numbers = "".join(f", $p{i}: Int!" for i in range(count))
    pulls = "".join(f"    p{i}: pullRequest(number: $p{i}) {{ ...items }}\n" for i in range(count))
    head = f"query($owner: String!, $name: String!, $size: Int!{numbers}) {{\n"
    return f"{head}  repository(owner: $owner, name: $name) {{\n{pulls}  }}\n}}\n{PULL_ITEMS}"


@dataclass(frozen=True)
class PullItems:
    """What a pull request's findings are read from, as GraphQL nodes: its reviews, its review
    comments in the order REST lists them, and its conversation"""

    reviews: list[dict[str, Any]]
    comments: list[dict[str, Any]]
    talk: list[dict[str, Any]]


def paged_on(
    run: Runner, base: Variables, sizes: dict[str, int], connection: dict[str, Any], query: str, key: str, what: str
) -> list[dict[str, Any]]:
    """A connection's nodes, with the pages after the first read by query, which reads key"""
    nodes = list(connection["nodes"])
    if connection["pageInfo"]["hasNextPage"]:
        cursor = advance(connection["pageInfo"]["endCursor"], set(), what)
        nodes += pages(run, query, {**base, "cursor": cursor}, sizes, ["pullRequest", key], what)
    return nodes


def thread_comments(
    run: Runner, base: Variables, sizes: dict[str, int], thread: dict[str, Any], before: str | None, what: str
) -> list[dict[str, Any]]:
    """A review thread's comments, every page; before is the cursor of the thread before it"""
    connection = thread["comments"]
    nodes = list(connection["nodes"])
    seen: set[str] = set()
    while connection["pageInfo"]["hasNextPage"]:
        variables: Variables = {**base, "cursor": advance(connection["pageInfo"]["endCursor"], seen, what)}
        if before is not None:
            variables["thread"] = before
        found = dig(sized(run, MORE_THREAD_COMMENTS, variables, sizes, what), ["pullRequest", "reviewThreads"], what)
        if [t["id"] for t in found["nodes"]] != [thread["id"]]:
            raise fail(f"{what} changed while they were read; run findings again")
        connection = found["nodes"][0]["comments"]
        nodes += connection["nodes"]
    return nodes


def review_comments(
    run: Runner, base: Variables, sizes: dict[str, int], threads: dict[str, Any], what: str
) -> list[dict[str, Any]]:
    """Every comment of every review thread, every page of both"""
    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    before: str | None = None  # the cursor the page was read after
    while True:
        for edge in threads["edges"]:
            nodes += thread_comments(run, base, sizes, edge["node"], before, what)
            before = edge["cursor"]
        if not threads["pageInfo"]["hasNextPage"]:
            return nodes
        before = advance(threads["pageInfo"]["endCursor"], seen, what)
        variables: Variables = {**base, "cursor": before}
        threads = dig(sized(run, MORE_THREADS, variables, sizes, what), ["pullRequest", "reviewThreads"], what)


def read_items(run: Runner, repo: str, pulls: list[dict[str, Any]]) -> dict[int, PullItems]:
    """Each pull request's items, FINDINGS_BATCH pull requests per query; an unmerged one's
    conversation alone, as only its refusal is read from it"""
    owner, _, name = repo.partition("/")
    sizes = {MORE_REVIEWS: FINDINGS_MORE, MORE_TALK: FINDINGS_MORE, MORE_THREADS: FINDINGS_MORE}
    sizes[MORE_THREAD_COMMENTS] = FINDINGS_MORE
    found: dict[int, PullItems] = {}
    for start in range(0, len(pulls), FINDINGS_BATCH):
        batch = pulls[start : start + FINDINGS_BATCH]
        query = batch_query(len(batch))
        sizes.setdefault(query, FINDINGS_PAGE)
        variables: Variables = {"owner": owner, "name": name}
        variables.update({f"p{i}": int(p["number"]) for i, p in enumerate(batch)})
        what = f"the reviews and comments of {len(batch)} pull requests"
        data = sized(run, query, variables, sizes, what)
        for i, pull in enumerate(batch):
            number = int(pull["number"])
            base: Variables = {"owner": owner, "name": name, "number": number}
            items = dig(data, [f"p{i}"], f"#{number}")
            comments = review_comments(run, base, sizes, items["reviewThreads"], f"the review threads of #{number}")
            talk = []
            if pull["mergedAt"] is None:
                talk = paged_on(
                    run, base, sizes, items["comments"], MORE_TALK, "comments", f"the comments of #{number}"
                )
            found[number] = PullItems(
                paged_on(run, base, sizes, items["reviews"], MORE_REVIEWS, "reviews", f"the reviews of #{number}"),
                sorted(comments, key=lambda c: int(c["fullDatabaseId"])),  # REST's order, by id
                talk,
            )
    return found


def pull_findings(pull: dict[str, Any], items: PullItems, bots: frozenset[str]) -> list[Finding]:
    """A closed pull request's items, oldest first"""
    found: list[Finding] = []
    for review in items.reviews:
        if review.get("state") == "PENDING":  # the reader's own unsubmitted review
            continue
        head, at = oid(review.get("commit")), str(review["submittedAt"])
        if bot_login(review, bots) and review_marks.verdict(str(review.get("body") or "")) is not None:
            # its report, past the record's pairs, whose visible lines say the verdict already
            report = {**review, "body": unsigned(marker_text.past_opening(str(review.get("body") or "")))}
            found.append(raised("record", report, head, at))
        elif review["state"] == "CHANGES_REQUESTED" and persons(review, bots):
            found.append(raised("review", review, head, at))
    for comment in items.comments:
        if comment.get("state") != "PENDING" and persons(comment, bots):
            line = comment.get("originalLine")
            line = comment.get("line") if line is None else line
            head = oid(comment.get("originalCommit"))
            found.append(raised("comment", comment, head, str(comment["createdAt"]), str(comment["path"]), line))
    if pull["mergedAt"] is None:
        closed = timestamp(pull["closedAt"])
        before = [
            c
            for c in items.talk
            if timestamp(c["createdAt"]) <= closed and (c.get("author") or {}).get("login") and trusted(c, bots)
        ]
        if before:
            last = max(before, key=lambda c: timestamp(c["createdAt"]))
            found.append(raised("refusal", last, str(pull["headRefOid"]), str(last["createdAt"])))
    return sorted(found, key=lambda f: timestamp(f.at))


def proposal_state(issue: dict[str, Any]) -> str:
    if issue["state"] == "open":
        return "open"
    return "declined" if issue.get("state_reason") in DECLINED else "accepted"


def labelled_proposals(
    read: Callable[[list[str]], Any], repo: str, bots: frozenset[str]
) -> list[tuple[dict[str, Any], frozenset[str]]]:
    """Every rule-proposal issue, in any state and of any age, whose body opens with the
    `rule-proposal` pair (`pool_marks.rule_proposal`) and whose author is a --bot login or an
    OWNER, MEMBER, or COLLABORATOR, newest first, each with its labels' names"""
    found = []
    for issue in read(api_list(repo, "issues", f"labels={PROPOSAL_LABEL}&state=all&")):
        if "pull_request" in issue or not issue.get("user") or not trusted(rest_author(issue), bots):
            continue
        mark = pool_marks.rule_proposal(str(issue.get("body") or ""))
        if mark is None:  # a proposal in a legacy spelling is unread, so one may be filed again (D3)
            continue
        entry = {
            "number": int(issue["number"]),
            "title": str(issue["title"]),
            "url": str(issue.get("html_url") or ""),
            "pulls": list(mark.pulls),
            "place": mark.place,
            "state": proposal_state(issue),
        }
        found.append((entry, frozenset(str(label["name"]) for label in issue.get("labels", []))))
    return sorted(found, key=lambda p: -p[0]["number"])


def rule_proposals(read: Callable[[list[str]], Any], repo: str, bots: frozenset[str]) -> list[dict[str, Any]]:
    """The Proposed list: every rule-proposal issue labelled_proposals reads, newest first"""
    return [entry for entry, _ in labelled_proposals(read, repo, bots)]


def findings(
    args: argparse.Namespace, read: Callable[[list[str]], Any], now: dt.datetime, graphql: Runner = findings_graphql
) -> int:
    """The review findings on the pull requests closed in the --days to now, and the proposals
    made so far; everything is read before anything is printed"""
    bots = frozenset(args.bot)
    start = now - dt.timedelta(days=args.days)
    fields = "number,title,url,mergedAt,closedAt,headRefOid"
    search = f"closed:>={start:%Y-%m-%d}"
    cmd = ["pr", "list", "-R", args.repo, "--state", "closed", "--search", search, "-L", str(PR_LIMIT)]
    pulls = read([*cmd, "--json", fields])
    if len(pulls) >= PR_LIMIT:
        raise fail(f"{args.repo} closed {PR_LIMIT}+ pull requests since {start:%Y-%m-%d}; use a shorter --days")
    closed = [p for p in pulls if p["closedAt"] is not None and start <= timestamp(p["closedAt"]) <= now]
    closed.sort(key=lambda p: (timestamp(p["closedAt"]), p["number"]), reverse=True)
    read_from = read_items(graphql, args.repo, closed)
    listed = []
    counter = 0
    for pull in closed:
        items = []
        for item in pull_findings(pull, read_from[int(pull["number"])], bots):
            counter += 1
            items.append({"id": f"F-{counter}", **asdict(item)})
        if items:
            listed.append(
                {
                    "number": pull["number"],
                    "title": pull["title"],
                    "url": pull["url"],
                    "merged": pull["mergedAt"] is not None,
                    "closed_at": pull["closedAt"],
                    "head": pull["headRefOid"],
                    "items": items,
                }
            )
    proposals = rule_proposals(read, args.repo, bots)
    window = {"start": iso_z(start), "end": iso_z(now), "days": args.days}
    if args.json:
        print(json.dumps({"window": window, "findings": listed, "proposed": proposals}, indent=2, sort_keys=True))
        return 0
    print("\n".join(findings_text(args.repo, args.days, now, listed, proposals)))
    return 0


def iso_z(moment: dt.datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def findings_text(
    repo: str, days: int, now: dt.datetime, listed: list[dict[str, Any]], proposals: list[dict[str, Any]]
) -> list[str]:
    lines = [f"{repo}: review findings on the pull requests closed in the {days} days to {now:%Y-%m-%d %H:%M} UTC"]
    if not listed:
        lines.append("  none")
    for pull in listed:
        how = "merged" if pull["merged"] else "closed without a merge"
        lines.append(f"#{pull['number']} {pull['title']} ({how} {pull['closed_at']}) {pull['url']}")
        for item in pull["items"]:
            where = f" {item['path']}" if item["path"] else ""
            where += f":{item['line']}" if item["path"] and item["line"] is not None else ""
            ids = f"; cites {', '.join(item['cites'])}" if item["cites"] else ""
            head = item["head"] or "a commit GitHub no longer holds"
            lines.append(f"  {item['id']} {item['kind']} by {item['author']} at {head}{where}{ids}")
            lines += [f"      {line}" if line else "" for line in item["text"].splitlines()]
    lines.append(f"Proposed: {len(proposals) or 'none'}")
    for p in proposals:
        pulls = ", ".join(f"#{n}" for n in p["pulls"])
        lines.append(f"  #{p['number']} {p['state']}: {p['title']} (place {p['place']}; pulls {pulls}) {p['url']}")
    return lines


# -- dedupe ---------------------------------------------------------------------------------


def normal(title: str) -> str:
    """A title without case, punctuation, or extra spacing"""
    return " ".join(re.sub(r"[\W_]+", " ", title.casefold()).split())


def dedupe(
    titles: list[str], issues: list[dict[str, Any]], closed: list[dict[str, Any]] | None = None
) -> list[Verdict]:
    """Each proposed title: the open issue whose title matches it; else the newest closed issue
    closed as not planned whose title matches it, declined (D-10); else none"""
    open_titles = {normal(i["title"]): i for i in sorted(issues, key=lambda i: int(i["number"]))}
    not_planned = [i for i in closed or [] if i["stateReason"] == "NOT_PLANNED"]
    declined_titles = {normal(i["title"]): i for i in sorted(not_planned, key=lambda i: int(i["number"]))}
    verdicts = []
    proposed: dict[str, str] = {}
    for title in titles:
        key = normal(title)
        if not key:
            raise fail(f"an empty proposal title: {title!r}")
        if key in proposed:  # both would read NEW and open twice
            raise fail(f"two proposals share a title: {proposed[key]!r} and {title!r}")
        proposed[key] = title
        match = open_titles.get(key)
        declined = declined_titles.get(key)
        if match:
            verdicts.append(Verdict(title, int(match["number"]), match["title"]))
        elif declined:
            verdicts.append(Verdict(title, None, "", int(declined["number"])))
        else:
            verdicts.append(Verdict(title, None, ""))
    return verdicts


def closed_matching(repo: str, title: str, run: Callable[[list[str]], Any]) -> list[dict[str, Any]]:
    """The closed issues whose titles hold every word of the title; dedupe keeps the exact ones"""
    query = f"in:title {normal(title)}"
    cmd = ["issue", "list", "-R", repo, "--state", "closed", "--search", query, "-L", str(ISSUE_LIMIT)]
    found: list[dict[str, Any]] = json.loads(gh_output([*cmd, "--json", "number,title,stateReason"], run=run))
    if len(found) >= ISSUE_LIMIT:
        raise fail(f"{repo} has {ISSUE_LIMIT}+ closed issues for the search {query!r}")
    return found


def dedupe_command(args: argparse.Namespace, run: Callable[[list[str]], Any] = run_command) -> int:
    cmd = ["issue", "list", "-R", args.repo, "--state", "open", "-L", str(ISSUE_LIMIT), "--json", "number,title"]
    issues = json.loads(gh_output(cmd, run=run))
    if len(issues) >= ISSUE_LIMIT:
        raise fail(f"{args.repo} has {ISSUE_LIMIT}+ open issues")
    closed = [
        found
        for v in dedupe(args.title, issues)  # refuses an empty or repeated title before any search
        if v.duplicate is None
        for found in closed_matching(args.repo, v.title, run)
    ]
    verdicts = dedupe(args.title, issues, closed)
    for v in verdicts:
        if args.json:
            print(json.dumps(asdict(v), sort_keys=True))
        elif v.duplicate is not None:
            print(f"DUPLICATE  {v.title} (open as #{v.duplicate}: {v.existing})")
        elif v.declined is not None:
            print(f"DECLINED   {v.title} (closed as not planned as #{v.declined})")
        else:
            print(f"NEW        {v.title}")
    return 1 if any(v.duplicate is not None or v.declined is not None for v in verdicts) else 0


# -- proposal (spec 077) ----------------------------------------------------------------------

PLACES = pool_marks.PLACES
RULE_LIMIT = 200
OUTPUT_LINES = 30
MAX_OPEN = 3
NEEDS_DECISION_LABEL = "needs-decision"
SECTION_HEADING = re.compile(r"^##[ \t]+(.*?)[ \t]*$")
ENDS_SECTION = re.compile(r"^#{1,2}(?:[ \t]|$)")  # a level 1 or 2 heading ends a section
RAISED_LINE = re.compile(r"^- #([1-9][0-9]*)\b")
COMMAND_LINE = re.compile(r"^Command:[ \t]*(\S.*)$")
HEAD_LINE = re.compile(r"^Head:[ \t]*([0-9a-f]{40})[ \t]*$")
EXIT_LINE = re.compile(r"^Exit:[ \t]*(-?[0-9]+)[ \t]*$")


def closes(line: str, fence: str) -> bool:
    """The line closes a block its opening fence opened: the fence's character, at least as many"""
    found = _FENCE.match(line)
    return (
        found is not None
        and line.strip() == found.group(1)
        and found.group(1)[0] == fence[0]
        and len(found.group(1)) >= len(fence)
    )


def body_sections(lines: list[str]) -> dict[str, list[str]]:
    """A body's `## <name>` sections, each its lines up to the next level 1 or 2 heading; a
    heading inside a fenced block is the block's text. A section named twice exits 2"""
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    fence: str | None = None
    for line in lines:
        opened = _FENCE.match(line)
        if fence is None and opened:
            fence = opened.group(1)
        elif fence is not None and closes(line, fence):
            fence = None
        elif fence is None and ENDS_SECTION.match(line):
            heading = SECTION_HEADING.match(line)
            current = None
            if heading:
                name = heading.group(1)
                if name in sections:
                    raise fail(f"proposal: the {name} section appears twice; keep one")
                current = sections[name] = []
            continue
        if current is not None:
            current.append(line)
    return sections


def fenced_blocks(lines: list[str]) -> list[list[str]]:
    """The fenced blocks of a section, each its lines between the fences; an unclosed fence
    is no block"""
    blocks: list[list[str]] = []
    inside: list[str] | None = None
    fence = ""
    for line in lines:
        if inside is None:
            opened = _FENCE.match(line)
            if opened:
                inside, fence = [], opened.group(1)
        elif closes(line, fence):
            blocks.append(inside)
            inside = None
        else:
            inside.append(line)
    return blocks


def text_of(lines: list[str]) -> str:
    return "\n".join(lines).strip()


def proposal_fault(body: str) -> str | None:
    """The first fault of a rule proposal's body as spec 077 writes it, or None"""
    render = f"`{cli_command()} marker render rule-proposal pulls=N,M place=P`"
    mark = pool_marks.proposal_file(body)  # read as it will be once filed, marked (D-62)
    if isinstance(mark, model.Malformed):
        return f"its rule-proposal pair is malformed ({mark.why}); write the pair {render} prints"
    if mark is None:
        return f"the body doesn't open with the rule-proposal pair {render} prints"
    pulls = list(mark.pulls)
    if len(set(pulls)) < 2:
        return "the pair names one distinct pull request; a recurring finding spans at least two"
    place = mark.place
    sections = body_sections(marker_text.past_opening(body).splitlines())
    for name in ("Rule", "Raised in", "Place"):
        if not text_of(sections.get(name, [])):
            return f"the {name} section is missing or empty"
    rule = text_of(sections["Rule"])
    if "\n" in rule:
        return "the Rule is more than one line; write it as one sentence on one line"
    if len(rule) > RULE_LIMIT:
        return f"the Rule is {len(rule)} characters; it is at most {RULE_LIMIT}"
    listed = {int(m.group(1)) for line in sections["Raised in"] if (m := RAISED_LINE.match(line))}
    missing = [n for n in dict.fromkeys(pulls) if n not in listed]
    if missing:
        return f"Raised in has no `- #{missing[0]}` line for a pull request the pair names"
    if place == "prose":
        if not text_of(sections.get("Why prose", [])):
            return "a prose proposal needs a non-empty Why prose section"
        return None
    if not fenced_blocks(sections.get("Enforced by", [])):
        return "Enforced by has no fenced block holding the check"
    shown = sections.get("Shown failing", [])
    if not any(COMMAND_LINE.match(line) for line in shown):
        return "Shown failing has no `Command:` line"
    if not any(HEAD_LINE.match(line) for line in shown):
        return "Shown failing has no `Head:` line holding a full 40-character SHA"
    exits = [int(m.group(1)) for line in shown if (m := EXIT_LINE.match(line))]
    if not exits or exits[0] == 0:
        return "Shown failing has no `Exit:` line holding a non-zero exit code"
    blocks = fenced_blocks(shown)
    output = text_of(blocks[0]).splitlines() if blocks else []
    if not output:
        return "Shown failing has no fenced output of the failing check"
    if len(output) > OUTPUT_LINES:
        return f"Shown failing's output is {len(output)} lines; keep at most {OUTPUT_LINES}"
    if not text_of(sections.get("On the default branch", [])):
        return "the On the default branch section is missing or empty"
    return None


def proposal_title(body: str) -> str:
    """The title a well-formed proposal is filed under: `Rule: <the rule>`"""
    return f"Rule: {text_of(body_sections(marker_text.past_opening(body).splitlines())['Rule'])}"


def proposal_command(args: argparse.Namespace, read: Callable[[list[str]], Any]) -> int:
    """Check a rule proposal's body before it is filed: 2 on a malformed body, naming the first
    fault, 1 on a duplicate or when proposals wait on an answer, 0 printing the title"""
    try:
        body = Path(args.body_file).read_text(encoding="utf-8")
    except OSError as e:
        raise fail(f"proposal: can't read {args.body_file}: {e.strerror}") from e
    except UnicodeDecodeError as e:
        raise fail(f"proposal: {args.body_file} isn't UTF-8 text; write the body as UTF-8") from e
    fault = proposal_fault(body)
    if fault is not None:
        raise fail(f"proposal: {fault}; fix the body and check it again")
    title = proposal_title(body)
    proposed = labelled_proposals(read, args.repo, frozenset(args.bot))
    for entry, _ in proposed:
        if normal(entry["title"]) == normal(title):
            print(f"DUPLICATE #{entry['number']} ({entry['state']}): {entry['title']}")
            return 1
    waiting = [e for e, labels in proposed if e["state"] == "open" and NEEDS_DECISION_LABEL in labels]
    if len(waiting) >= args.max_open:
        print(f"FULL: {len(waiting)} proposals wait on an answer")
        return 1
    print(title)
    return 0


def parse(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """The command line, checked: a value out of range exits 2"""
    parser = argparse.ArgumentParser(prog="retro.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("gather", help="the two windows' metrics and the window's refused and reworked PRs")
    g.add_argument("repo", help="owner/name")
    g.add_argument("--days", type=int, default=7, help="each window, in days")
    g.add_argument("--environment", action="append", default=[], help="passed to metrics.py")
    g.add_argument("--incident-label", default="incident", help="[operate] incident_label")
    g.add_argument(
        "--bot",
        action="append",
        default=[],
        help="passed to metrics.py; with --goals or --decisions, a trusted comment author; with --reviews, "
        "whose review records count",
    )
    g.add_argument("--json", action="store_true")
    g.add_argument("--goals", action="store_true", help="add the report per goal of docs/product.md (spec 027)")
    g.add_argument(
        "--checkout",
        type=Path,
        default=Path("."),
        help="with --goals or --decisions: the repo's checkout, read at its origin/HEAD, whatever its own HEAD; "
        "its git common dir keeps the closed weeks' metrics (spec 112)",
    )
    g.add_argument("--stalled-weeks", type=int, default=3, help="with --goals: weeks unserved that make a goal stalled")
    g.add_argument("--met-weeks", type=int, default=4, help="with --goals: weeks met in a row the report counts up to")
    g.add_argument("--decisions", action="store_true", help="add the report per zone of [decisions] (spec 030)")
    g.add_argument(
        "--raise-at", type=int, default=2, help="with --decisions: vetoes in the window that propose notify to ask"
    )
    g.add_argument(
        "--lower-after",
        type=int,
        default=4,
        help="with --decisions: the windows whose answered questions can propose ask to notify",
    )
    g.add_argument(
        "--lower-rate",
        type=int,
        default=90,
        help="with --decisions: the percent of answered questions, 1 to 100, that took the recommended option "
        "for ask to notify (spec 058)",
    )
    g.add_argument(
        "--lower-min",
        type=int,
        default=10,
        help="with --decisions: the answered questions a zone needs over --lower-after windows for ask to notify",
    )
    g.add_argument(
        "--revert-days",
        type=int,
        default=14,
        help="with --decisions: the days after a decided marker in which a revert or reopening counts against it",
    )
    g.add_argument(
        "--role",
        action="append",
        default=[],
        help="with --decisions: a role's resolved fillers, one flag per role, maintainer included, as "
        "`shipmill roles --flags` prints them; a --bot login's relay counts as an answer only when it "
        "names a maintainer (D-68, D-70)",
    )
    g.add_argument(
        "--reviews",
        action="store_true",
        help="add the --bot logins' review records of the window: refusals verified or not, overturned, and "
        "the second look's findings (spec 075)",
    )
    f = sub.add_parser("findings", help="what reviews raised on the closed PRs, and the rule proposals (spec 077)")
    f.add_argument("repo", help="owner/name")
    f.add_argument("--days", type=int, default=FINDINGS_DAYS, help="the window of closed pull requests, in days")
    f.add_argument("--bot", action="append", default=[], help="the App's login: its review records count")
    f.add_argument("--json", action="store_true")
    p = sub.add_parser("proposal", help="check a rule proposal's body before it is filed (spec 077)")
    p.add_argument("body_file", metavar="body-file", help="the proposal's body, as it would be filed")
    p.add_argument("--repo", required=True, help="owner/name")
    p.add_argument("--bot", action="append", default=[], help="the App's login: its proposals count")
    p.add_argument(
        "--max-open", type=int, default=MAX_OPEN, help="open proposals with needs-decision that hold back another"
    )
    d = sub.add_parser("dedupe", help="each proposed title against the open issues and the declined ones")
    d.add_argument("repo", help="owner/name")
    d.add_argument("--title", action="append", required=True, help="a proposed issue's title")
    d.add_argument("--json", action="store_true", help="JSON lines")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo):
        parser.error("repo must be owner/name")
    if args.command == "gather":
        if args.days < 1:
            parser.error("--days must be at least 1")
        if args.stalled_weeks < 1 or args.met_weeks < 1:
            parser.error("--stalled-weeks and --met-weeks must be at least 1")
        if args.raise_at < 1 or args.lower_after < 1:
            parser.error("--raise-at and --lower-after must be at least 1")
        if not 1 <= args.lower_rate <= 100:
            parser.error("--lower-rate must be 1 to 100")
        if args.lower_min < 1 or args.revert_days < 1:
            parser.error("--lower-min and --revert-days must be at least 1")
        if args.reviews and not args.bot:
            parser.error("--reviews counts the --bot logins' review records: give the App's login with --bot")
    if args.command == "findings" and args.days < 1:
        parser.error("--days must be at least 1; give a whole number of days, 28 by default")
    if args.command == "proposal" and args.max_open < 1:
        parser.error("--max-open must be at least 1, 3 by default")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse(argv)
    if args.command == "gather":
        with report_lock(args.repo, report_lock_path()):
            return gather(args, sources_for(args))
    if args.command == "findings":
        return findings(args, gh_read, dt.datetime.now(dt.timezone.utc))  # noqa: UP017 (runs under 3.10 too)
    if args.command == "proposal":
        return proposal_command(args, gh_read)
    return dedupe_command(args)


if __name__ == "__main__":
    sys.exit(main())
