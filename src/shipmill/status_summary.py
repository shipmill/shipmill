"""Spec 091: the repo's status in a few lines. `shipmill status --summary` prints the gate's
state from its state directory (tick.json, gate.json, last-result.json) and the default
branch's last landed pull request, the totals of open issues and pull requests, and each open
item on one of four lines by who holds it, folded from spec 094's records (`shipmill queue`).
The split is read from the conditions
`status --item` gives each item (spec 088), and through them from watch_state.py's GATE_RETRY,
GATE_PAUSED, and GATE_IDLE rows, which come from the gate's hand-off record, handed.json
(spec 046, D-87, spec 089). It only reads (S-091-9)."""

import datetime as dt
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path

from shipmill import queue, status
from shipmill.config import CONFIG_PATH
from shipmill.errors import ReleaseError
from shipmill.gate import (
    LAST_LINE_CUT,
    LAST_RESULT,
    RECORD,
    TICK,
    Action,
    LastResult,
    LiveRecord,
    StateRunner,
    TickRecord,
    dead_cause,
    live_keys,
    load_last_result,
    load_launch,
    load_tick,
)
from shipmill.item_list import Listing
from shipmill.item_status import GATE_PAUSED, PAUSE_CAUSES, Condition, Kind, PullDetail
from shipmill.item_status import Holder as ItemHolder
from shipmill.land_window import LandWindow
from shipmill.operate import excerpt
from shipmill.queue import linked as linked
from shipmill.status import CHECK_FAILURES, CLOSED_STATES, Facts, Row, ago, first_line, gh_read, no_job_fix
from shipmill.walk import HISTORY, LANDED, Landed, last_landed


class Holder(StrEnum):
    """Who holds an open item, one of the summary's four lines (spec 091)"""

    MAINTAINER = "maintainer"
    AGENT = "agent"
    ATTENTION = "attention"
    NOBODY = "nobody"


# S-091-5, S-091-6: an item counts on the first of these that holds
PRECEDENCE = (Holder.ATTENTION, Holder.MAINTAINER, Holder.AGENT, Holder.NOBODY)
# S-091-1: the lines in the order they print, with their labels
LINES = (
    (Holder.MAINTAINER, "waits on you"),
    (Holder.AGENT, "agent takes it"),
    (Holder.ATTENTION, "needs attention"),
    (Holder.NOBODY, "waits on nobody"),
)
UNLABELLED = "not labelled"  # S-123-10: the line of the items a labels read finds no holder label on
WIDTH = max(len(label) for _, label in LINES)
RUNS = frozenset({Action.RUNNING.value, Action.STALLED.value})  # tick.json names the session it waits on
LAUNCHES = frozenset({Action.LAUNCH.value, Action.SESSION_DEAD.value})  # gate.json names the session it started
SESSION_SHOWN = 8  # a session id's first characters on the text line
# #1668: a SESSION_DEAD tick's reason opens with the dead session, as gate.py's Dead.summary writes it
DEAD_NAMED = re.compile(r"session (\S+) ended ")
CAUSE_SHOWN = 80  # #1672: a dead session's cause on the text line, its ellipsis included
# #1672: the word last_line's cut ends, when it mixes letters and digits as a key does (operate's _OPAQUE)
CUT_WORD = re.compile(r"(?<![\w+/=.-])(?=[\w+/=.-]*\d)(?=[\w+/=.-]*[A-Za-z])[\w+/=.-]+…$")
CREDENTIAL_WIDE = "every gate on this host on this credential"
# #1672: whom a GATE_PAUSED row's pause holds, by its subject (spec 089, D-100, spec 095, D-124)
PAUSE_SCOPE = {
    "limit": CREDENTIAL_WIDE,
    "auth": CREDENTIAL_WIDE,
    "github_limit": "every gate on this host on this GitHub bucket",
    "disk": "every gate on this host",
}


# S-094-13: the finer holders of spec 094 count on the four lines; a person, another repo, or a
# postponement is outside the factory, as spec 091's waits on nobody
FOLD = {
    ItemHolder.ATTENTION: Holder.ATTENTION,
    ItemHolder.MAINTAINER: Holder.MAINTAINER,
    ItemHolder.AGENT: Holder.AGENT,
    ItemHolder.PEOPLE: Holder.NOBODY,
    ItemHolder.ELSEWHERE: Holder.NOBODY,
    ItemHolder.POSTPONED: Holder.NOBODY,
    ItemHolder.NOBODY: Holder.NOBODY,
}


def own_holder(conditions: Sequence[Condition]) -> Holder:
    """S-091-5, S-091-6: attention when the gate's record holds it, else the maintainer, else
    an agent, else nobody (a person or an event), folded from queue's holder (S-094-13)"""
    return FOLD[queue.own_holder(conditions)]


def resolve(own: Mapping[int, Holder], links: Mapping[int, tuple[int, ...]]) -> dict[int, Holder]:
    """S-091-7: each item's line, the first in PRECEDENCE among its own and its links' lines;
    an item on a cycle of links counts by its own conditions alone, so every walk ends"""
    return {n: holder for n, (holder, _) in queue.placed(own, links, PRECEDENCE).items()}


@dataclass(frozen=True, slots=True)
class Split:
    """The open items by who holds them: each line's issues and pull requests, ascending; read
    from the labels (S-123-10), also those with no holder label, as (issues, pulls)"""

    issues: Mapping[Holder, tuple[int, ...]]
    pulls: Mapping[Holder, tuple[int, ...]]
    unlabelled: tuple[tuple[int, ...], tuple[int, ...]] | None = None

    def record(self) -> dict[str, object]:
        found: dict[str, object] = {
            h.value: {"issues": list(self.issues.get(h, ())), "pulls": list(self.pulls.get(h, ()))} for h in Holder
        }
        if self.unlabelled is not None:  # S-123-10: an added key, there only for a labels read
            found["unlabelled"] = {"issues": list(self.unlabelled[0]), "pulls": list(self.unlabelled[1])}
        return found


def split_labels(listing: Listing) -> Split:
    """S-123-10: every open item on its line by its holder label, folded (S-094-13), from one
    list read; one with no holder label apart"""
    by_issue: dict[Holder, list[int]] = {}
    by_pull: dict[Holder, list[int]] = {}
    unlabelled: tuple[list[int], list[int]] = ([], [])
    for n in sorted(listing.items):
        item = listing.items[n]
        holder = queue.labelled_holder(item)
        if holder is None:
            unlabelled[1 if item.pull else 0].append(n)
        else:
            (by_pull if item.pull else by_issue).setdefault(FOLD[holder], []).append(n)
    return Split(
        {h: tuple(ns) for h, ns in by_issue.items()},
        {h: tuple(ns) for h, ns in by_pull.items()},
        (tuple(unlabelled[0]), tuple(unlabelled[1])),
    )


def split(facts: Facts, read_detail: Callable[[int], PullDetail], window: LandWindow | None) -> Split:
    """S-091-4 to S-091-7: every open issue and pull request on exactly one line, from the
    records queue builds, each holder folded onto its line (S-094-13)"""
    by_issue: dict[Holder, list[int]] = {}
    by_pull: dict[Holder, list[int]] = {}
    for n, item in queue.items(facts, read_detail, window).items():
        (by_issue if item.kind is Kind.ISSUE else by_pull).setdefault(FOLD[item.holder], []).append(n)
    return Split(
        {h: tuple(sorted(ns)) for h, ns in by_issue.items()},
        {h: tuple(sorted(ns)) for h, ns in by_pull.items()},
    )


@dataclass(frozen=True, slots=True)
class Session:
    """The session the gate's last tick says runs: its id and the item it was handed"""

    session: str
    item: str | None

    def record(self) -> dict[str, object]:
        return {"session": self.session, "item": self.item}


@dataclass(frozen=True, slots=True)
class Pause:
    """#1672: what pauses the gate and when it lifts, a GATE_PAUSED row's subject and the
    `until <when>` that opens its detail, as `shipmill queue` reads them"""

    cause: str
    until: str

    @classmethod
    def of(cls, row: Row) -> Pause:
        return cls(row.subject, row.detail.partition(": ")[0].removeprefix("until "))  # its time holds no ": "

    def text(self) -> str:
        scope = PAUSE_SCOPE.get(self.cause)
        return (
            f"by {PAUSE_CAUSES.get(self.cause, self.cause)} until {self.until}{'' if scope is None else f' ({scope})'}"
        )

    def record(self) -> dict[str, object]:
        return {"cause": self.cause, "until": self.until}


def session_shown(session: str, item: str | None) -> str:
    """`session <id8> on <item>`, as the gate line names a session"""
    return f"session {session[:SESSION_SHOWN]} on {item or 'item not recorded'}"


def live_shown(live: LiveRecord) -> str:
    """S-116-17: `<n> of <M> sessions: session <id8> on <item>, ...`, the newest first"""
    named = ", ".join(session_shown(s.running.session, s.running.item) for s in live.sessions)
    return f"{len(live.sessions)} of {live.cap} sessions: {named or 'no session runs'}"


def redacted_cause(recorded: str) -> str:
    """#1672: a dead session's recorded cause with what looks like a secret redacted. In a last
    line the gate cut at LAST_LINE_CUT, a cut word of letters and digits is redacted too: a
    key's start, too short there to look like one, would otherwise show"""
    if len(recorded) == LAST_LINE_CUT:
        recorded = CUT_WORD.sub("[redacted]…", recorded)
    return excerpt(recorded)


def shown_cause(cause: str) -> str:
    """#1672: a dead session's cause on the text line, cut to CAUSE_SHOWN with an ellipsis"""
    return cause if len(cause) <= CAUSE_SHOWN else cause[: CAUSE_SHOWN - 1] + "…"


class NoTickReason(StrEnum):
    """S-091-10: why no tick is recorded, as this host's launchd shows it"""

    NO_LAUNCHD = "no_launchd"  # this host has no launchd: the gate may run on another one
    NO_JOB = "no_job"  # no gate job on this host: intended when the gate runs elsewhere
    NOT_LOADED = "not_loaded"  # the job is installed and launchd doesn't run it: broken
    NEVER_TICKED = "never_ticked"  # the job is loaded and has never written a tick: broken


NO_TICK_SHOWN = {
    NoTickReason.NO_LAUNCHD: "no launchd on this host: the gate may run on another host",
    NoTickReason.NO_JOB: "no launchd job on this host: the gate may run on another host",
    NoTickReason.NOT_LOADED: "launchd job installed but not loaded",
    NoTickReason.NEVER_TICKED: "launchd job loaded, never ticked",
}


@dataclass(frozen=True, slots=True)
class NoTick:
    """S-091-10, S-091-11: why no tick is recorded, with the fix `shipmill factory` gives"""

    reason: NoTickReason
    fix: str | None


def read_no_tick(repo: str, home: Path, platform: str, run: StateRunner, uid: int, command: str) -> NoTick:
    """S-091-10: the launchd job as `shipmill factory`'s gate check reads it (its file, then
    `launchctl print`), read only when no tick is recorded; a gate on another host leaves no
    trace here, so no job reads as possibly elsewhere, not as down"""
    if platform != "darwin":
        return NoTick(NoTickReason.NO_LAUNCHD, None)
    plist = status.job_plist(repo, home)
    if not plist.is_file():
        return NoTick(NoTickReason.NO_JOB, no_job_fix(repo, command))
    if status.launchctl_printed(repo, uid, run) is None:
        return NoTick(NoTickReason.NOT_LOADED, status.load_fix(uid, plist))
    return NoTick(NoTickReason.NEVER_TICKED, f"{command} factory")


@dataclass(frozen=True, slots=True)
class GateState:
    """S-091-2, S-091-3: the gate line's parts, each read on its own"""

    configured: bool
    tick: TickRecord | None = None
    tick_error: str | None = None
    running: Session | None = None
    running_error: str | None = None
    result: LastResult | None = None
    result_error: str | None = None
    landed: Landed | None = None
    no_tick: NoTick | None = None  # S-091-10: read only when tick.json is absent
    dead: Session | None = None  # #1668: the session a SESSION_DEAD tick names, with its item when gate.json's
    cause: str | None = None  # #1672: why dead died, as its tick recorded it, redacted; None: none recorded
    pause: Pause | None = None  # #1672, #2509: what pauses the gate while it holds, from its GATE_PAUSED row
    live: LiveRecord | None = None  # S-116-17: the live sessions tick.json names above max_sessions 1; None: none

    @property
    def fix(self) -> str | None:
        """S-091-10: the fix for why no tick is recorded, a line of its own under the gate's"""
        return None if self.no_tick is None else self.no_tick.fix

    def text(self, now: dt.datetime) -> str:
        if not self.configured:
            return f"none: no [agents] in {CONFIG_PATH}"
        if self.tick_error is not None:
            tick = f"unread {TICK}: {self.tick_error}"
        elif self.tick is None:
            why = "" if self.no_tick is None else f" ({NO_TICK_SHOWN[self.no_tick.reason]})"
            tick = f"no tick recorded{why}"
        else:
            tick = f"{self.tick.action} {ago(now - self.tick.at)} ago"
            if self.pause is not None:
                tick = f"{tick} {self.pause.text()}"
        if self.running_error is not None:
            running = f"unread {RECORD}: {self.running_error}"
        elif self.live is not None:  # S-116-17: each live session, and how many of max_sessions run
            running = live_shown(self.live)
        elif self.running is None:
            running = "no session runs"
        else:
            running = session_shown(self.running.session, self.running.item)
        if self.dead is not None:  # #1668: the dead session by its own id, apart from the one started after it
            died = f"session {self.dead.session[:SESSION_SHOWN]} ended dead"
            if self.running is not None and self.live is None:
                running = f"{died}, then the gate started {running}"
            else:
                running = f"{died}{'' if self.dead.item is None else f' on {self.dead.item}'}; {running}"
        if self.result_error is not None:
            result = f"unread {LAST_RESULT}: {self.result_error}"
        elif self.result is None:
            result = "no session has ended with a result yet"
        else:
            found = self.result
            result = f"last result {ago(now - found.at)} ago (session {found.session[:SESSION_SHOWN]} on {found.item})"
        landed = (
            f"no landed pull request in the last {LANDED} commits"
            if self.landed is None
            else f"last landed #{self.landed.number} {ago(now - self.landed.at)} ago"
        )
        lead = f"{tick}: {running}" if self.tick is not None else f"{tick}; {running}"
        cause = "" if self.cause is None else f"; cause: {shown_cause(self.cause)}"  # last: it may hold "; "
        return f"{lead}; {result}; {landed}{cause}"

    def record(self) -> dict[str, object]:
        if not self.configured:
            return {"configured": False}
        tick = None if self.tick is None else {"at": self.tick.at.isoformat(), "action": self.tick.action}
        return {
            "configured": True,
            "tick": tick,
            "tick_error": self.tick_error,
            "no_tick_reason": None if self.no_tick is None else self.no_tick.reason.value,
            "no_tick_fix": self.fix,
            "running": None if self.running is None else self.running.record(),
            "running_error": self.running_error,
            "dead": None if self.dead is None else self.dead.record(),
            "cause": self.cause,
            "pause": None if self.pause is None else self.pause.record(),
            "result": None if self.result is None else self.result.record(),
            "result_error": self.result_error,
            "landed": None if self.landed is None else self.landed.record(),
        } | live_keys(self.live)  # S-116-17: tick.json's live and max_sessions, only above max_sessions 1


def read_gate_state(
    state: Path, configured: bool, landed: Landed | None, no_tick: Callable[[], NoTick] | None = None
) -> GateState:
    """S-091-2, S-091-3: tick.json, the running session (tick.json's, or gate.json's for a tick
    that launched one), and last-result.json, each file's error its own part's (D-55); without
    tick.json, why there is none, from no_tick (S-091-10). A SESSION_DEAD tick's dead session
    is the one its reason names (#1668): gate.json's launch runs only when it is another, the
    one the gate started after it. Its cause is the one the reason records (#1672), never
    shown with what looks like a secret: the gate keeps the log's last line as it was written"""
    if not configured:
        return GateState(False)
    tick = tick_error = running = running_error = result = result_error = dead = None
    try:
        tick = load_tick(state / TICK)
    except CHECK_FAILURES as exc:
        tick_error = first_line(exc)
    named = cause = None
    if tick is not None and tick.action == Action.SESSION_DEAD.value:
        named = DEAD_NAMED.match(tick.reason)
        if named is None:  # never pair gate.json's session with a death nobody is named for
            tick_error = f"{Action.SESSION_DEAD.value} names no dead session in its reason: {tick.reason[:100]!r}"
            tick = None
        else:
            try:
                recorded = dead_cause(tick.reason)
            except CHECK_FAILURES as exc:  # a reason the gate didn't write: tick.json's error (D-55)
                tick_error, tick, named = first_line(exc), None, None
            else:
                cause = None if recorded is None else redacted_cause(recorded)
    if tick is not None and tick.action in RUNS and tick.running is not None:
        running = Session(tick.running.session, tick.running.item)
    elif tick is not None and tick.action in LAUNCHES:
        try:
            launch = load_launch(state / RECORD)
            running = None if launch is None else Session(launch.session, launch.item)
        except CHECK_FAILURES as exc:
            running_error = first_line(exc)
    if named is not None and running is not None and running.session == named.group(1):
        dead, running = running, None  # no session followed it (DEAD_STREAK held its item)
    elif named is not None:
        dead = Session(named.group(1), None)
    try:
        result = load_last_result(state / LAST_RESULT)
    except CHECK_FAILURES as exc:
        result_error = first_line(exc)
    why = None if tick is not None or tick_error is not None or no_tick is None else no_tick()
    live = None if tick is None else tick.live  # S-116-17: as the last tick left them
    return GateState(
        True, tick, tick_error, running, running_error, result, result_error, landed, why, dead, cause, live=live
    )


LANDED_QUERY = (
    "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
    f" defaultBranchRef {{ target {{ {HISTORY} }} }} }} }}"
)


def read_landed(repo: str, run: StateRunner) -> Landed | None:
    """S-091-2: the newest merged pull request of the default branch's last LANDED commits,
    as the gate's change check reads it (S-048-21)"""
    owner, _, name = repo.partition("/")
    cmd = ["gh", "api", "graphql", "-f", f"query={LANDED_QUERY}", "-F", f"owner={owner}", "-F", f"name={name}"]
    text = gh_read(cmd, run, "gh api graphql (the default branch's last landed pull request)")
    try:
        default = json.loads(text)["data"]["repository"]["defaultBranchRef"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ReleaseError(f"gh api graphql printed {text[:300]!r} for the default branch") from exc
    if not isinstance(default, dict):
        raise ReleaseError(f"gh api graphql printed no default branch for {repo}: {text[:300]}")
    return last_landed(default)


@dataclass(frozen=True, slots=True)
class Summary:
    repo: str
    gate: GateState
    issues: int
    pulls: int
    split: Split

    def text(self, now: dt.datetime) -> str:
        lines = [f"{self.repo}: {counted(self.issues, 'open issue')}, {counted(self.pulls, 'pull request')}"]
        lines.append(f"  {'gate':<{WIDTH}}  {self.gate.text(now)}")
        if self.gate.fix is not None:
            lines.append(f"  {'':<{WIDTH}}  fix: {self.gate.fix}")
        for holder, label in LINES:
            issues, pulls = self.split.issues.get(holder, ()), self.split.pulls.get(holder, ())
            parts = [counted(len(ns), what) for ns, what in ((issues, "issue"), (pulls, "pull request")) if ns]
            lines.append(f"  {label:<{WIDTH}}  {', '.join(parts) or 'none'}")
        if self.split.unlabelled is not None and any(self.split.unlabelled):  # S-123-10
            issues, pulls = self.split.unlabelled
            parts = [counted(len(ns), what) for ns, what in ((issues, "issue"), (pulls, "pull request")) if ns]
            lines.append(f"  {UNLABELLED:<{WIDTH}}  {', '.join(parts)}")
        return "\n".join(lines) + "\n"

    def record(self, now: dt.datetime) -> dict[str, object]:
        """S-091-8, S-091-13: the summary's parts, and `text`, what text(now) prints"""
        return {
            "repo": self.repo,
            "gate": self.gate.record(),
            "totals": {"issues": self.issues, "pulls": self.pulls},
            "split": self.split.record(),
            "text": self.text(now),
        }


def counted(count: int, what: str) -> str:
    return f"{count} {what}{'' if count == 1 else 's'}"


def summarize_labels(repo: str, listing: Listing, gate: GateState) -> Summary:
    """S-123-10: the summary from one list read: its totals and its split"""
    pulls = sum(1 for i in listing.items.values() if i.pull)
    return Summary(repo, gate, len(listing.items) - pulls, pulls, split_labels(listing))


def summarize(facts: Facts, gate: GateState, found: Split) -> Summary:
    """The summary; the gate names its pause from the first GATE_PAUSED row, the one `shipmill
    queue` and `status --item` read (#1672), whatever its last tick was: a QUIET tick falls
    between two PAUSED ones while the pause holds, and the row is there only while it holds,
    since watch_state.py gives none for a lifted pause or one whose time has passed (#2509)"""
    issues = sum(1 for i in facts.issues if i.state not in CLOSED_STATES and not i.closed)
    if gate.tick is not None:
        paused = next((r for r in facts.rows if r.state == GATE_PAUSED), None)
        gate = gate if paused is None else replace(gate, pause=Pause.of(paused))
    return Summary(facts.repo, gate, issues, len(facts.pulls), found)
