"""Spec 169 section 6 (S-169-21): the types of the gate's records, the files a gate keeps in its
state folder and every read of a gate goes by, lifted from the modules that wrote them, each of
which imports its names back:

- the tick, `tick.json`: `TickRecord` with what it holds, and `TickSeen`, the part `items show` reads
- the ticks, `ticks.jsonl`: `TickLine` with its sessions (`Launched`) and waits (`Wait`)
- the sessions, `sessions.jsonl`: `SessionEnd`, with `Unpushed`
- the handed list, `handed.json`: `Handed`, a `Hand` per key

A type's `record()` is its JSON form, which `shipmill gate --json` and `shipmill history --json`
print too; the files' names, their keys' checks, and reading and writing them are
`store.gate_records`. Like the rest of `domain` it reads no clock, file or environment.
"""

import datetime as dt
import enum
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol, Self

from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.domain.grammar import FULL_OID, SUBJECT_KEY, names_number
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.state import StateName
from shipmill.domain.items.step import Step
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.version import Version

ORIGIN = "origin"  # the remote a catch-up reads, `host.git.REMOTE`, which this layer can't import


# -- handed.json: the handed list -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Head:
    """A pull request's head SHA and its check rollup state (None: no checks), as the change
    check read it"""

    sha: str
    rollup: str | None


class End(enum.StrEnum):
    """How a handed session ended, read from its stream-json log once it is gone (spec 089,
    D-100): ok, its last `result` has is_error false; limit, a usage limit stopped it; auth, its
    credential was refused; error, anything else. Spec 095 (D-112) reads an ok one's failed tool
    calls first: github_limit, GitHub's rate limit stopped them; disk, the disk was full. A denied
    tool call is no end (D-113), save no_github: the log holds a GitHub call, each answered one
    failed and none reading GitHub's rate limit, read after github_limit and before disk
    (S-095-9, D-147). #2493: network, a session whose result is an error, or that has none,
    with a network failure in a failed git, gh, or shipmill call of its tail, or in Claude Code's
    own error (D-183); one whose result is ok retried it, and reads ok"""

    OK = "ok"
    LIMIT = "limit"
    AUTH = "auth"
    ERROR = "error"
    GITHUB_LIMIT = "github_limit"
    DISK = "disk"
    NO_GITHUB = "no_github"
    NETWORK = "network"


# spec 089 (S-089-11): an item whose session ended error is handed again after these delays, one
# per error end in a row on it; the end after the last holds it for retry_hours, as DEAD_STREAK
BACKOFF = (dt.timedelta(minutes=15), dt.timedelta(hours=1), dt.timedelta(hours=4))


@dataclass(frozen=True, slots=True)
class WaitedItem:
    """What GitHub says of a waited item: when it was last updated, whether it is closed, and,
    for a closed one, when it closed (S-137-6; a merged pull request's closedAt is its merge),
    None for an open one"""

    updated: dt.datetime
    closed: bool
    closed_at: dt.datetime | None = None

    def __post_init__(self) -> None:
        if self.closed_at is not None and not self.closed:
            raise ValueError(f"an open waited item has no closedAt, got {self.closed_at.isoformat()}")


WAKE = "idle"  # a hand's wake in handed.json: why the gate handed its subject on time (spec 092)


@dataclass(frozen=True, slots=True)
class Hand:
    """One hand in handed.json: the session it went to, and when; for a pull request subject
    the head it had then (spec 061); idle once a walk past retry_hours found nothing changed on
    its subject since; ended, how its session ended, None while it runs (spec 089); errors, the
    error ends in a row on its key, carried to the hand that replaces it, and until, when an
    error end's backoff hands it again, in place of retry_hours (S-089-11); waits, on an idle
    hand alone, the item its subject's newest waits-on marker by the bot named when the walk
    marked it idle (spec 092); wake, the hand of a subject handed once more because its idle
    hand was due (S-092-5), which is never due again, idle or not (S-092-7)"""

    session: GateSession
    at: dt.datetime
    head: Head | None = None
    idle: bool = False
    ended: End | None = None
    errors: int = 0
    until: dt.datetime | None = None
    waits: ItemRef | None = None
    wake: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.errors, bool) or not isinstance(self.errors, int) or self.errors < 0:
            raise ValueError(f"errors must be a count, got {self.errors!r}")
        if self.until is not None and (self.ended is not End.ERROR or self.errors < 1):
            raise ValueError("only a hand whose session ended error is held until a time")
        if self.waits is not None and not self.idle:
            raise ValueError("only an idle hand waits on an item")

    def due(self, now: dt.datetime, idle_days: int, read: Mapping[ItemRef, WaitedItem]) -> bool:
        """Spec 092 (S-092-6): an idle hand idle_days (not 0) or more old, save one whose waits
        names an item not read as closed (open, or unread), which waits on that item instead,
        whatever its age; one whose waits names a closed item is due as one without waits. A
        hand with wake is never due: a subject is handed on time once per idle stretch (S-092-7)"""
        at = self.due_at(idle_days, read)
        return at is not None and now >= at

    def due_at(self, idle_days: int, read: Mapping[ItemRef, WaitedItem]) -> dt.datetime | None:
        """When due reads true (#4028); None when no time does it, as for a hand that isn't idle"""
        if not self.idle or self.wake or idle_days == 0:
            return None
        if self.waits is not None and ((item := read.get(self.waits)) is None or not item.closed):
            return None
        return self.at + dt.timedelta(days=idle_days)

    def record(self) -> dict[str, object]:
        found: dict[str, object] = {"session": self.session, "at": self.at.isoformat()}
        if self.head is not None:
            found |= {"head": self.head.sha, "rollup": self.head.rollup}
        found |= {"idle": True} if self.idle else {}
        found |= {} if self.waits is None else {"waits": str(self.waits)}
        found |= {"wake": WAKE} if self.wake else {}
        found |= {} if self.ended is None else {"ended": self.ended.value}
        found |= {"errors": self.errors} if self.errors else {}
        return found | ({} if self.until is None else {"until": self.until.isoformat()})

    def within(self, now: dt.datetime, retry: dt.timedelta) -> bool:
        """The hand still holds its key: until its backoff's until, else retry_hours after at"""
        return now < self.retried(retry)

    def retried(self, retry: dt.timedelta) -> dt.datetime:
        """When its key is handed again: its backoff's until, else retry_hours after at"""
        return self.until if self.until is not None else self.at + retry

    def backed_off(self, died: dt.datetime, retry: dt.timedelta) -> Hand:
        """Its session ended error at died (S-089-11): one more in the run, held for the next
        delay of BACKOFF after the death, or for retry_hours once the run is past it"""
        errors = self.errors + 1
        delay = BACKOFF[errors - 1] if errors <= len(BACKOFF) else retry
        return replace(self, errors=errors, until=died + delay, idle=False, waits=None)


# ends that drop their hand and count no attempt: the wait is the credential's pause (S-089-4), the
# host's (S-095-4), or the host's network pause (#2493)
CAUSED = frozenset({End.LIMIT, End.AUTH, End.GITHUB_LIMIT, End.DISK, End.NETWORK})


@dataclass(frozen=True, slots=True)
class Handed:
    """handed.json, in the gate's state directory beside cursor.json (D-58, N-2): a JSON object
    of hands, each a key and an object.

    The key is an item's fingerprint (S-046-13) for an item of tier 1, 2, 5, or 7, or one with
    no subjects; for an item of tier 3, 4, or 6 it is one subject, `<kind> #<N>`, such as
    `ISSUES VERIFY_DUE #842` or `PRS_OPEN #12` (spec 061). The object holds `session` (the id of
    the session handed it) and `at` (when, an ISO 8601 time with its offset); a pull request
    subject's also `head` (its head SHA) and `rollup` (its head's check rollup state, or null
    with no checks) from the change check; `"idle": true` once a walk past retry_hours found
    its subject unchanged since `at` (absent otherwise), with `waits`, `<owner/repo>#<N>`, when
    its subject's newest waits-on marker by the bot named an item then (spec 092; absent
    otherwise, and on every hand without idle); `"wake": "idle"` on a subject's hand when the
    gate handed it because its idle hand was due after [agents] idle_days (spec 092; absent
    otherwise, and kept when it turns idle); and `ended`, how its session ended (ok,
    limit, auth, error, github_limit, disk, no_github, or network), once a tick found the session gone
    (absent while it runs, spec 089, spec 095).
    It is a cache of the gate's own launches: deleted, every subject reads not taken and is
    handed once more"""

    hands: Mapping[str, Hand] = field(default_factory=dict)

    def with_hands(self, hands: Mapping[str, Hand]) -> Self:
        """The list with these hands, of the class it is: the walk's own judges its items too"""
        return replace(self, hands=hands)

    def expired(self, now: dt.datetime, retry: dt.timedelta) -> bool:
        """An entry whose retry_hours ran out: a change on the gate's side (S-046-2); an idle
        hand is none, as a change to its subject shows in the change check itself (spec 061)"""
        return any(not h.within(now, retry) and not h.idle for h in self.hands.values())

    def kept(self, now: dt.datetime, retry: dt.timedelta) -> Self:
        """After a walk that read every tier and handed nothing: the hands within retry, and the
        idle ones, which stay past it (spec 061). A hand whose session ended error drops past its
        hold too: the walk met its key and didn't hand it, so it is no item's now (a pull request
        under observe), and kept, its expiry would make every tick walk (S-089-11)"""
        return self.with_hands({k: h for k, h in self.hands.items() if h.within(now, retry) or h.idle})

    def stopped(self, now: dt.datetime, retry: dt.timedelta) -> Self:
        """After a walk that stopped at an item: as kept, and every subject's hand, since the
        walk didn't meet the items after it to find them idle or changed"""
        return self.with_hands(
            {
                k: h
                for k, h in self.hands.items()
                if h.within(now, retry) or SUBJECT_KEY.fullmatch(k) is not None or h.ended is End.ERROR
            }
        )

    def without(self, session: str) -> Self:
        """A dead session's handing doesn't count (S-046-15)"""
        return self.with_hands({k: h for k, h in self.hands.items() if h.session != session})

    def due(self, now: dt.datetime, idle_days: int, read: Mapping[ItemRef, WaitedItem]) -> bool:
        """Spec 092 (S-092-5): an idle hand due after idle_days, a change on the gate's side"""
        return any(h.due(now, idle_days, read) for h in self.hands.values())

    def carrying(self, session: str, errors: int) -> Self:
        """The hands of session whose end isn't recorded yet carry at least errors error ends
        before it: the run gate.json's launch held, as a launch recorded it before spec 089 kept
        the run on the hands (S-089-11)"""
        return self.with_hands(
            {
                k: replace(h, errors=max(h.errors, errors)) if h.session == session and h.ended is None else h
                for k, h in self.hands.items()
            }
        )

    def errors(self, key: str) -> int:
        """The run of error ends a new hand of key carries from the one it replaces (S-089-11)"""
        hand = self.hands.get(key)
        return 0 if hand is None else hand.errors

    def ending(self, end: Callable[[str], End | None]) -> Self:
        """Spec 089 (S-089-2): once no session of the gate runs, each hand without an end
        records its session's, read once per session by end; a hand with one keeps it, and one
        whose session end can't read (None, an interactive one's) stays without"""
        ends: dict[str, End | None] = {}
        for hand in self.hands.values():
            if hand.ended is None and hand.session not in ends:
                ends[hand.session] = end(hand.session)
        return self.with_hands(
            {k: h if h.ended is not None else replace(h, ended=ends[h.session]) for k, h in self.hands.items()}
        )

    def settled(self, recorded: Iterable[str], died: Callable[[Hand], dt.datetime], retry: dt.timedelta) -> Self:
        """Spec 089: a hand whose session ended limit or auth drops, as one that ended github_limit
        or disk does (S-095-2), whichever session gate.json
        names by then (S-089-4), and whichever tick recorded its end: one saved with it, as
        0.167.0's capped run of limit ends did, drops on the next (#1602). On the tick that
        records the ends of these keys, one that ended error is held for its backoff, the next
        delay of its run after its session's end (died, S-089-11), and one that ended ok ends its
        run; an error or ok hand whose end an earlier tick recorded stays as that tick left it"""
        fresh = set(recorded)
        found: dict[str, Hand] = {}
        for k, h in self.hands.items():
            if h.ended in CAUSED:
                continue
            if k not in fresh or h.ended is None:
                found[k] = h
            elif h.ended is End.ERROR:
                found[k] = h.backed_off(died(h), retry)
            else:
                found[k] = replace(h, errors=0)
        return self.with_hands(found)

    def marked(self, found: Mapping[str, ItemRef | None]) -> Self:
        """These hands marked idle, each with the item its subject waits on, if any (spec 092)"""
        return self.with_hands(
            {k: replace(h, idle=True, waits=found[k]) if k in found else h for k, h in self.hands.items()}
        )

    def unmarked(self, keys: Iterable[str]) -> Self:
        """These hands no longer marked idle, nor waiting on an item"""
        busy = set(keys)
        return self.with_hands(
            {k: replace(h, idle=False, waits=None) if k in busy else h for k, h in self.hands.items()}
        )

    def waiting(self) -> list[ItemRef]:
        """Spec 092: the items the idle hands' waits name, each once, for the change check"""
        return sorted({h.waits for h in self.hands.values() if h.waits is not None}, key=lambda w: (w.repo, w.number))

    def stirred(self, read: Mapping[ItemRef, WaitedItem]) -> list[str]:
        """Spec 092 (S-092-3): the idle hands whose waits names an item updated after the hand's
        at, as the change check read it; an item it read no answer for (null) stirs none"""
        return [
            k
            for k, h in self.hands.items()
            if h.waits is not None and (item := read.get(h.waits)) is not None and item.updated > h.at
        ]


# -- tick.json: what a tick read and did ------------------------------------------------------------


NO_APP = "no [agents] app_id"  # the why of a tick that reads as the host because no App is configured


class Reader(enum.StrEnum):
    """Whose budget a tick's reads draw on"""

    APP = "app"
    HOST = "host"


@dataclass(frozen=True, slots=True)
class ReadsAs:
    """Whose budget a tick's reads drew on (spec 093, What the tick records): the App's, with no
    why, or the host's, with why: no [agents] app_id, a product repo of another owner, or the
    mint's error's first line"""

    identity: Reader
    why: str | None = None

    def __post_init__(self) -> None:
        if self.identity is Reader.APP and self.why is not None:
            raise ValueError("reads_as app has no why")
        if self.identity is Reader.HOST and not self.why:
            raise ValueError("reads_as host must say why")

    @property
    def fell_back(self) -> bool:
        """S-093-9: an App is configured, yet the reads went as the host"""
        return self.identity is Reader.HOST and self.why != NO_APP

    def record(self) -> dict[str, object]:
        return {"identity": self.identity.value, "why": self.why}


# The oldest release the gate re-executes into: the first whose load_tick ignores a tick.json key
# it doesn't know. Every release before it refuses one (switched, and sweep and phases up to
# 0.277.x), so a re-exec into it would fail every tick after the first that wrote such a key
SWITCH_FLOOR = Version(0, 286, 0)


@dataclass(frozen=True, slots=True)
class Switch:
    """A tick's switch to the plugin's version: the version the gate started as (source), the
    one a session in its checkout loads (target), and why the re-exec didn't happen, the tick
    then running on source (error); with no error, the tick runs on target"""

    source: Version
    target: Version
    error: str | None = None

    @property
    def below_floor(self) -> bool:
        """The re-exec refused because the plugin's version is below SWITCH_FLOOR: a release that
        refuses a tick.json key it doesn't know reads that tick.json, so tick.json leaves it out"""
        return self.error is not None and self.target < SWITCH_FLOOR

    def line(self) -> str:
        if self.error is not None:
            return (
                f"plugin version: the gate couldn't re-execute from {self.source} to {self.target}, the plugin's;"
                f" this tick runs on {self.source}: {self.error}"
            )
        return f"plugin version: the gate re-executed from {self.source} to {self.target}, the plugin's"

    def record(self) -> dict[str, object]:
        return {"from": str(self.source), "to": str(self.target), "error": self.error}


class How(enum.StrEnum):
    """How a catch-up moves the branch"""

    # the values stay what tick.json has recorded since #886
    FETCH = "fetch"  # checked out nowhere: `git update-ref` moves the ref alone
    PULL = "pull"  # checked out in the main checkout, clean: `git -C <checkout> merge --ff-only`


@dataclass(frozen=True, slots=True)
class CatchUp:
    """What a tick's catch-up did: the branch, how many commits it was behind origin's, and how
    it moved (None: it moved nothing, being up to date, ahead, diverged, dirty, or checked out
    elsewhere); error, a git failure's first line, which changes nothing else in the tick. On a
    dry run, how is what a real tick would do, and nothing moved"""

    branch: str | None
    behind: int = 0
    how: How | None = None
    error: str | None = None

    def line(self, dry_run: bool) -> str | None:
        if self.error is not None:
            return f"catch-up failed: {self.error}"
        if self.how is None or self.branch is None:
            return None
        commits = f"{self.behind} commit{'' if self.behind == 1 else 's'}"
        verb = "would catch up" if dry_run else "catch-up"
        return f"{verb}: {self.branch} {commits} → {ORIGIN}/{self.branch}"

    def record(self) -> dict[str, object]:
        how = None if self.how is None else self.how.value
        return {"branch": self.branch, "behind": self.behind, "how": how, "error": self.error}


LANDED = 10  # the default branch's newest commits whose merged pull requests the change check reads (spec 048)


@dataclass(frozen=True, slots=True)
class Landed:
    """A pull request merged into the default branch, and when. title, shown text never compared, is as the change
    check read it: no record holds it, since an older release refuses a key it doesn't know there, so one read back
    has none (#3948: landed.json keeps it)"""

    number: int
    at: dt.datetime
    title: str | None = field(default=None, repr=False, compare=False)

    def record(self) -> dict[str, object]:
        return {"number": self.number, "at": self.at.isoformat()}


@dataclass(frozen=True, slots=True)
class Flight:
    """What the change check read of the work in flight (spec 048): the open non-draft pull
    requests whose head is in the repo, by their head's check rollup (waiting on CI, waiting to
    land, failing CI), and the newest merged among the default branch's last LANDED commits.
    with_person: the ones that are a person's item with an assignee, each with its assignees'
    logins (#853): they wait on that person, not on CI or a session. drafts: the open drafts
    whose head is in the repo, whoever opened them (#914), so a tick never reads "no open pull
    request" while one is open. decision: the ones labelled needs-decision, and conflicting: the
    ones that conflict with default_branch, the default branch's name (#2131): they wait on an
    answer or a rebase, whatever their rollup says"""

    ci: tuple[int, ...] = ()
    landing: tuple[int, ...] = ()
    failing: tuple[int, ...] = ()
    landed: Landed | None = None
    with_person: tuple[tuple[int, tuple[str, ...]], ...] = ()
    drafts: tuple[int, ...] = ()
    decision: tuple[int, ...] = ()
    conflicting: tuple[int, ...] = ()
    default_branch: str | None = None


@dataclass(frozen=True, slots=True)
class Backoff:
    """A due sweep a tick skipped for the back-off (S-112-16): until when, after how many failures"""

    until: dt.datetime
    count: int

    def record(self) -> dict[str, object]:
        return {"until": self.until.isoformat(), "count": self.count}

    def line(self) -> str:
        return f"sweep backs off until {self.until.astimezone(dt.UTC):%H:%M} UTC after {self.count} failures"


NOT_TAKEN = "not_taken"  # tick.json's, `shipmill gate --json`'s, and a walk's ticks.jsonl line's key
NOT_TAKEN_NAMED = 5  # the issues on the maintainer a decision line names before it counts the rest
NOT_TAKEN_JOURNAL = 50  # the not-taken issues a ticks.jsonl line keeps, so a walk's line stays near 2 KB


@dataclass(frozen=True, slots=True)
class Waits:
    """#2486: one open issue a walk can't take: its number, its triage state, one the state
    table places in no tier, so no tier's read prints a row the walk may hand, the holder
    triage_state.py's one rule gives it (#2485, S-094-4), and its state's step"""

    number: int
    state: StateName
    holder: Holder
    step: Step | None

    def record(self) -> dict[str, object]:
        step = None if self.step is None else str(self.step)
        return {"number": self.number, "state": self.state, "holder": str(self.holder), "step": step}


def age(span: dt.timedelta) -> str:
    """How long ago, as a decision line says it: `15 min`, `3 h`, `2 d`"""
    minutes = max(0, int(span.total_seconds() // 60))
    if minutes < 120:
        return f"{minutes} min"
    hours = minutes // 60
    return f"{hours} h" if hours < 48 else f"{hours // 24} d"


@dataclass(frozen=True, slots=True)
class NotTaken:
    """#2486: the open issues a walk can't take, from the newest tier 6 read's readings
    (snapshot.json, spec 103 Part 3), each with its state, holder, and step, by number, and at,
    when that read was made. A report: no walk reads it, so it never decides a hand (D-154)"""

    at: dt.datetime
    issues: tuple[Waits, ...]

    def record(self) -> dict[str, object]:
        """tick.json's and `--json`'s not_taken: every issue, count saying how many"""
        return {"at": self.at.isoformat(), "count": len(self.issues), "issues": [w.record() for w in self.issues]}

    def journal(self) -> dict[str, object]:
        """A walk's ticks.jsonl line's not_taken: record with the first NOT_TAKEN_JOURNAL issues
        alone, count saying how many there are, so a line stays bounded"""
        shown = self.issues[:NOT_TAKEN_JOURNAL]
        return {"at": self.at.isoformat(), "count": len(self.issues), "issues": [w.record() for w in shown]}

    def line(self, now: dt.datetime) -> str | None:
        """What a decision line ends with: `waiting: 2 on you (#12, #15), 1 blocked`, the issues
        the maintainer holds named, up to NOT_TAKEN_NAMED, and the rest counted by state; with
        `, read <age> ago` after `waiting` when the read is older than the tick (now). None
        when no issue waits"""
        if not self.issues:
            return None
        yours = [w.number for w in self.issues if w.holder is Holder.MAINTAINER]
        parts = []
        if yours:
            named = ", ".join(f"#{n}" for n in yours[:NOT_TAKEN_NAMED])
            more = f", and {len(yours) - NOT_TAKEN_NAMED} more" if len(yours) > NOT_TAKEN_NAMED else ""
            parts.append(f"{len(yours)} on you ({named}{more})")
        rest = Counter(w.state for w in self.issues if w.holder is not Holder.MAINTAINER)
        parts += [f"{count} {state.lower().replace('_', ' ')}" for state, count in sorted(rest.items())]
        read = "" if self.at >= now else f", read {age(now - self.at)} ago"
        return f"waiting{read}: {', '.join(parts)}"


class Action(enum.Enum):
    HELD = "HELD"  # an open shipmill-hold issue stops every launch (D-15)
    QUIET = "QUIET"  # nothing needs an agent
    RUNNING = "RUNNING"  # a session is still working
    STALLED = "STALLED"  # a headless session's log was silent for stall_minutes: the gate stops it (spec 048)
    WAITING = "WAITING"  # a session waits on the user
    UNCHANGED = "UNCHANGED"  # the same findings already got a session
    CLAUDE_AUTH = "CLAUDE_AUTH"  # Claude Code can't authenticate on this host: no session starts (#500)
    GITHUB_AUTH = "GITHUB_AUTH"  # the identity sessions write as can't reach the repo: no session starts (spec 048)
    PLUGIN_MISSING = "PLUGIN_MISSING"  # no install of the plugin applies: no headless session starts (#3739)
    SESSION_DEAD = "SESSION_DEAD"  # the last session ended dead, and another starts (#500)
    PAUSED = "PAUSED"  # a usage limit or a refused credential pauses the sessions' credential (spec 089)
    LAUNCH = "LAUNCH"


ERROR = "ERROR"  # tick.json's action for a tick a ReleaseError ended (S-048-9)


@dataclass(frozen=True, slots=True)
class Running:
    """The session a RUNNING or STALLED tick waits on, as `shipmill gate --json` prints it
    (S-048-16): item and minutes are None for a session the gate didn't launch, item for a
    gate.json written before spec 048, and log_grew, the minutes since its log's last write,
    for an interactive session, which has no log the gate writes"""

    session: str
    item: str | None
    minutes: int | None
    log_grew: int | None

    def record(self) -> dict[str, object]:
        return {"session": self.session, "item": self.item, "minutes": self.minutes, "log_grew": self.log_grew}


@dataclass(frozen=True, slots=True)
class LiveRunning:
    """Spec 116 (S-116-16): one live session as tick.json's and `shipmill gate --json`'s live
    list holds it: running's own keys (S-048-16) and worktree, the session's own worktree, None
    for a launch that started in the gate's checkout, as one at max_sessions 1 did"""

    running: Running
    worktree: str | None

    def record(self) -> dict[str, object]:
        return self.running.record() | {"worktree": self.worktree}


@dataclass(frozen=True, slots=True)
class LiveRecord:
    """Spec 116 (S-116-16): the gate's live sessions, the newest first, and [agents]
    max_sessions as the tick read it; tick.json and `shipmill gate --json` carry them only for a
    gate.json written above max_sessions 1 (its live key)"""

    sessions: tuple[LiveRunning, ...]
    cap: int

    def __post_init__(self) -> None:
        if isinstance(self.cap, bool) or not isinstance(self.cap, int) or self.cap < 1:
            raise ValueError(f"max_sessions must be a positive integer, got {self.cap!r}")


def ago(span: dt.timedelta) -> str:
    """How long ago, as `shipmill status` says it: minutes, then hours, then days"""
    minutes = int(span.total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 0)} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} h"
    return f"{minutes // (24 * 60)} days"


@dataclass(frozen=True, slots=True)
class LastResult:
    """last-result.json (spec 048): the last session that ended with a result, the item it was
    handed (its brief() line), and when it ended"""

    session: GateSession
    item: ItemLine
    at: dt.datetime

    def record(self) -> dict[str, object]:
        return {"session": self.session, "item": self.item, "at": self.at.isoformat()}


def counted_pulls(numbers: Sequence[int], one: str, many: str) -> str:
    """`2 wait on CI (#771, #773)`, its verb agreeing with how many"""
    return f"{len(numbers)} {one if len(numbers) == 1 else many} ({', '.join(f'#{n}' for n in numbers)})"


class HandWhy(enum.StrEnum):
    """S-138-11: why a handed pull request waits: its hand's retry_hours or backoff (retry), its
    session still runs (running), or its hand is idle (idle, D-111)"""

    RETRY = "retry"
    RUNNING = "running"
    IDLE = "idle"


@dataclass(frozen=True, slots=True)
class HandedPull:
    """Spec 138 (S-138-10, S-138-11): an open pull request a QUIET line lists that handed.json
    holds a hand for, and when that hand falls due: until, its backoff's until or its at plus
    retry_hours (retry), its at plus idle_days for an idle hand not handed on time yet (idle),
    None while its session runs or for an idle hand that waits for a change. waits: the item an
    idle hand waits on, which the line names and tick.json keeps, so status names it too"""

    number: int
    until: dt.datetime | None
    why: HandWhy
    waits: ItemRef | None = None

    def __post_init__(self) -> None:
        if isinstance(self.number, bool) or not isinstance(self.number, int) or self.number < 1:
            raise ValueError(f"a handed pull request's number must be positive, got {self.number!r}")
        if self.until is not None and self.until.tzinfo is None:
            raise ValueError("a handed pull request's until must carry its offset")
        if self.why is HandWhy.RETRY and self.until is None:
            raise ValueError("a hand held for retry falls due at a time")
        if self.why is HandWhy.RUNNING and self.until is not None:
            raise ValueError("a hand whose session runs falls due at no time")
        if self.waits is not None and (self.why is not HandWhy.IDLE or self.until is not None):
            raise ValueError("only an idle hand with no time waits on an item")

    def due(self, tick: dt.datetime) -> str:
        """`until 06:08 UTC` on the UTC day the tick ran, `until 2026-12-14 09:12 UTC` on another,
        `while its session runs`, `until <owner/repo>#<N> changes`, `until it changes`"""
        if self.until is not None:
            until = self.until.astimezone(dt.UTC)
            day = "" if until.date() == tick.astimezone(dt.UTC).date() else f"{until:%Y-%m-%d} "
            return f"until {day}{until:%H:%M} UTC"
        if self.why is HandWhy.RUNNING:
            return "while its session runs"
        return "until it changes" if self.waits is None else f"until {self.waits} changes"

    def order(self) -> tuple[int, dt.datetime, str]:
        """Timed hands first, by when they fall due; then running ones, those that wait on an
        item by its name, and those that wait for a change"""
        far = dt.datetime.max.replace(tzinfo=dt.UTC)
        if self.until is not None:
            return 0, self.until.astimezone(dt.UTC).replace(second=0, microsecond=0), ""
        if self.why is HandWhy.RUNNING:
            return 1, far, ""
        return (2, far, str(self.waits)) if self.waits is not None else (3, far, "")

    def record(self) -> dict[str, object]:
        until = None if self.until is None else self.until.isoformat()
        waits = None if self.waits is None else str(self.waits)
        return {"number": self.number, "until": until, "why": self.why.value, "waits": waits}


def hand_held(
    number: int, hand: Hand, live: Collection[str], now: dt.datetime, retry: dt.timedelta, idle_days: int
) -> HandedPull | None:
    """S-138-10: when the hand of pull request number falls due: while its session runs, when
    live names it; else the time `taken_again` gives (#4032), the line reading nothing of the
    pull request since the hand: for an idle hand (D-111), until the item its waits names
    changes, else when it is handed on time after idle_days (not 0) until it was (wake, S-092-5),
    and until it changes after; else the end of its hold, its backoff's until (D-100) or its at
    plus retry_hours. None for a hand that no longer holds its pull request, its time passed"""
    # taken_again reads this module's hands, so it is imported where it is used
    from shipmill.domain.gate.taken_again import AgainOn, taken_again, unread

    if hand.session in live:
        return HandedPull(number, None, HandWhy.RUNNING)
    again = taken_again(hand, now, retry, idle_days, unread(hand))
    if again.on is AgainOn.NOW:
        return None
    if hand.idle:
        return HandedPull(number, again.at, HandWhy.IDLE, again.waits if again.at is None else None)
    return None if again.earliest is None else HandedPull(number, again.earliest, HandWhy.RETRY)


def handed_pulls(
    numbers: Iterable[int],
    handed: Handed,
    live: Collection[str],
    now: dt.datetime,
    retry: dt.timedelta,
    idle_days: int,
) -> tuple[HandedPull, ...]:
    """S-138-10: the pull requests of numbers that a subject's hand in handed holds, ascending,
    each with when it falls due (hand_held); of several hands on one, the newest. Read from
    handed.json and the config alone: no GitHub read"""
    hands: dict[int, Hand] = {}
    for key, hand in handed.hands.items():
        if SUBJECT_KEY.fullmatch(key) is None:
            continue
        number = int(key.rsplit("#", 1)[1])
        if number not in hands or hand.at > hands[number].at:
            hands[number] = hand
    found = (hand_held(n, hands[n], live, now, retry, idle_days) for n in sorted(set(numbers)) if n in hands)
    return tuple(h for h in found if h is not None)


@dataclass(frozen=True, slots=True)
class InFlight(Flight):
    """What a QUIET tick says is in flight (spec 048): the change check's flight, whose default_branch a
    tick.json written before #2131 lacks, with result, the last session that ended with one, and handed:
    those failing CI, conflicting, or waiting to land that handed.json holds a hand for, with when each
    falls due (spec 138, S-138-10), which a tick.json written before it lacks"""

    result: LastResult | None = None
    handed: tuple[HandedPull, ...] = ()

    def __post_init__(self) -> None:
        if self.conflicting and self.default_branch is None:
            raise ValueError("in_flight.conflicting needs default_branch, the branch they conflict with")
        numbers = [h.number for h in self.handed]
        if len(set(numbers)) < len(numbers):
            raise ValueError("in_flight.handed names a pull request twice")

    def holding(
        self, handed: Handed, live: Collection[str], now: dt.datetime, retry: dt.timedelta, idle_days: int
    ) -> InFlight:
        """S-138-10: with the hands handed.json holds on the pull requests failing CI,
        conflicting, or waiting to land; live, the ids of the gate's sessions still running"""
        numbers = (*self.failing, *self.conflicting, *self.landing)
        return replace(self, handed=handed_pulls(numbers, handed, live, now, retry, idle_days))

    def held(self, tick: dt.datetime) -> str | None:
        """`handed: #2521, #2523 until 06:08 UTC; #2540 until 2026-12-14 09:12 UTC`, grouped by
        when each hand falls due and ordered by it, a time on another UTC day than tick's with
        its date; None with no hand"""
        groups: dict[str, list[HandedPull]] = {}
        for found in sorted(self.handed, key=lambda h: (h.order(), h.number)):
            groups.setdefault(found.due(tick), []).append(found)
        if not groups:
            return None
        return "handed: " + "; ".join(f"{', '.join(f'#{h.number}' for h in hs)} {due}" for due, hs in groups.items())

    @classmethod
    def of(cls, flight: Flight, result: LastResult | None) -> InFlight:
        return cls(
            flight.ci,
            flight.landing,
            flight.failing,
            flight.landed,
            flight.with_person,
            flight.drafts,
            flight.decision,
            flight.conflicting,
            flight.default_branch,
            result,
        )

    def line(self, now: dt.datetime, tick: dt.datetime | None = None) -> str:
        """`in flight: 2 wait on CI (#771, #773), 1 waits to land (#772), 1 waits on @amy
        (#775), 1 waits on a decision (#776), 1 conflicts with main (#777); last landed #770 3 h
        ago; last result: ...`, each part with its own wording when there is none (S-048-22).
        tick: when the tick that wrote it ran, for a reader of its record; None on the tick itself,
        whose time is now"""
        people: dict[str, list[int]] = {}
        for number, logins in self.with_person:
            people.setdefault(" ".join(f"@{login}" for login in logins), []).append(number)
        base = self.default_branch
        groups = [
            counted_pulls(numbers, one, many)
            for numbers, one, many in (
                (self.ci, "waits on CI", "wait on CI"),
                (self.landing, "waits to land", "wait to land"),
                (self.failing, "fails CI", "fail CI"),
                *((tuple(n), f"waits on {who}", f"wait on {who}") for who, n in people.items()),
                (self.decision, "waits on a decision", "wait on a decision"),  # #2131
                (self.conflicting, f"conflicts with {base}", f"conflict with {base}"),  # #2131
                (self.drafts, "is a draft", "are drafts"),  # #914: a draft is open too
            )
            if numbers
        ]
        held = self.held(now if tick is None else tick)  # S-138-10: after the pull-request groups
        pulls = ", ".join([*groups, *(() if held is None else (held,))]) or "no open pull request"
        landed = (
            f"no landed pull request in the last {LANDED} commits"
            if self.landed is None
            else f"last landed #{self.landed.number} {ago(now - self.landed.at)} ago"
        )
        found = self.result
        result = (
            "no session has ended with a result yet"
            if found is None
            else f"last result: session {found.session} on {found.item}, ended {ago(now - found.at)} ago"
        )
        return f"in flight: {pulls}; {landed}; {result}"

    def record(self) -> dict[str, object]:
        """`shipmill gate --json`'s in_flight, and tick.json's (S-048-25)"""
        return {
            "ci": list(self.ci),
            "landing": list(self.landing),
            "failing": list(self.failing),
            "landed": None if self.landed is None else self.landed.record(),
            "result": None if self.result is None else self.result.record(),
            "with_person": [{"number": n, "assignees": list(logins)} for n, logins in self.with_person],
            "drafts": list(self.drafts),
            "decision": list(self.decision),
            "conflicting": list(self.conflicting),
            "default_branch": self.default_branch,
            "handed": [h.record() for h in self.handed],  # S-138-11
        }


@dataclass(frozen=True, slots=True)
class PruneDue:
    """Whether a prune is due (spec 045, #763), and when: prune_hours after prune.json's last
    attempt, or None before a prune wrote one, when it is due at once"""

    due: bool
    at: dt.datetime | None


@dataclass(frozen=True, slots=True)
class PruneRun:
    """What a tick's prune did (spec 045): whether it ran, and its error's first line when it
    failed with a shipmill error, which leaves the tick as it would be without it. A dry run
    also carries whether the prune is due, and when (S-045-9); a tick, None"""

    ran: bool
    error: str | None = None
    due: PruneDue | None = None

    def record(self) -> dict[str, object]:
        record: dict[str, object] = {"ran": self.ran, "error": self.error}
        if self.due is not None:
            record |= {"due": self.due.due, "at": None if self.due.at is None else self.due.at.isoformat()}
        return record


@dataclass(frozen=True, slots=True)
class PruneRecord:
    """prune.json: the last attempt, when it started, whether it worked and its error, since
    when the current run of failures fails (None after a success), and how many it removed.
    Lifted from `gate` (spec 169, slice 20), so `status` reads it without the gate"""

    at: dt.datetime
    ok: bool
    error: str | None
    failing_since: dt.datetime | None
    removed: int

    def __post_init__(self) -> None:
        if self.ok != (self.error is None) or self.ok != (self.failing_since is None):
            raise ValueError("ok must go with no error and no failing_since, a failure with both")
        if self.removed < 0:
            raise ValueError("removed must not be negative")


def minutes_between(start: dt.datetime, end: dt.datetime) -> int:
    """Whole minutes from start to end, never below 0"""
    return max(0, int((end - start).total_seconds() // 60))


def upgrade_fix(repo: str) -> str:
    """What to do when GitHub refused the App's upgrade issue, as upgrades._named gives it"""
    return f"grant the gate's GitHub App `issues: write` on {repo} in its settings, then accept it on its installation"


HOLDS_ON_MAINTAINER = "every handed item waits on the maintainer"  # #2602: for a person who reads the log
# S-095-9: the fix of a dead session that never reached GitHub, as the gate writes it and status reads
# it back, a pattern's text, which each of them compiles
NO_GITHUB_SHAPE = (
    r"allow gh and uvx shipmill gh in the gate's allowlist and \[agents\.sandbox\], or fix the GitHub token"
    r" its sessions get; its calls are in \S+\.log"
)


@dataclass(frozen=True, slots=True)
class SandboxRefused:
    """S-087-14: what the sandbox refused in a sandboxed session, read from its log on the
    first tick after it ended: how many of its Bash calls the sandbox refused, and the first
    one's first words, the host or path, and the [agents.sandbox] entry that would allow it"""

    session: str
    count: int
    command: str
    target: str
    fix: str

    def __post_init__(self) -> None:
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 1:
            raise ValueError(f"sandbox_refused.count must be a positive integer, got {self.count!r}")

    def line(self) -> str:
        """The tick's `; sandbox refused ...` part, without its `; `"""
        return f"sandbox refused {self.count}: {self.command} ({self.target}); fix: {self.fix}"

    def record(self) -> dict[str, object]:
        return {
            "session": self.session,
            "count": self.count,
            "command": self.command,
            "target": self.target,
            "fix": self.fix,
        }


PRECHECK_WHY = "why"  # #2484: written only by a tick whose change check ran


@dataclass(frozen=True, slots=True)
class PrecheckRun:
    """What a tick's pre-check did (S-103-11): the reads that moved, the reads made, and how many
    answered 304; why, each reason the change check ran, in WHY's words (#2484), () when it ran
    none, which record leaves out. No change check waits for a later tick, so it has no due
    (S-138-14)"""

    moved: tuple[str, ...]
    requests: int
    not_modified: int
    why: tuple[str, ...] = ()

    def record(self) -> dict[str, object]:
        found: dict[str, object] = {
            "moved": list(self.moved),
            "requests": self.requests,
            "not_modified": self.not_modified,
        }
        if self.why:
            found[PRECHECK_WHY] = list(self.why)
        return found

    def line(self) -> str:
        """#2484: what the decision line ends with when the change check ran, else nothing"""
        return f"; checked: {', '.join(self.why)}" if self.why else ""


@dataclass(frozen=True, slots=True)
class Failing:
    """A run of failing ticks in a row (spec 048): the first one's start, and how many"""

    since: dt.datetime
    count: int

    def __post_init__(self) -> None:
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 1:
            raise ValueError(f"failing count must be a positive integer, got {self.count!r}")

    def record(self) -> dict[str, object]:
        return {"since": self.since.isoformat(), "count": self.count}


# S-052-10: written only when the config sets a refused key, so a tick.json without a refusal
# reads as before in a shipmill that predates the key
REFUSED = "refused"
READS_AS = "reads_as"  # spec 093: a tick.json written before it lacks the key, read as null (S-093-12)
PRECHECKED = "precheck"  # spec 103: written only by a tick that ran the pre-check (S-103-11)
# S-087-14: written only on the first tick after a sandboxed session the sandbox refused something in
SANDBOX_REFUSALS = "sandbox_refused"
# S-087-22 to S-087-24: written only by a launch whose item carries a sandbox:<kind> label
SANDBOX_GRANT = "sandbox_grant"
PATCH_DRIFTED = "patch_drift"  # spec 103: written only by a tick whose tier 6 reconciliation found one (S-103-21)
LIVE = "live"  # gate.json's list of the launches besides the newest whose end isn't recorded (spec 116)
# S-116-16: written only for a gate.json written above max_sessions 1 (its live key), both or neither
MAX_SESSIONS = "max_sessions"
# no tick decides PYPI_WAIT (D-164) or HOOKS_FAILED (#3739) now, but a tick.json a release before wrote still reads
TICK_ACTIONS = frozenset({a.value for a in Action} | {ERROR, "PYPI_WAIT", "HOOKS_FAILED"})
SWITCHED_KEY = "switched"  # tick.json's re-exec on the plugin's version (D-164), only on a tick that had one
# #2484: whether the tick swept, and the seconds of its phases, written by every real tick that
# reached its decision; its prune and catch-up, both or neither, once they ran after it
SWEPT_KEY, PHASES_KEY, PRUNE_KEY, CATCH_UP_KEY = "sweep", "phases", "prune", "catch_up"


class Refused(Protocol):
    """A config key a tick ran without, as tick.json keeps it (S-052-10): `policy.RefusedKey`, which
    this layer can't import, is one"""

    @property
    def table(self) -> str: ...
    @property
    def key(self) -> str: ...
    @property
    def spec(self) -> str: ...
    @property
    def off(self) -> str: ...
    @property
    def fix(self) -> str: ...
    @property
    def why(self) -> str: ...
    @property
    def named(self) -> str: ...
    def record(self) -> dict[str, str]: ...


def refused_suffix(refusals: Iterable[Refused]) -> str:
    """What a tick's decision line ends with, one `; refused: <key> (spec NNN)` per refusal (S-052-10)"""
    return "".join(f"; refused: {r.named}" for r in refusals)


@dataclass(frozen=True, slots=True)
class SweepMark:
    """#2484: whether a tick swept, as tick.json and ticks.jsonl say it: true, false, or the
    back-off a due sweep waited for (S-112-16)"""

    swept: bool
    backoff: Backoff | None = None

    def __post_init__(self) -> None:
        if self.swept and self.backoff is not None:
            raise ValueError("a tick that swept waited for no back-off")

    def record(self) -> bool | dict[str, object]:
        return self.swept if self.backoff is None else self.backoff.record()


PHASES = (  # #2484: a tick's phases, in the order a tick runs them
    "token",
    "precheck",
    "change_check",
    *(f"tier{n}" for n in range(1, 8)),
    "sweep",
    "preflights",
    "verify",
    "claims",
    "session_start",
    "prune",
    "catch_up",
)


@dataclass(frozen=True, slots=True)
class Phases:
    """#2484: the seconds of each phase a tick ran, in PHASES order; a phase that didn't run is
    left out"""

    seconds: tuple[tuple[str, float], ...] = ()

    def __post_init__(self) -> None:
        names = [name for name, _ in self.seconds]
        if any(name not in PHASES for name in names) or len(set(names)) != len(names):
            raise ValueError(f"phases must name each of {', '.join(PHASES)} at most once")
        if any(isinstance(s, bool) or not isinstance(s, int | float) or s < 0 for _, s in self.seconds):
            raise ValueError("a phase's seconds must be a number, 0 or more")

    def record(self) -> dict[str, float]:
        return {name: round(seconds, 2) for name, seconds in self.seconds}


@dataclass(frozen=True, slots=True)
class After:
    """#2484: what ran after a tick's decision, as tick.json and ticks.jsonl keep it: its prune,
    and its catch-up, None when it is off"""

    prune: PruneRun
    catch_up: CatchUp | None

    def record(self) -> dict[str, object]:
        return {PRUNE_KEY: self.prune.record(), CATCH_UP_KEY: None if self.catch_up is None else self.catch_up.record()}


@dataclass(frozen=True, slots=True)
class TickRecord:
    """tick.json (spec 048): when the tick started, its decision or ERROR, the reason or the
    error's first line, the fix, the run of failing ticks it belongs to (None on a tick that
    doesn't fail), the session a RUNNING or STALLED tick waits on, what a QUIET tick says is
    in flight, the refused keys the tick ran without (S-052-10), whose budget its reads drew
    on (spec 093, None when it read nothing), what the sandbox refused in the session that
    ended before it (S-087-14), as `shipmill gate --json` prints them, and what the launch's
    item granted or was refused (S-087-22 to S-087-24), each as the tick's line names it;
    the issues its tier 6 reconciliation found patched wrong (spec 103, S-103-21); and the
    gate's live sessions with max_sessions, for a gate.json written above max_sessions 1 (S-116-16).
    #2484: whether it swept and the seconds of each phase it ran, None in a tick.json written
    before, and what ran after its decision, None until it ran"""

    at: dt.datetime
    action: str
    reason: str
    fix: str | None
    failing: Failing | None
    running: Running | None = None
    in_flight: InFlight | None = None
    refused: tuple[Refused, ...] = ()
    reads_as: ReadsAs | None = None
    precheck: PrecheckRun | None = None
    sandbox_refused: SandboxRefused | None = None
    sandbox_grant: tuple[str, ...] = ()
    patch_drift: tuple[int, ...] = ()
    live: LiveRecord | None = None
    sweep: SweepMark | None = None
    phases: Phases | None = None
    after: After | None = None
    switched: Switch | None = None  # D-164: the tick's re-exec on the plugin's version, or its failure
    not_taken: NotTaken | None = None  # #2486: written only when snapshot.json keeps tier 6's readings
    # S-149-10: the open items' records as TickItems.record writes them, items and, after a walk, next;
    # None when the tick built none. Nothing reads them back to decide anything
    items: Mapping[str, object] | None = None

    def __post_init__(self) -> None:
        if self.action not in TICK_ACTIONS:
            raise ValueError(f"action must be a decision or {ERROR}, got {self.action!r}")

    def record(self) -> dict[str, object]:
        found: dict[str, object] = {
            "at": self.at.isoformat(),
            "action": self.action,
            "reason": self.reason,
            "fix": self.fix,
            "failing": None if self.failing is None else self.failing.record(),
            "running": None if self.running is None else self.running.record(),
            "in_flight": None if self.in_flight is None else self.in_flight.record(),
            READS_AS: None if self.reads_as is None else self.reads_as.record(),
        }
        if self.refused:
            found[REFUSED] = [r.record() for r in self.refused]
        if self.precheck is not None:
            found[PRECHECKED] = self.precheck.record()
        if self.sandbox_refused is not None:
            found[SANDBOX_REFUSALS] = self.sandbox_refused.record()
        if self.sandbox_grant:
            found[SANDBOX_GRANT] = list(self.sandbox_grant)
        if self.patch_drift:
            found[PATCH_DRIFTED] = list(self.patch_drift)
        if self.not_taken is not None:
            found[NOT_TAKEN] = self.not_taken.record()
        if self.items is not None:
            found |= self.items
        if self.sweep is not None:
            found[SWEPT_KEY] = self.sweep.record()
        if self.phases is not None and self.phases.seconds:  # a tick that timed no phase writes none
            found[PHASES_KEY] = self.phases.record()
        if self.after is not None:
            found |= self.after.record()
        if self.switched is not None:
            found[SWITCHED_KEY] = self.switched.record()
        return found | live_keys(self.live)


def live_keys(live: LiveRecord | None) -> dict[str, object]:
    """S-116-16: tick.json's and `shipmill gate --json`'s live and max_sessions; none without live"""
    if live is None:
        return {}
    return {LIVE: [s.record() for s in live.sessions], MAX_SESSIONS: live.cap}


@dataclass(frozen=True, slots=True)
class TickSeen:
    """tick.json's keys `items show` shows (S-158-8): when the tick started and its item
    records, as `gate.TickRecord` holds them"""

    at: dt.datetime
    items: Mapping[str, object] | None


# -- ticks.jsonl: the ticks -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Launched:
    """One session a LAUNCH tick started: its id, the item it was handed, and the tick's start;
    start, when the session's own process began, None on a line written before #2484"""

    session: str
    item: str | None
    at: dt.datetime
    start: dt.datetime | None = None


class WaitFrom(enum.StrEnum):
    """Spec 136: which of the tick's reads gave a subject's ready time: its updatedAt, its closed
    blockers' newest closedAt, the last write of the log of the session its replaced hand went
    to, the time that hand fell due by the clock, or, with none of them, when the gate first saw
    the move its change check read"""

    UPDATED = "updated"
    BLOCKER = "blocker"
    SESSION_END = "session_end"
    DUE = "due"
    SEEN = "seen"


def aware(at: dt.datetime, what: str) -> None:
    if at.tzinfo is None:
        raise ValueError(f"{what} must carry its offset")


@dataclass(frozen=True, slots=True)
class Ready:
    """Spec 136: when a subject a session was handed became ready (subject None: an item handed
    without subjects), and which read gave that time"""

    session: str
    subject: int | None
    at: dt.datetime
    source: WaitFrom

    def __post_init__(self) -> None:
        if not self.session:
            raise ValueError("a ready time names its session")
        if self.subject is not None and (isinstance(self.subject, bool) or self.subject < 1):
            raise ValueError(f"a subject is an issue or pull request number, got {self.subject!r}")
        aware(self.at, "a ready time")

    def wait(self, start: dt.datetime) -> Wait:
        """S-136-6: the wait to start, the session's start, in whole seconds; a ready time after
        it reads as the start, so no wait is negative"""
        aware(start, "a session's start")
        ready = min(self.at, start)
        return Wait(self.session, self.subject, ready, self.source, (start - ready) // dt.timedelta(seconds=1))


@dataclass(frozen=True, slots=True)
class Wait:
    """Spec 136: one object of a LAUNCH tick's waits: the session, the subject (None: an item
    without subjects), when it became ready, which read gave that, and the whole seconds from
    then to the session's start"""

    session: str
    subject: int | None
    ready: dt.datetime
    source: WaitFrom
    seconds: int

    def __post_init__(self) -> None:
        Ready(self.session, self.subject, self.ready, self.source)  # the same checks
        if isinstance(self.seconds, bool) or not isinstance(self.seconds, int) or self.seconds < 0:
            raise ValueError(f"a wait's seconds must be a whole number, 0 or more, got {self.seconds!r}")

    def record(self) -> dict[str, object]:
        return {
            "session": self.session,
            "subject": self.subject,
            "ready": self.ready.isoformat(),
            "from": self.source.value,
            "seconds": self.seconds,
        }


@dataclass(frozen=True, slots=True)
class TickLine:
    """One line of ticks.jsonl as history reads it. launches is the line's launches key (S-116-18),
    each session a LAUNCH tick started above max_sessions 1 with its item, in launch order; None
    for a line without it, written at max_sessions 1 or before the key was (#2340)"""

    at: dt.datetime
    ended: dt.datetime
    action: str
    reason: str
    session: str | None
    item: str | None
    record: Mapping[str, object]
    numbers: tuple[int, ...] = ()  # what its findings name, each once (#1972)
    launches: tuple[Launched, ...] | None = None
    starts: Mapping[str, dt.datetime] | None = None  # #2484: when each session it started began
    why: tuple[str, ...] = ()  # #2484: why its change check ran; (): it ran none, or the line predates the key
    waits: tuple[Wait, ...] = ()  # spec 136: a LAUNCH tick's waits; (): none, or the line predates the key
    states: Mapping[str, int] | None = None  # S-129-1: None: its walk read no tier 6, or the line predates the key

    def started(self) -> tuple[Launched, ...]:
        """Every session the tick launched, each once: its session first, then those its launches
        names besides, each with its own start when the line keeps one; none for a tick that
        launched none"""
        first = () if self.session is None else (Launched(self.session, self.item, self.at),)
        rest = tuple(o for o in self.launches or () if o.session != self.session)
        begun = self.starts or {}
        return tuple(Launched(o.session, o.item, o.at, begun.get(o.session)) for o in first + rest)


# -- sessions.jsonl: the sessions -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Unpushed:
    """S-157-4: a worktree whose branch holds commits not on origin, as sessions.jsonl's unpushed
    keeps it: its path relative to the main checkout, its branch, its head (the full SHA), and
    ahead, how many of its commits no origin branch holds"""

    path: str
    branch: str
    head: str
    ahead: int

    def __post_init__(self) -> None:
        if not all(isinstance(v, str) and v for v in (self.path, self.branch, self.head)):
            raise ValueError("an unpushed worktree's path, branch, and head must be non-empty strings")
        if FULL_OID.fullmatch(self.head) is None:
            raise ValueError(f"an unpushed worktree's head must be a full commit SHA, got {self.head!r}")
        if isinstance(self.ahead, bool) or not isinstance(self.ahead, int) or self.ahead < 1:
            raise ValueError(f"an unpushed worktree's ahead must be a whole number, 1 or more, got {self.ahead!r}")

    def record(self) -> dict[str, object]:
        return {"path": self.path, "branch": self.branch, "head": self.head, "ahead": self.ahead}

    def line(self) -> str:
        """S-157-5: `<branch> @ <sha7> (<n> commits)`"""
        return f"{self.branch} @ {self.head[:7]} ({self.ahead} commits)"

    def names(self, number: int) -> bool:
        """S-157-6: whether the branch names item number as a whole number, `#<n>` or `<n>` between
        the branch's separators (`-`, `/`, `_`, `.`) or its ends: `feat/2882-x` names 2882, never 28"""
        return names_number(self.branch, number)


UNPUSHED = "unpushed"  # S-157-4: on a limit end's line alone
STOPPED = "stopped"  # #2484: a session a STALLED tick stopped, whatever its log says
RETENTION = dt.timedelta(days=30)  # how long the journals keep a record and a session log stays (S-113-5)
SESSION_ENDS = frozenset({*(e.value for e in End), STOPPED})


def within(at: dt.datetime, since: dt.datetime, until: dt.datetime | None) -> bool:
    """at falls at since or later and, with until, before it (S-136-10)"""
    return at >= since and (until is None or at < until)


def utc(when: dt.datetime) -> str:
    """A time as history prints it, `HH:MM` in UTC, as the gate's text log and decision text (S-138-9)"""
    return when.astimezone(dt.UTC).strftime("%H:%M")


@dataclass(frozen=True, slots=True)
class SessionEnd:
    """One line of sessions.jsonl (S-113-3): a session the gate launched, the item it was
    handed, when it was launched and when it ended, how long it ran, and its `result` event's
    subtype (Claude Code's field) and total_cost_usd. ended is None for a session that left no
    log, an interactive one's; seconds, subtype, and cost_usd are None when the log holds no
    result saying so. #2484: on a line written since, launched is the session's own start and
    seconds its own run; end is how the session ended as the gate reads it (End's value,
    or stopped for one a STALLED tick stopped) and is_error its last result's, each None on a
    line written before, for a session with no log, and is_error for a log with no result.
    Spec 138: summary, the first line of its last result's text (summary_of), None with no
    result or no text; touched, the numbers of the gate repo's items its `shipmill gh` writes
    named, ascending, None for a session with no log; both None on a line written before.
    Spec 157: unpushed, for a session the usage limit ended, its worktrees with commits not on
    origin (S-157-4), empty when there are none; None, and no key on the line, for any other end
    and on a line written before"""

    session: str
    item: str | None
    launched: dt.datetime
    ended: dt.datetime | None
    seconds: int | None
    subtype: str | None
    cost_usd: float | None
    end: str | None = None
    is_error: bool | None = None
    summary: str | None = None
    touched: tuple[int, ...] | None = None
    unpushed: tuple[Unpushed, ...] | None = None

    def __post_init__(self) -> None:
        if self.end is not None and self.end not in SESSION_ENDS:
            raise ValueError(f"end must be one of {', '.join(sorted(SESSION_ENDS))}, got {self.end!r}")
        if self.touched is not None and (
            any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in self.touched)
            or list(self.touched) != sorted(set(self.touched))
        ):
            raise ValueError("touched must be whole numbers, each once, ascending")
        if self.unpushed is not None and self.end != End.LIMIT.value:  # S-157-7
            raise ValueError("unpushed is kept for a limit end alone")

    def record(self) -> dict[str, object]:
        return {
            "session": self.session,
            "item": self.item,
            "launched": self.launched.isoformat(),
            "ended": None if self.ended is None else self.ended.isoformat(),
            "seconds": self.seconds,
            "subtype": self.subtype,
            "cost_usd": self.cost_usd,
            "end": self.end,
            "is_error": self.is_error,
            "summary": self.summary,
            "touched": None if self.touched is None else list(self.touched),
        } | ({} if self.unpushed is None else {UNPUSHED: [u.record() for u in self.unpushed]})

    def how(self) -> str:
        """How it ended: the gate's reading, else, on a line written before #2484, its subtype"""
        return self.end or self.subtype or "no result"

    def line(self) -> str:
        """`ended 10:42 after 28 min, ok, $1.23: Landed #12`, in UTC (S-138-9), with its summary
        when it has one (S-138-5)"""
        if self.ended is None:
            return "its end is unknown: it left no log"
        return f"ended {utc(self.ended)}{self._after()}"

    def followed(self) -> str:
        """S-138-7: its own line as --follow prints it once it is appended, `07:45 session 2de3451e
        ended after 22 min, ok, $15.70: Landed #2522`; one with no log at its launch"""
        who = f"session {self.session[:8]}"
        if self.ended is None:
            return f"{utc(self.launched)} {who} {self.line()}"
        return f"{utc(self.ended)} {who} ended{self._after()}"

    def _after(self) -> str:
        """` after 28 min, ok, $1.23: Landed #12`: its run, how it ended, its cost, its summary, and
        a limit end's unpushed worktrees, `; unpushed: <branch> @ <sha7> (<n> commits)` (S-157-5)"""
        parts = ["" if self.seconds is None else f" after {self.seconds // 60} min", self.how()]
        if self.cost_usd is not None:
            parts.append(f"${self.cost_usd:.2f}")
        said = "" if self.summary is None else f": {self.summary}"
        left = f"; unpushed: {', '.join(u.line() for u in self.unpushed)}" if self.unpushed else ""
        return ", ".join(parts) + said + left


@dataclass(frozen=True, slots=True)
class WalkRun:
    """How far a tick's walk went (spec 046): whether the change check found a change, the
    tiers it read, in order, and whether it swept; and what its pre-check did (spec 103), None
    when it ran none, which `--json` prints only when it ran one"""

    change: bool
    tiers: tuple[int, ...]
    sweep: bool
    precheck: PrecheckRun | None = None
    backoff: Backoff | None = None  # S-112-16: a due sweep it skipped for the back-off
