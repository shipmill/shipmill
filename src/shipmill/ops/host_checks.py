"""The checks of this host's machinery for a repo (spec 044), which `factory` prints and `status` reads for
its `machinery`: each a line with its fixes, from facts already read, with nothing read here"""

import datetime as dt
import enum
import re
import shlex
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.checkout import Main
from shipmill.domain.gate.credential import AUTH_FIX, MISSING_FIX, KeySource, shown
from shipmill.domain.gate.gate_records import (
    ERROR,
    NO_GITHUB_SHAPE,
    TICK_ACTIONS,
    Action,
    End,
    LiveRunning,
    PruneRecord,
    TickRecord,
    ago,
    minutes_between,
    refused_suffix,
    upgrade_fix,
)
from shipmill.domain.gate.item_identity import hand_subject
from shipmill.domain.gate.launchd_job import label
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.gate.taken_again import Again, AgainOn, KeptItems, hands_again
from shipmill.domain.gate.tick_place import TickPlace, pause_cause, place_of
from shipmill.domain.gate.watch_host import NO_WRITE_FIX
from shipmill.domain.gate.watch_plugin import USER_INSTALL
from shipmill.domain.gate.watch_row import AGENT_SESSION, GATE_HOLDER, SHIPMILL_VERSION, WatchRow
from shipmill.domain.grammar import TOKEN_FIX, TOKEN_REJECTED
from shipmill.domain.items.holder import Holder
from shipmill.domain.release.version import Version
from shipmill.policy.agents import WriteAs
from shipmill.policy.gate_job import CHECK_FAILURES, Gate, Job, first_line
from shipmill.policy.table import CONFIG_PATH

Row = WatchRow
NO_GITHUB_FIX = re.compile(NO_GITHUB_SHAPE)
# #2492, #2493: the line of a PAUSED tick for this host, as preflight_pause.PreflightPause.reason writes it. It gives
# only what lifts the pause: the tick's place comes from its cause (#4028)
HOST_PREFLIGHT = re.compile(r"^PAUSED: (claude_auth|github_auth|network|claude_refused): .*? reads GitHub until (.*)$")
# spec 100: the fixes the gate writes after "; fix: " for an API key file, as gate.credential
# writes them: KEY_REJECTED a key's authentication failure (key_rejected_fix: the preflight's,
# a dead session's, an auth pause's), and KEY_FIX every CLAUDE_AUTH fix a key file brings
KEY_REJECTED_SHAPE = r"the key in (?P<path>.+) was not accepted; create a Console API key and save it to (?P=path)"
KEY_REJECTED = re.compile(KEY_REJECTED_SHAPE)
KEY_FIX = re.compile(
    rf"(?:{KEY_REJECTED_SHAPE}|create a Console API key and save it to .+"
    r"|chown \d+ .+, or save a new Console API key there|create .+, or drop --anthropic-api-key"
    r"|pass that file with --claude-token instead, or create a Console API key and save it to .+"
    r'|set \[agents\] mode = "headless", or drop --anthropic-api-key'
    r"|reinstall the job with shipmill launchd \S+ --sandbox --anthropic-api-key .+)"  # S-100-21
)
# #1155: a gate job on this host whose WorkingDirectory is gone, from watch_state.py's sessions section
CHECKOUT_MISSING = "GATE_CHECKOUT_MISSING"


def said(r: Row) -> str:
    """A row in its own words, `<state> <subject>: <detail>`, as a reason and a line name it"""
    return f"{r.state} {r.subject}: {r.detail}"


class Verdict(enum.IntEnum):
    """Ordered from best to worst; the report shows the worst that applies"""

    IDLE = 0
    WORKING = 1
    WAITS = 2
    STUCK = 3

    @property
    def text(self) -> str:
        return "WAITS ON YOU" if self is Verdict.WAITS else self.name


@dataclass(frozen=True, slots=True)
class Reason:
    """A STUCK or WAITS ON YOU reason: what is wrong, and the fix that clears it, an exact
    command or the decision to make, built from trusted values only (S-011-12), and who holds it (#3235):
    the maintainer, an agent or nobody. A fault of this host's own machinery is the maintainer's, since the
    gate that starts the agents runs on it. items (#3948): the numbers of the repo's own items it is about, none for
    one such as this host's machinery"""

    text: str
    fix: str
    holder: Holder = Holder.MAINTAINER
    items: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if not self.fix.strip():
            raise ValueError(f"a reason without a fix: {self.text}")


def load_fix(uid: int, plist: Path) -> str:
    """The command that loads an installed gate job"""
    return f"launchctl bootstrap gui/{uid} {shlex.quote(str(plist))}"


WIDTH = 14  # the widest label, "needs decision"


def github(repo: str) -> str:
    return f"https://github.com/{repo}"


def item(repo: str, number: int, pull: bool) -> str:
    """An issue or pull request as its number and its own link, never a search (S-009-18)"""
    return f"#{number} {github(repo)}/{'pull' if pull else 'issues'}/{number}"


@dataclass(frozen=True, slots=True)
class JobProblem:
    """Something wrong with, or waiting at, the gate's launchd job: the verdict it brings
    (None: the row behind it brings its own), its reason, and how the gate line shows it in
    place of OK (S-009-20), with the fix for it (S-011-14), None on a HELD line"""

    verdict: Verdict | None
    reason: str
    shown: str
    fix: str | None
    stalled: bool = False  # #2592: the gate isn't moving (a STALLED tick, a stale job), its state's `stalled`
    waits: bool = False  # #4028: the gate goes on by itself, so it is no problem and has no fix


class GateState(enum.StrEnum):
    """#2592: the gate check's `state` in factory's --json, from the facts job_problems reads"""

    ON = "on"  # a loaded job none of whose problems brings a verdict
    OFF = "off"  # a job installed but not loaded: the maintainer's choice, so the check is ok
    MISSING = "missing"  # no launchd job for the repo on this Mac
    FAILING = "failing"  # a loaded job whose first problem with a verdict isn't a stall
    STALLED = "stalled"  # a loaded job whose first problem with a verdict is a stall


def job_state(job: Job, problems: Sequence[JobProblem]) -> GateState:
    """#2592: the job's state; the first problem with a verdict decides, in the gate line's order
    (the tick's own cause first, S-048-13)"""
    if not job.loaded:
        return GateState.OFF
    for p in problems:
        if p.verdict is not None:
            return GateState.STALLED if p.stalled else GateState.FAILING
    return GateState.ON


def _log_fix(job: Job, repo: str) -> str:
    """Where a failed run or tick left its error: the log, else launchd's own record"""
    if job.files.log is None:
        return f"launchctl print gui/{job.files.uid}/{label(repo)}"
    return f"tail -n 50 {shlex.quote(str(job.files.log))}"


FAILING_EXIT = 2  # a failing tick's exit code (spec 048, cli._gate_exit)


def current_tick(record: TickRecord | None, job: Job) -> TickRecord | None:
    """S-048-12: tick.json when it is the tick behind the log's last decision or failure line,
    else None. parse_job drops the UTC time a line starts with (spec 113), so the record is
    current when that line is its own: `<action>: <reason>` for a decision, `shipmill: <reason>`
    for ERROR. A later tick that
    wrote none (a shipmill before spec 048, or a crash, S-048-10) left another line, so the
    record is older than it and the log reads as spec 009 does. A reason with a newline in it
    (GitHub's answer body in GITHUB_AUTH's) is printed over several lines, the first of which is
    the log's decision line. A decision line ends with the record's refused keys (S-052-10)"""
    if record is None or job.last is None:
        return None
    own = f"shipmill: {record.reason}" if record.action == ERROR else f"{record.action}: {record.reason}"
    first, newline, _ = own.partition("\n")
    if newline:
        return record if job.last == first else None
    last = job.last.removesuffix(refused_suffix(record.refused)) if record.refused else job.last
    return record if last == own or last.startswith(f"{own} as ") else None


def _without_fix(reason: str, fix: str | None) -> str:
    """A decision's reason without the `; fix: <fix>` it ends with, which the line shows after it"""
    end = f"; fix: {fix}"
    return reason.removesuffix(end) if fix is not None else reason


def running_shown(record: TickRecord, now: dt.datetime) -> str | None:
    """Spec 048: a RUNNING tick's session as the gate line names it, `running: <item>, <ran
    for>, log grew <ago>` (headless) or without the log (interactive), aged from the tick to
    now; a session the gate didn't launch by its id. None without the record's session"""
    found = record.running
    if found is None:
        return None
    if found.minutes is None:
        return f"running: session {found.session}"
    since = minutes_between(record.at, now)
    parts = [found.item or "item not recorded", f"{found.minutes + since} min"]
    if found.log_grew is not None:
        parts.append(f"log grew {found.log_grew + since} min ago")
    return f"running: {', '.join(parts)}"


def tick_problem(record: TickRecord, job: Job, repo: str, now: dt.datetime) -> JobProblem | None:
    """Spec 048: what only the current tick.json can say on the gate line. A failing tick's cause, `failing
    since <since> (<count> ticks): <action>: <reason>` with the record's fix (S-048-11),
    waiting on the maintainer when that is its action's place, else STUCK (S-048-13); RUNNING's
    session, no problem; QUIET's in-flight part, the gate's own line for it aged to now, no
    problem (S-048-26). None for any other tick"""
    if record.failing is not None:
        since = record.failing.since.isoformat(timespec="minutes")
        reason = _without_fix(record.reason, record.fix).partition("\n")[0]  # the line the log holds
        cause = f"{record.action}: {reason}"
        shown = f"failing since {since} ({record.failing.count} ticks): {cause}"
        verdict = Verdict.WAITS if place_of(record.action, record.reason) is TickPlace.YOURS else Verdict.STUCK
        return JobProblem(verdict, f"the gate: {shown}", shown, record.fix or _log_fix(job, repo))
    if record.action == Action.RUNNING.value and (running := running_shown(record, now)) is not None:
        return JobProblem(None, "", running, None)
    if record.action == Action.QUIET.value and record.in_flight is not None:
        return JobProblem(None, "", f"quiet: {record.in_flight.line(now, record.at)}", None)
    return None


def offline_shown(job: Job, now: dt.datetime) -> str:
    """#848: the gate line for a run whose uvx couldn't reach the index, with when launchd runs
    it next, as far as the job's interval and the log's last write tell"""
    if job.interval is None or job.last_run is None:
        return "offline at last tick"
    due = job.last_run + job.interval
    return f"offline at last tick, next in {ago(due - now)}" if due > now else "offline at last tick, next run due now"


@dataclass(frozen=True, slots=True)
class LastTick:
    """#4028: the gate's last tick by its typed action and reason: tick.json's when it is the log's last tick, else the
    action its last line starts with, for a tick that left no record (S-048-10). record is None then"""

    action: str
    reason: str
    record: TickRecord | None = None

    @property
    def line(self) -> str:
        """The tick's first line, as the log holds it"""
        return f"{self.action}: {self.reason}".partition("\n")[0]

    @property
    def place(self) -> TickPlace:
        return place_of(self.action, self.reason)


def last_tick(gate: Gate, job: Job) -> LastTick | None:
    """None before the first tick, after a failure no tick recorded, and for an action this release doesn't know"""
    record = current_tick(gate.tick, job)
    if record is not None:
        return LastTick(record.action, record.reason, record)
    action, found, reason = (job.last or "").partition(": ")
    return LastTick(action, reason) if found and not job.failed and action in TICK_ACTIONS else None


def own_fix(reason: str, job: Job, repo: str) -> str:
    """The fix the gate writes last in a reason, else where to read more"""
    _, found, named = reason.rpartition("; fix: ")
    return named if found and named else _log_fix(job, repo)


def dead_fix(tick: LastTick, job: Job, repo: str) -> str:
    """#500: a dead session's fix, when it is one the gate writes: a log's last line beside it can hold any words"""
    named = tick.reason.rpartition("; fix: ")[2]
    gates = (
        named == AUTH_FIX
        or TOKEN_REJECTED.fullmatch(named)  # spec 035: a token's authentication failure
        or KEY_REJECTED.fullmatch(named)  # S-100-12: a key's
        or re.fullmatch(r"tail -n 20 \S+\.log|claude logs [\w-]+", named)
        or NO_GITHUB_FIX.fullmatch(named)  # S-095-9: the gate's allowlist, sandbox, or token
    )
    return named if gates else _log_fix(job, repo)  # claude logs: an interactive session leaves no log


def auth_fix(tick: LastTick) -> str:
    """The login, or the fix that names the token or key file (spec 035, spec 100)"""
    named = tick.reason.rpartition("; fix: ")[2]
    if tick.action == Action.CLAUDE_AUTH.value:
        passed = named == MISSING_FIX or TOKEN_FIX.fullmatch(named) or KEY_FIX.fullmatch(named)
    else:
        passed = TOKEN_REJECTED.fullmatch(named) or KEY_REJECTED.fullmatch(named)
    return named if passed else AUTH_FIX


def stands(tick: LastTick, job: Job, repo: str) -> tuple[str, str]:
    """How the gate line shows a tick that stands until somebody acts, and the fix (S-011-14)"""
    action, reason = tick.action, tick.reason
    if action == Action.STALLED.value:
        return f"stalled: {reason.rpartition('; fix: ')[0] or reason}", own_fix(reason, job, repo)
    if action == Action.SESSION_DEAD.value:  # #500: the gate's sessions end right after they start
        fix = dead_fix(tick, job, repo)
        return "sessions never reach GitHub" if NO_GITHUB_FIX.fullmatch(fix) else "sessions end dead", fix
    if action == Action.WAITING.value:
        attach = re.search(r"claude attach [\w-]+", reason)
        return (
            (f"waiting on you: {attach.group()}", attach.group())
            if attach
            else (f"waiting on you: {tick.line}", _log_fix(job, repo))
        )
    if action == Action.PLUGIN_MISSING.value:  # #3739: no headless session starts until an install applies
        return "paused: the shipmill plugin isn't installed here", USER_INSTALL
    if action == Action.CLAUDE_AUTH.value:  # #500: no session starts until Claude Code can authenticate
        return "paused: Claude Code can't authenticate", auth_fix(tick)
    cause = pause_cause(reason) if action == Action.PAUSED.value else None
    if cause == End.AUTH.value:  # spec 089: a refused credential
        return "paused: Claude Code's credential was refused", auth_fix(tick)
    if cause == End.DISK.value:  # spec 095: a full disk
        return "paused: the disk is full", own_fix(reason, job, repo)
    if cause is not None and (pause := HOST_PREFLIGHT.match(tick.line)) is not None:  # #2492: a pause of the host
        lifts = pause.group(2).rpartition("; fix: ")[0] or pause.group(2)
        return f"paused on this host by {cause} until {lifts}", own_fix(reason, job, repo)
    return tick.line, own_fix(reason, job, repo)


def handed_what(key: str) -> str:
    """A hand's subject as the gate line names it; a fingerprint can hold any words, so it isn't shown"""
    subject = hand_subject(key)
    return "work on no item" if subject is None else f"#{subject[1]}"


def again_said(found: Mapping[str, Again]) -> str:
    """#4028: when the gate takes each of what it handed out again, as `taken_again` says, the soonest first"""
    timed = sorted((a.at, handed_what(k)) for k, a in found.items() if a.at is not None)
    said = [f"{what} after {at.astimezone(dt.UTC):%Y-%m-%d %H:%M} UTC" for at, what in timed]
    for key, again in sorted(found.items()):
        what = handed_what(key)
        if again.on is AgainOn.NOW:
            said.append(f"{what} on the next tick")
        elif again.on is AgainOn.CHANGE:
            said.append(f"{what} once {'it' if again.waits is None else again.waits} changes")
        elif again.on is AgainOn.MAINTAINER:
            said.append(f"{what} once the maintainer answers or acts")
        elif again.on is AgainOn.UNKNOWN:
            said.append(f"{what} at a time not known here")
    return ", ".join(said[:3]) + (f" and {len(said) - 3} more" if len(said) > 3 else "")


def with_again(gate: Gate, kept: KeptItems, now: dt.datetime) -> Gate:
    """#4028: the gate with when it takes each of its hands again, by what this host keeps of the items"""
    if gate.agents is None or not gate.hands:
        return gate
    retry = dt.timedelta(hours=gate.agents.retry_hours)
    return replace(gate, again=hands_again(gate.hands, kept, now, retry, gate.agents.idle_days))


def waits_shown(tick: LastTick, gate: Gate) -> str:
    """#4028: how the gate line shows a tick whose place is a wait"""
    if tick.action == Action.PAUSED.value:
        return f"paused: {PAUSE_SAID[pause_cause(tick.reason) or '']}, it goes on by itself"
    again = f"; taken again: {again_said(gate.again)}" if gate.again else ""
    return f"waiting: all it found was handed out{again}"


PAUSE_SAID: Mapping[str, str] = {
    End.LIMIT.value: "a usage limit",
    End.GITHUB_LIMIT.value: "GitHub's rate limit",
}


def tick_state(tick: LastTick, gate: Gate, job: Job, repo: str) -> JobProblem | None:
    """#4028: the one rule over a tick: its place decides the verdict. None when its place is neither"""
    if tick.place is TickPlace.NEITHER:
        return None
    if tick.place is TickPlace.WAITS:
        return JobProblem(None, "", waits_shown(tick, gate), None, waits=True)
    shown, fix = stands(tick, job, repo)
    stalled = tick.action == Action.STALLED.value
    said = shown if stalled else tick.line
    verdict = Verdict.WAITS if tick.place is TickPlace.YOURS else Verdict.STUCK
    return JobProblem(verdict, f"the gate: {said}", shown, fix, stalled=stalled)


def job_problems(gate: Gate, job: Job, repo: str, now: dt.datetime) -> list[JobProblem]:
    """What the job's state and last tick say, in the gate line's order, then a handed.json no tick can read (#4028),
    after the causes the tick names itself and once"""
    if not job.loaded:  # #2592: unloading the gate is the maintainer's choice, so it reads off: no verdict, no fix
        return [JobProblem(None, "", "not loaded", None)]
    found = run_problems(gate, job, repo, now)
    broken = gate.hands_error
    if broken is not None and not any(broken in p.reason for p in found):
        reason = f"the gate's record of what it handed out can't be read: {broken}"
        found.append(JobProblem(Verdict.STUCK, reason, f"ERROR: {broken}", _log_fix(job, repo)))
    return found


def run_problems(gate: Gate, job: Job, repo: str, now: dt.datetime) -> list[JobProblem]:
    found = []
    tick = last_tick(gate, job)
    record = None if tick is None else tick.record
    ticked = None if record is None else tick_problem(record, job, repo, now)
    if ticked is None and record is not None and tick is not None and tick.place is TickPlace.STUCK:
        ticked = tick_state(tick, gate, job, repo)
    if ticked is not None:  # S-048-13: the tick's own cause comes first
        found.append(ticked)
    failing = record is not None and record.failing is not None
    code = re.match(r"^-?\d+", job.last_exit or "")  # launchctl may add a name: "78: EX_CONFIG"
    exited = code is not None and int(code.group()) != 0
    offline = exited and job.offline  # #848: uvx found no network, so shipmill never started
    # S-048-11: a failing tick's exit 2 is the cause above, shown once
    if exited and code is not None and not offline and not (failing and int(code.group()) == FAILING_EXIT):
        reason = f"the gate's last run exited {job.last_exit}"
        found.append(JobProblem(Verdict.STUCK, reason, f"failed: exit {job.last_exit}", _log_fix(job, repo)))
    if job.interval is not None and job.last_run is not None and not job.running:
        since = max(job.last_run, gate.woke) if gate.woke is not None else job.last_run
        if now - since > 2 * job.interval:
            age = ago(now - job.last_run)
            reason = f"the gate last ran {age} ago, every {ago(job.interval)}"
            kick = f"launchctl kickstart gui/{job.files.uid}/{label(repo)}"
            found.append(JobProblem(Verdict.STUCK, reason, f"stale: last run {age} ago", kick, stalled=True))
    if ticked is not None:  # the record shows the log's last line, its own, with its cause and fix
        return found
    if offline:  # transient: the next run retries by itself, and stale fires if it never comes
        kick = f"launchctl kickstart gui/{job.files.uid}/{label(repo)}"
        found.append(JobProblem(None, "", offline_shown(job, now), kick))
    elif job.failed:  # no tick recorded it: uvx's own error, a crash, or a refusal before the tick began
        last = job.last or ""
        found.append(
            JobProblem(Verdict.STUCK, f"the gate's last tick failed: {last}", f"failed: {last}", _log_fix(job, repo))
        )
    elif tick is not None and tick.action == Action.HELD.value:  # the HOLD row brings the verdict and the fix
        held = [item(repo, int(n), False) for n in re.findall(r"#(\d+)", tick.line.partition(": no session")[0])]
        found.append(JobProblem(None, "", f"held by {', '.join(held) or tick.line}", None))
    elif tick is not None and (stood := tick_state(tick, gate, job, repo)) is not None:
        found.append(stood)
    return found


def app_fix(gate: Gate, repo: str, command: str) -> str | None:
    """S-011-14: a failed App check's fix checks the App's install; with no App, D-98's setup step,
    or under identity = "none" the identity choice the watch names; None when the App is fine,
    can't be checked here, or identity = "host" chose to go without one (#3979)"""
    if gate.agents is None:
        return None
    if gate.agents.app_id is None:
        if gate.agents.identity is WriteAs.HOST:
            return None
        if gate.agents.identity is WriteAs.NONE:
            return NO_WRITE_FIX
        return f"{command} app-create, then set app_id under [agents] in {CONFIG_PATH} (shipmill-setup's App step)"
    if gate.app_error is not None:
        return f"{command} app-install {repo}"
    return None


def no_job_fix(repo: str, command: str) -> str:
    return f"{command} launchd {repo}"


def launchd_reasons(gate: Gate, repo: str, now: dt.datetime, command: str) -> tuple[list[Reason], list[Reason]]:
    """The gate's launchd job's stuck reasons and its waits-on-you reasons (S-009-3, S-009-5)"""
    stuck: list[Reason] = []
    yours: list[Reason] = []
    if gate.agents is None or not gate.launchd:
        return stuck, yours
    if gate.job is None:  # another host may run it: the report reads only this one
        launch = no_job_fix(repo, command)
        yours.append(Reason(f"no launchd job runs the gate on this host: {launch}", launch))
        return stuck, yours
    for p in job_problems(gate, gate.job, repo, now):
        if p.verdict is None:
            continue
        if p.fix is None:
            raise ValueError(f"the gate problem {p.reason!r} has no fix")
        (stuck if p.verdict is Verdict.STUCK else yours).append(Reason(p.reason, p.fix))
    return stuck, yours


def shipmill_version(rows: Sequence[Row]) -> Row | None:
    """The SHIPMILL_VERSION row: shipmill's latest release and the plugin installs, as its fields say
    (#3818); one without its latest release is unreadable"""
    for r in rows:
        if r.state == SHIPMILL_VERSION:
            if not r.latest:
                raise ShipmillError(f"the watch's SHIPMILL_VERSION row names no latest release: {r.detail!r}")
            return r
    return None


def cli_outdated(cli: str, latest: str | None) -> bool:
    return latest is not None and Version.parse(cli) < Version.of_tag(latest)


def cli_update(command: str) -> str:
    """S-011-15: the update for the form installed (#238): a `uv tool install` puts a bare
    `shipmill` on PATH (cli_command()); without one, the uvx form runs, so install it"""
    return "uv tool upgrade shipmill" if command == "shipmill" else "uv tool install shipmill"


def row_fix(repo: str, r: Row) -> str:
    """The fix of a row that is a reason: the watch's own (spec 011's `fix`), else the watch,
    whose report gives each row's repair. A SHIPMILL_OUTDATED row the watch makes always has its
    fix (#3818: never read back out of its detail)"""
    return r.fix if r.fix is not None else f"/shipmill:github-ship-watch {repo}"


def headless_running(gate: Gate) -> str | None:
    """The gate's last decision when it says its session runs: a headless one isn't in
    `claude agents` (D-17)"""
    last = None if gate.job is None else gate.job.last
    return last if last is not None and last.startswith(("RUNNING", "LAUNCH")) else None


def line_of(label_: str, value: str) -> str:
    return f"  {label_:<{WIDTH}} {value}"


def with_fixes(line: str, fixes: Sequence[str]) -> list[str]:
    """A line and the fixes of what it clears, each once, but none the line already says"""
    return [line, *(line_of("", f"fix: {f}") for f in dict.fromkeys(fixes) if f not in line)]


def checkout_state(m: Main, checkout: Path) -> str:
    """The local branch releases land on against GitHub's, as the repo line and the checkout
    check read it"""
    if m.local is None:
        return f"no local {m.branch}"
    if m.ahead and m.behind:
        return f"diverged ({m.ahead} ahead, {m.behind} behind)"
    if m.behind:  # S-011-16: the pull names the checkout, so it works from any folder (D-23)
        at = shlex.quote(str(checkout))
        # off the branch, a pull would pull the branch checked out: fast-forward the default one
        catch_up = "pull --ff-only" if m.checked_out else f"fetch origin {shlex.quote(f'{m.branch}:{m.branch}')}"
        return f"{m.behind} behind: git -C {at} {catch_up}"
    return f"{m.ahead} ahead" if m.ahead else "in sync"


def gate_sessions(rows: Sequence[Row]) -> list[Row]:
    """The AGENT_SESSION rows of the gate's own sessions, by their holder (#3818)"""
    return [r for r in rows if r.state == AGENT_SESSION and r.who == GATE_HOLDER]


def session_values(rows: Sequence[Row], gate: Gate | None, now: dt.datetime) -> list[str]:
    """The gate's sessions, counted: those `claude agents` lists, and each live one tick.json
    names above max_sessions 1 (S-116-17), else the headless one the gate's log says runs; or
    why the sessions weren't read"""
    unknown = [f"not read: {r.detail}" for r in rows if r.state == "HOST_UNKNOWN"]
    gates = gate_sessions(rows)
    shown = [f"{r.who} {r.doing} ({r.subject})" for r in gates]  # #3818: whose it is and what it does
    tick = None if gate is None else gate.tick
    if tick is not None and tick.live is not None:
        shown += [live_session_shown(s, minutes_between(tick.at, now)) for s in tick.live.sessions]
    else:
        running = None if gate is None else headless_running(gate)
        if not gates and running is not None:
            shown.append(f"gate log {running}")
    return [*unknown, *([f"{len(shown)}: {'; '.join(shown)}"] if shown else [])]


def live_session_shown(live: LiveRunning, since: int) -> str:
    """S-116-17: a live gate session, `gate session <id8> on <item>, running <m> min, worktree
    <path>`, its minutes aged by since, the minutes from its tick to now, as running_shown ages
    them; a session that started in the gate's checkout names no worktree"""
    found = live.running
    parts = [f"gate session {found.session[:8]} on {found.item or 'item not recorded'}"]
    if found.minutes is not None:
        parts.append(f"running {found.minutes + since} min")
    if live.worktree is not None:
        parts.append(f"worktree {live.worktree}")
    return ", ".join(parts)


CANT = "can't check here"


@dataclass(frozen=True, slots=True)
class Detail:
    """A line printed after a check's own, such as a stale worktree or the claude auth line,
    with its fix"""

    label: str
    value: str
    fix: str | None = None


@dataclass(frozen=True, slots=True)
class Check:
    """One check of this host's machinery for the repo (spec 044): its line's value, whether
    it finds no problem, the fixes after its line, the lines after those, and the STUCK and
    WAITS ON YOU reasons it gives `shipmill status`'s verdict (S-044-3)"""

    check: str
    ok: bool
    value: str
    fixes: tuple[str, ...] = ()
    details: tuple[Detail, ...] = ()
    stuck: tuple[Reason, ...] = ()
    yours: tuple[Reason, ...] = ()
    state: GateState | None = None  # #2592: the gate check's, when it read a launchd job's facts

    def lines(self) -> list[str]:
        found = with_fixes(line_of(self.check, self.value), self.fixes)
        for d in self.details:
            found += with_fixes(line_of(d.label, d.value), [] if d.fix is None else [d.fix])
        return found

    def record(self) -> dict[str, object]:
        """S-044-10: --json's entry, every fix the check prints among its fixes; `state` only on a
        check that has one (#2592), so every other entry keeps its four keys"""
        fixes = [*self.fixes, *(d.fix for d in self.details if d.fix is not None)]
        found: dict[str, object] = {
            "check": self.check,
            "ok": self.ok,
            "value": self.value,
            "fixes": list(dict.fromkeys(fixes)),
        }
        if self.state is not None:
            found["state"] = self.state.value
        return found


def failed_check(check: str, error: str, command: str) -> Check:
    """S-044-4, S-044-8: a check that failed to run, `ERROR: <the error's first line>`, which
    makes the status verdict STUCK; `shipmill factory` prints the check's lines"""
    reason = Reason(f"the factory check {check} failed to run: {error}", f"{command} factory")
    return Check(check, False, f"ERROR: {error}", stuck=(reason,))


def guarded(check: str, command: str, build: Callable[[], Check]) -> Check:
    """A check built on its own: one that fails to run is its error, and the next still runs"""
    try:
        return build()
    except CHECK_FAILURES as exc:
        return failed_check(check, first_line(exc), command)


def saved_edits(gate: Gate) -> list[Detail]:
    """D-251: a line per copy of the tracked changes the gate set aside, for `shipmill factory` and `shipmill
    status` alike. No fix, which an agent could run: a person reads the copy before it is deleted"""
    return [Detail("saved edits", f"{path}: read it, then delete the folder") for path in gate.saved_edits]


def gate_check(gate: Gate, repo: str, now: dt.datetime, command: str) -> Check:
    """S-009-20 as the gate line, with what the gate's sessions authenticate with (S-035-15);
    off a Mac `can't check here: no launchd`, no problem (S-044-11). The job's tick.json, when
    current, names a failing tick's cause and fix, STALLED, RUNNING's session, or what QUIET
    says is in flight (spec 048); a
    tick.json that can't be read is the check's error. A failed config-upgrade proposal that
    sweep.json records is a problem, with its error and fix, that changes no verdict (S-047-9,
    D-56); a sweep.json that can't be read is the check's error"""
    if gate.agents is None:
        return Check("gate", True, "none: no [agents] in the config")
    if gate.job_error is not None:
        return failed_check("gate", gate.job_error, command)
    if gate.tick_error is not None and gate.job is not None:  # spec 048: read beside the job, only for it
        return failed_check("gate", gate.tick_error, command)
    if gate.sweep_error is not None:
        return failed_check("gate", gate.sweep_error, command)
    stuck, yours = launchd_reasons(gate, repo, now, command)
    fixes: list[str] = []
    state = None
    if not gate.launchd:
        value = f"{CANT}: no launchd"
    elif gate.job is None:
        value = "no launchd job on this Mac"
        fixes.append(no_job_fix(repo, command))
        state = GateState.MISSING
    else:
        job = gate.job
        problems = job_problems(gate, job, repo, now)
        state = job_state(job, problems)
        fixes += [p.fix for p in problems if p.fix is not None]
        schedule = f"launchd every {ago(job.interval)}" if job.interval else "launchd"
        value = f"{'; '.join(p.shown for p in problems) or 'OK'}, {schedule}"
    auth = auth_detail(gate)
    details = [] if auth is None else [auth]
    details += saved_edits(gate)
    failed = None if gate.upgrades is None else gate.upgrades.error
    if failed is not None:  # S-047-9: the last sweep's proposal failed
        value += "; upgrade proposal failed"
        details.append(Detail("upgrades", f"proposal failed: {failed}", upgrade_fix(repo)))
    refused = gate.credential is not None and gate.credential.refused is not None
    ok = not stuck and not yours and not refused and failed is None
    return Check("gate", ok, value, tuple(fixes), tuple(details), tuple(stuck), tuple(yours), state)


def sessions_check(rows: Sequence[Row], gate: Gate | None, now: dt.datetime) -> Check:
    """The gate's live sessions, counted, or none; or why they weren't read; above max_sessions
    1 each with its item, minutes, and worktree, aged to now (S-116-17). A gate job on
    this host whose checkout is gone (#1155), this repo's or another's, is a problem that waits
    on you, with the row's fix: launchd stops it before the gate runs, so nothing else says it"""
    values = session_values(rows, gate, now)
    missing = [r for r in rows if r.state == CHECKOUT_MISSING and r.fix is not None]
    if missing:
        jobs = "gate job without its checkout" if len(missing) == 1 else "gate jobs without their checkout"
        values.append(f"{len(missing)} {jobs}")
    details = tuple(Detail("checkout gone", f"{r.subject}: {r.detail}", r.fix) for r in missing)
    yours = tuple(Reason(f"gate job {r.subject}: {r.detail}", r.fix) for r in missing if r.fix is not None)
    return Check("sessions", not missing, "; ".join(values) or "none", details=details, yours=yours)


def github_app_check(gate: Gate, repo: str, command: str) -> Check:
    """S-009-21, S-009-4: the App check; a key missing on this host is no problem, nor is a gate
    with no App where identity = "host" chose that (D-98, #3979)"""
    agents = gate.agents
    if agents is None:
        return Check("github app", True, "none: no [agents] in the config")
    fix = app_fix(gate, repo, command)
    fixes = () if fix is None else (fix,)
    if agents.app_id is None and agents.identity is WriteAs.HOST:
        return Check("github app", True, 'none: identity = "host", sessions write as the host\'s gh login')
    if agents.app_id is None and fix is not None:
        why = "the gate has no App: sessions write as your gh login"
        if agents.identity is WriteAs.NONE:
            why = 'identity = "none": the gate\'s sessions stop at their first write'
        return Check("github app", False, "not active", fixes, yours=(Reason(why, fix),))
    if gate.app_key is not None:
        return Check("github app", True, f"{CANT}: no key at {gate.app_key}")
    if gate.app is not None:
        return Check("github app", True, "active")
    if gate.app_error is not None and fix is not None:
        fails = Reason(f"the App check fails: {gate.app_error}", fix)
        return Check("github app", False, f"not connected: {gate.app_error}", fixes, stuck=(fails,))
    raise ShipmillError("the App check gave neither an identity nor an error")


def shipmill_check(
    rows: Sequence[Row], cli: str, gate_cli: GateCli | None, cli_error: str | None, repo: str, command: str
) -> Check:
    """S-009-22: the CLI's version, the plugin's when it differs, and the updates, each the
    fix for its install (S-011-15): each SHIPMILL_OUTDATED row's (S-031-15, S-031-16), this
    CLI's, and the gate's own CLI's when it lags (S-031-17); then each SKILL_SHADOWED row's
    fix (spec 044). gate_cli is the version the gate last ran as, cli_error why it wasn't read"""
    if cli_error is not None:
        return failed_check("shipmill", cli_error, command)
    version = shipmill_version(rows)
    latest = None if version is None else version.latest
    parts = [cli]
    if version is not None and any(v != cli for v in version.versions):  # #3818: the versions it names
        parts.append(f"plugin {version.plugin}")
    outdated = [r for r in rows if r.state == "SHIPMILL_OUTDATED"]
    yours = [Reason(said(r), row_fix(repo, r)) for r in outdated]
    fixes = list(dict.fromkeys(row_fix(repo, r) for r in outdated))
    # S-031-29: the shipmill on PATH row and this CLI's own lag may name the same upgrade, once
    if cli_outdated(cli, latest):
        yours.append(Reason(f"the shipmill CLI {cli} is older than {latest}", cli_update(command)))
        if cli_update(command) not in fixes:
            fixes.append(cli_update(command))
    after = [row_fix(repo, r) for r in outdated]
    if latest is not None and gate_cli is not None and gate_cli.owes(Version.of_tag(latest)):  # S-031-17, #597
        yours.append(Reason(gate_cli.line(Version.of_tag(latest)), gate_cli.fix))
        parts.append(f"gate {gate_cli.version}" + ("" if gate_cli.floating is None else " on @v0"))
        if gate_cli.fix not in fixes:
            fixes.append(gate_cli.fix)
            after.append(gate_cli.fix)
    if fixes:
        parts.append(f"update available: {'; '.join(fixes)}")
    else:
        parts.append("up to date" if latest is not None else "latest not read")
    shadowed = [row_fix(repo, r) for r in rows if r.state == "SKILL_SHADOWED"]
    value = ", ".join(parts)
    shown = tuple(f for f in dict.fromkeys([*after, *shadowed]) if f not in line_of("shipmill", value))
    return Check("shipmill", not fixes and not shadowed, value, shown, yours=tuple(yours))


def checkout_check(main: Main, checkout: Path) -> Check:
    """The local branch releases land on against GitHub's, as the repo line reads it; a
    diverged branch is a person's to sort out"""
    return Check("checkout", not (main.ahead and main.behind), checkout_state(main, checkout))


def prune_check(record: PruneRecord | None, command: str) -> Check:
    """S-045-10: the gate's last prune; one failing is a problem whose fix is the prune run by
    hand, and changes no verdict, as the gate still works (S-045-11)"""
    if record is None:
        return Check("prune", True, "never ran here")
    if record.failing_since is None:
        return Check("prune", True, f"last ran {record.at.isoformat(timespec='minutes')}, removed {record.removed}")
    since = record.failing_since.isoformat(timespec="minutes")
    return Check("prune", False, f"failing since {since}: {record.error}", (f"{command} worktrees --prune",))


def auth_detail(gate: Gate) -> Detail | None:
    """S-035-15: what the gate's sessions authenticate with, `token file <path>`, `login`, or
    the refused file with its fix; S-100-17: `API key file <path>` for a key file its launchd
    job names, or its refusal with its fix; never the token or the key"""
    found = gate.credential
    if found is None:
        return None
    path = found.source.path if gate.home is None else shown(found.source.path, gate.home)
    kind = "API key file" if isinstance(found.source, KeySource) else "token file"
    if found.refused is not None:
        return Detail("claude auth", f"{kind} {path}: {found.refused.reason}", found.refused.fix)
    return Detail("claude auth", "login" if found.token is None else f"{kind} {path}")
