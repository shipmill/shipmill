"""Spec 130: the start predicate, the one rule that says whether build work starts.

A candidate is an open issue the tier 6 read reads NEEDS_PR or UNBLOCKED, or reads BLOCKED where
without its holds it would read one of them (its start record's `unheld`, S-130-11). `holds`
returns every clause that holds a candidate, in the order CLAUSES names, each a `Held` with a
one-line reason, what clears it, and the holder that clears it; a candidate may start when it
returns nothing (S-130-1). No other code or prose decides whether build work starts (D-186).

The walk imports this module, so it imports neither the walk nor the gate.
"""

import datetime as dt
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from shipmill.claims import Claim
from shipmill.errors import ReleaseError
from shipmill.item_list import Blocker
from shipmill.model import Action, Answer, Because, Holder, ItemRef, Take


class Clause(StrEnum):
    """A clause of the start predicate, in the order holds returns them (S-130-1)"""

    BLOCKER = "blocker"
    SPEC = "spec"
    REVERT = "revert"
    VETO = "veto"
    STACK = "stack"
    CLAIM = "claim"
    WIP = "wip"
    QUESTIONS = "questions"
    HOLD = "hold"  # spec 161: an open shipmill-hold issue (D-15), read live by `items show`


class Kind(StrEnum):
    """A start record's hold kind, as triage_state.py --json gives it (S-130-11)"""

    BLOCKER = "blocker"
    SPEC = "spec"
    REVERT = "revert"
    VETO = "veto"


class HoldState(StrEnum):
    """The state of the item a hold is on (S-130-11)"""

    OPEN = "open"
    CLOSED = "closed"
    MERGED = "merged"


UNHELD = frozenset({"NEEDS_PR", "UNBLOCKED"})  # the states a candidate reads without its holds
ITEM = re.compile(r"(?P<repo>[\w.-]+/[\w.-]+)#(?P<number>[1-9]\d*)")
PULL = re.compile(r"#(?P<number>[1-9]\d*)")
ELSEWHERE = "elsewhere"  # the holder of what another repo's item or another holder clears
NOBODY = "nobody"  # the veto window's holder: the clock
MAINTAINER = "maintainer"
AGENT = "agent"  # the wip clause's holder: an in-progress pull request of the agents' landing
# spec 130: a head branch a Stack on: line may name, a git ref-safe token: no `..`, `//`, `@{`,
# leading `-` or `/`, trailing `/`, `.` or `.lock`, and nothing but letters, digits, `._/-`
BRANCH = re.compile(r"(?!-)(?!/)(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]+")


def safe_branch(name: str) -> bool:
    return BRANCH.fullmatch(name) is not None and not name.endswith(("/", ".", ".lock"))


@dataclass(frozen=True, slots=True)
class Hold:
    """One hold of a start record: its kind, the item it is on as owner/repo#N, that item's
    state, the veto window's end and the vetoing login (veto only), and the stack base's pull
    request number (a blocker only)"""

    kind: Kind
    on: str
    state: HoldState
    until: dt.datetime | None = None
    vetoed: str | None = None
    pr: int | None = None

    def __post_init__(self) -> None:
        if ITEM.fullmatch(self.on) is None:
            raise ValueError(f"a hold is on an owner/repo#N, not {self.on!r}")
        if self.until is not None and self.until.tzinfo is None:
            raise ValueError(f"a hold's until needs a time zone, got {self.until.isoformat()}")

    @property
    def repo(self) -> str:
        return self.on.rsplit("#", 1)[0]

    @property
    def number(self) -> int:
        return int(self.on.rsplit("#", 1)[1])


@dataclass(frozen=True, slots=True)
class Start:
    """A candidate's start record (S-130-11): the state it reads without its holds, and each hold"""

    unheld: str
    holds: tuple[Hold, ...] = ()

    def __post_init__(self) -> None:
        if self.unheld not in UNHELD:
            raise ValueError(f"a start record's unheld is NEEDS_PR or UNBLOCKED, not {self.unheld!r}")


def refused(number: str, found: object, why: str) -> ReleaseError:
    return ReleaseError(f"watch_state.py's start record of #{number} is {str(found)[:200]}: {why}")


def moment(value: object, number: str) -> dt.datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise refused(number, value, "a hold's until must be a UTC time or null")
    try:
        found = dt.datetime.fromisoformat(value)
    except ValueError:
        raise refused(number, value, "a hold's until must be a UTC time or null") from None
    if found.tzinfo is None:
        raise refused(number, value, "a hold's until has no time zone")
    return found


def hold_of(number: str, found: object) -> Hold:
    """One hold as watch_state.py --json prints it; any other shape is refused"""
    if not isinstance(found, dict) or set(found) != {"kind", "on", "state", "until", "vetoed", "pr"}:
        raise refused(number, found, "a hold needs exactly kind, on, state, until, vetoed, and pr")
    kind, on, state, vetoed, pr = (found[k] for k in ("kind", "on", "state", "vetoed", "pr"))
    if not isinstance(kind, str) or not isinstance(state, str) or kind not in set(Kind) or state not in set(HoldState):
        raise refused(number, found, "a hold's kind or state is unknown")
    if not isinstance(on, str) or ITEM.fullmatch(on) is None:
        raise refused(number, found, "a hold is on an owner/repo#N")
    if vetoed is not None and (not isinstance(vetoed, str) or not vetoed):
        raise refused(number, found, "a hold's vetoed must be a login or null")
    if pr is not None and (not isinstance(pr, str) or PULL.fullmatch(pr) is None):
        raise refused(number, found, "a hold's pr must be #P or null")
    return Hold(
        Kind(kind), on, HoldState(state), moment(found["until"], number), vetoed, None if pr is None else int(pr[1:])
    )


def hold_json(hold: Hold) -> dict[str, object]:
    """One hold as watch_state.py --json prints it"""
    until = None if hold.until is None else hold.until.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    pr = None if hold.pr is None else f"#{hold.pr}"
    return {
        "kind": hold.kind.value,
        "on": hold.on,
        "state": hold.state.value,
        "until": until,
        "vetoed": hold.vetoed,
        "pr": pr,
    }


def start_json(records: tuple[tuple[int, Start], ...]) -> dict[str, object]:
    """A row's start records as watch_state.py --json prints them (S-130-11)"""
    return {str(n): {"unheld": r.unheld, "holds": [hold_json(h) for h in r.holds]} for n, r in records}


def parse_start(found: object) -> tuple[tuple[int, Start], ...]:
    """A row's start records (S-130-11): an object mapping each candidate's number, as a string,
    to {unheld, holds}; anything else is refused, never guessed"""
    if not isinstance(found, dict):
        raise ReleaseError(f"watch_state.py's start is {str(found)[:200]}, not an object of numbers to records")
    records = []
    for key, value in found.items():
        if not isinstance(key, str) or re.fullmatch(r"[1-9]\d*", key) is None:
            raise ReleaseError(f"watch_state.py's start names {str(key)[:50]!r}, not an issue number")
        if not isinstance(value, dict) or set(value) != {"unheld", "holds"} or not isinstance(value["holds"], list):
            raise refused(key, value, "a record needs exactly unheld and holds")
        if not isinstance(value["unheld"], str) or value["unheld"] not in UNHELD:
            raise refused(key, value, "unheld must be NEEDS_PR or UNBLOCKED")
        records.append((int(key), Start(value["unheld"], tuple(hold_of(key, h) for h in value["holds"]))))
    return tuple(records)  # in the order printed, so the snapshot prints them back as they were


@dataclass(frozen=True, slots=True)
class Candidate:
    """An issue the predicate is asked about: its number, and its start record"""

    number: int
    start: Start


@dataclass(frozen=True, slots=True)
class Asked:
    """The [agents] questions limit, reached (spec 120): the limit and the items waiting on the
    maintainer's answer"""

    limit: int
    waiting: tuple[int, ...]

    def __post_init__(self) -> None:
        if self.limit < 1 or len(self.waiting) < self.limit:
            raise ValueError(f"a questions limit of {self.limit} is not reached by {len(self.waiting)} waiting item(s)")


@dataclass(frozen=True, slots=True)
class Room:
    """The [agents] wip limit (spec 130's wip clause): the limit, the agents' issues in progress
    as the tier 6 read counts them (triage_state.py --wip's rule), and the build subjects the
    walk already holds to hand (spec 116), which count in progress too"""

    limit: int
    in_progress: tuple[int, ...] = ()
    building: int = 0

    def __post_init__(self) -> None:
        if self.limit < 1 or self.building < 0:
            raise ValueError(f"a wip limit is at least 1 and building at least 0, got {self.limit}, {self.building}")

    @property
    def count(self) -> int:
        """The issues in progress, the build subjects this walk holds among them"""
        return len(self.in_progress) + self.building

    @property
    def full(self) -> bool:
        return self.count >= self.limit

    @property
    def left(self) -> int:
        """How many more build subjects may start under the limit"""
        return max(self.limit - self.count, 0)

    def named(self) -> str:
        return " ".join(f"#{n}" for n in self.in_progress)

    def prompt_line(self) -> str:
        """S-130-13: the line a session's prompt carries when the gate starts it while wip holds
        every candidate, worded as spec 120's Questions limit: line, from the digits the gate
        parsed (D-16)"""
        return (
            f"WIP limit: {self.count} of your agents' issues are in progress at the limit of {self.limit}"
            " ([agents] wip). Start no new build work in this session: dispatch no implementer and open no pull"
            " request for an issue that reads NEEDS_PR or UNBLOCKED, or that this session's triage gives an"
            " implement verdict; triage, take up answers, review, and land as usual."
        )


@dataclass(frozen=True, slots=True)
class Facts:
    """What the clauses read beside the candidate's start record: the repo (owner/name); the
    list read's blockers by issue number (spec 123, spec 126), each issue's waits of either
    source; a live claim by another holder on the candidate (spec 102), None without one or
    before the walk read claims; the questions limit when reached (spec 120); the open pull
    requests the change check read whose head a stack can branch from (opened, spec 130's stack
    base); the numbers of the repo's open issues and pull requests labelled needs-decision, from
    the change check and the list read (asked_items); and the [agents] wip room, None without the
    key; and the open shipmill-hold issues of the repo (D-15), which only `items show` reads here
    (spec 161 section 3), the gate holding every launch on its own while one is open; and each
    issue's sub-issues by number, as owner/repo#N casefolded, which no stack base is (#3176)"""

    repo: str
    blockers: Mapping[int, tuple[Blocker, ...]] = field(default_factory=dict)
    claim: Claim | None = None
    asked: Asked | None = None
    opened: frozenset[int] = frozenset()
    asked_items: frozenset[int] = frozenset()
    wip: Room | None = None
    held: tuple[int, ...] = ()
    members: Mapping[int, frozenset[str]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class OpenPull:
    """An open pull request as the clauses read it: its number, its head branch (None: not
    read), whether its head is in another repo, and whether it is labelled needs-decision"""

    number: int
    branch: str | None
    fork: bool
    asked: bool


def gather(
    repo: str,
    pulls: Iterable[OpenPull],
    asked: Iterable[int],
    *,
    blockers: Mapping[int, tuple[Blocker, ...]] | None = None,
    claim: Claim | None = None,
    questions: int | None = None,
    waiting: Sequence[int] = (),
    wip: Room | None = None,
    held: Sequence[int] = (),
    members: Mapping[int, Iterable[str]] | None = None,
) -> Facts:
    """Spec 130: the facts the clauses read, built one way for the walk, `status` and `queue`:
    a stack can branch from an open pull request whose head is no fork's and a ref-safe branch
    (D-16); the items asked are the open pull requests labelled needs-decision and the items
    given; the questions limit (None: no key) is reached by that many waiting items or more; the
    open shipmill-hold issues given (`items show`'s live read alone); each issue's sub-issues
    given, as owner/repo#N (#3176)"""
    found = tuple(pulls)
    branched = frozenset(p.number for p in found if not p.fork and p.branch is not None and safe_branch(p.branch))
    asked_items = frozenset(p.number for p in found if p.asked) | frozenset(asked)
    reached = Asked(questions, tuple(waiting)) if questions is not None and len(waiting) >= questions else None
    found_held = tuple(sorted(set(held)))
    folded = {n: frozenset(m.casefold() for m in ms) for n, ms in (members or {}).items()}
    return Facts(
        repo, {} if blockers is None else blockers, claim, reached, branched, asked_items, wip, found_held, folded
    )


@dataclass(frozen=True, slots=True)
class Held:
    """A clause that holds a candidate: the clause, a one-line reason, what clears it, the holder
    that clears it, and the item its hold is on (spec 162 section 3: set by each clause from the
    hold it read, so a reader never parses a reason; None for wip, questions and claim)"""

    clause: Clause
    reason: str
    clears: str
    holder: str
    on: ItemRef | None = None


def holder_of(item_repo: str, repo: str, named: str) -> str:
    """As today's waits on condition: elsewhere for another repo's item, else the item's own"""
    return named if item_repo.lower() == repo.lower() else ELSEWHERE


def stack_bases(candidate: Candidate, facts: Facts) -> tuple[Hold, ...]:
    """Spec 130: the candidate's stack bases, each an open blocker hold of its start record on an
    issue of its own repo with `pr` set, a pull request the change check read open with a head a
    stack can branch from (facts.opened); a base whose pull request it didn't read is none, so
    the blocker clause holds it. A sub-issue of the candidate is never one (#3176, spec 162: never
    dependency with membership): the blocker clause names it, as each other open sub-issue"""
    members = facts.members.get(candidate.number, frozenset())
    return tuple(
        h
        for h in candidate.start.holds
        if h.kind is Kind.BLOCKER
        and h.state is HoldState.OPEN
        and h.pr is not None
        and h.pr in facts.opened
        and h.repo.lower() == facts.repo.lower()
        and h.on.casefold() not in members
    )


def blocker(candidate: Candidate, facts: Facts) -> list[Held]:
    """S-130-2: each open item the candidate waits on, from the list read's blocked-by relations
    and text-wait lines, and the start record's open blocker holds; each named once. S-130-6: a
    stack base, from either source, is the stack clause's, never this one's"""
    named: dict[str, Held] = {}
    bases = {h.on.lower() for h in stack_bases(candidate, facts)}
    for b in facts.blockers.get(candidate.number, ()):
        if b.closed or b.named.lower() in bases:
            continue
        shown = b.named
        named.setdefault(
            shown.lower(),
            Held(
                Clause.BLOCKER,
                f"waits on {shown} ({b.source.value})",
                f"{shown} closing",
                holder_of(b.repo, facts.repo, shown),
                ItemRef(b.repo, b.number),
            ),
        )
    for h in candidate.start.holds:
        if h.kind is Kind.BLOCKER and h.state is HoldState.OPEN and h.on.lower() not in bases:
            named.setdefault(
                h.on.lower(),
                Held(
                    Clause.BLOCKER,
                    f"waits on {h.on}",
                    f"{h.on} closing",
                    holder_of(h.repo, facts.repo, h.on),
                    ItemRef.parse(h.on),
                ),
            )
    return list(named.values())


def spec(candidate: Candidate, facts: Facts) -> list[Held]:
    """S-130-3: its spec pull request (`Spec for #N`) is open"""
    return [
        Held(
            Clause.SPEC,
            f"its spec pull request {h.on} is open",
            f"{h.on} merging (closing it unmerged refuses the spec)",
            holder_of(h.repo, facts.repo, h.on),
            ItemRef.parse(h.on),
        )
        for h in candidate.start.holds
        if h.kind is Kind.SPEC and h.state is HoldState.OPEN
    ]


def revert(candidate: Candidate, facts: Facts) -> list[Held]:
    """S-130-4: a revert of its merged pull request, named by the bot's `reverted #N by #R`
    marker, stands open"""
    return [
        Held(
            Clause.REVERT,
            f"the revert {h.on} of its merged pull request is open",
            f"{h.on} merging or closing",
            holder_of(h.repo, facts.repo, h.on),
            ItemRef.parse(h.on),
        )
        for h in candidate.start.holds
        if h.kind is Kind.REVERT and h.state is HoldState.OPEN
    ]


def veto(candidate: Candidate, now: dt.datetime) -> list[Held]:
    """S-130-5: an unanswered veto of its spec's approval, whenever it came, or the veto window
    while now is before its until; at until with no veto, nothing"""
    found = []
    for h in candidate.start.holds:
        if h.kind is not Kind.VETO:
            continue
        if h.vetoed is not None:
            found.append(
                Held(
                    Clause.VETO,
                    f"{h.on}'s approval carries a veto by `@{h.vetoed}`",
                    "the veto's take-up, which closes the issue",
                    MAINTAINER,
                    ItemRef.parse(h.on),
                )
            )
        elif h.until is not None and now < h.until:
            until = h.until.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            found.append(
                Held(
                    Clause.VETO,
                    f"the veto window of {h.on} is open until {until}",
                    f"{until} passing with no veto",
                    NOBODY,
                    ItemRef.parse(h.on),
                )
            )
    return found


def stack(candidate: Candidate, facts: Facts, blocked: bool) -> list[Held]:
    """S-130-6: a candidate whose only open blockers are stack bases (blocked: the blocker clause
    holds nothing) is held while a base's pull request, or the issue it closes, is labelled
    needs-decision; each such base named once"""
    if blocked:
        return []
    found: dict[int | None, Held] = {}
    for h in stack_bases(candidate, facts):
        if h.pr in facts.asked_items or h.number in facts.asked_items:
            found.setdefault(
                h.pr,
                Held(
                    Clause.STACK,
                    f"stacked on #{h.pr}, which waits on your answer",
                    f"the answer on #{h.pr if h.pr in facts.asked_items else h.number}",
                    MAINTAINER,
                    None if h.pr is None else ItemRef(h.repo, h.pr),
                ),
            )
    return list(found.values())


def claim(candidate: Candidate, facts: Facts) -> list[Held]:
    """S-130-8: a live claim by a holder other than the gate's own sessions holds it"""
    held = facts.claim
    if held is None or held.number.value != candidate.number:
        return []
    return [
        Held(
            Clause.CLAIM,
            f"claimed by {held.holder} until {held.until}",
            "the claim's release or lapse",
            ELSEWHERE,
        )
    ]


def wip(facts: Facts) -> list[Held]:
    """S-130-9: [agents] wip is set and its limit or more of the agents' issues are in progress,
    the build subjects this walk already holds among them; never without the key"""
    room = facts.wip
    if room is None or not room.full:
        return []
    named = f" ({room.named()})" if room.in_progress else ""
    return [
        Held(
            Clause.WIP,
            f"waits for room under wip: {room.count} of your agents' issues are in progress{named}"
            f" at the limit of {room.limit}",
            "an in-progress pull request merging or closing",
            AGENT,
        )
    ]


def questions(facts: Facts) -> list[Held]:
    """S-130-10: the [agents] questions limit is reached, as S-120-2 says"""
    asked = facts.asked
    if asked is None:
        return []
    count = len(asked.waiting)
    return [
        Held(
            Clause.QUESTIONS,
            f"the questions limit holds build work: {count} item(s) wait on your answer, the limit is {asked.limit}",
            f"{count - asked.limit + 1} answer(s)",
            MAINTAINER,
        )
    ]


def hold(facts: Facts) -> list[Held]:
    """Spec 161 section 3, D-15: an open shipmill-hold issue holds build work until it closes;
    spec 162 section 3: one `Held` per open hold issue, in number order"""
    return [
        Held(Clause.HOLD, f"the release hold #{n} is open", f"#{n} closing", MAINTAINER, ItemRef(facts.repo, n))
        for n in facts.held
    ]


def holds(candidate: Candidate, facts: Facts, now: dt.datetime) -> tuple[Held, ...]:
    """Every clause that holds the candidate, in the order Clause names (S-130-1); empty: it may
    start"""
    blocked = blocker(candidate, facts)
    return (
        *blocked,
        *spec(candidate, facts),
        *revert(candidate, facts),
        *veto(candidate, now),
        *stack(candidate, facts, bool(blocked)),
        *claim(candidate, facts),
        *wip(facts),
        *questions(facts),
        *hold(facts),
    )


def clauses(found: tuple[Held, ...]) -> tuple[Clause, ...]:
    """The clauses that hold, each once, in their order"""
    return tuple(dict.fromkeys(h.clause for h in found))


# -- Spec 162 section 3 (D-213): the take, will the gate take a node. `take` alone builds a
# `model.Take` or a `model.Because` (S-162-9); it reads its inputs as arguments and reads nothing

# #3119: a state note that lists the item's linked pull requests (`#P:open #Q:merged(part)`), never
# what clears it; an issue in progress clears by its open pull request merging
PULL_LIST = re.compile(r"#[1-9]\d*:[a-z_]+(?:\(part\))?(?: #[1-9]\d*:[a-z_]+(?:\(part\))?)*")
OPEN_LISTED = re.compile(r"#(?P<number>[1-9]\d*):open\b")
LINKED = frozenset({"IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"})
REFUSER = {"maintainer": Holder.MAINTAINER, "gate": Holder.AGENT, "you": Holder.AGENT}
CLOSED_CLEARS = "nothing: it is closed"


@dataclass(frozen=True, slots=True)
class Hand:
    """The last tick's hand of an issue its walk reads HANDED or RUNNING: the hand's session, and
    when it retries (the hand's time and the gate's retry_hours)"""

    session: str | None
    retry: dt.datetime


@dataclass(frozen=True, slots=True)
class IssueTake:
    """What an issue's take reads: whether it is open; its derived state, its own holder and its
    own clears' sources (the walk reading's reason, its state's note, its condition's why); the
    pull requests that close it; its start record and the clauses' facts (None: no candidate);
    the relations whose read failed, so no start record could be computed (each its item and
    why); the last tick's hand; a question's answer-by and the walk reading's until"""

    ref: ItemRef
    open: bool
    state: str | None = None
    own: Holder = Holder.NOBODY
    reason: str | None = None
    note: str | None = None
    why: str = ""
    closes: tuple[ItemRef, ...] = ()
    candidate: Candidate | None = None
    facts: Facts | None = None
    unread: tuple[tuple[ItemRef | None, str], ...] = ()
    hand: Hand | None = None
    answer_by: dt.datetime | None = None
    until: dt.datetime | None = None


@dataclass(frozen=True, slots=True)
class Verdict:
    """A pull request's stored verdict as a take reads it (spec 159), the land window applied: its
    word, each refusal's code, message, fix and next, the `queued:` lines and the window's next
    opening"""

    word: str
    refusals: tuple[tuple[str, str, str | None, str], ...] = ()
    queued: tuple[str, ...] = ()
    opens: dt.datetime | None = None


@dataclass(frozen=True, slots=True)
class PullTake:
    """What a pull request's take reads: open, merged, labelled needs-decision, the items its open
    blocking edges wait on, its head, and its stored verdict, or why none could be read (None for
    both: no stored verdict at its head); the walk reading's until"""

    ref: ItemRef
    open: bool
    merged: bool = False
    asked: bool = False
    waits: tuple[ItemRef, ...] = ()
    head: str | None = None
    verdict: Verdict | None = None
    error: str | None = None
    until: dt.datetime | None = None


@dataclass(frozen=True, slots=True)
class GoalTake:
    """What a goal's take reads: `model.goal_state`'s needs and holder"""

    ref: ItemRef
    needs: str
    holder: Holder | None


type Subject = IssueTake | PullTake | GoalTake


def who_of(node: ItemRef, on: ItemRef | None, said: Holder, holders: Mapping[ItemRef, Holder | None]) -> Holder:
    """Spec 162 section 3: an entry on an item of the node's own repo is that item's node's
    holder; another repo's, elsewhere; otherwise (or with no holder placed) what the clause said"""
    if on is None:
        return said
    if on.repo.casefold() != node.repo.casefold():
        return Holder.ELSEWHERE
    found = holders.get(on)
    return said if found is None else found


def own_clears(subject: IssueTake) -> tuple[str, ItemRef | None]:
    """Spec 162 section 3, #3119: an issue's own clears before the chain places it: its walk
    reading's reason, else its state's note, else its condition's why; a note that lists its
    linked pull requests is never one: in progress, its open pull request merging (on it when it
    closes the issue), else its why"""
    if subject.reason:
        return subject.reason, None
    note = (subject.note or "").strip()
    if note and PULL_LIST.fullmatch(note) is None:
        return note, None
    if note and subject.state in LINKED:
        found = OPEN_LISTED.search(note)
        if found is not None:
            pull = ItemRef(subject.ref.repo, int(found["number"]))
            return f"{pull} merging", pull if pull in subject.closes else None
    return subject.why or "its next step", None


def earliest(*found: dt.datetime | None) -> dt.datetime | None:
    """`take.when`: the earliest moment given, None with none"""
    given = [at.astimezone(dt.UTC) for at in found if at is not None]
    return min(given) if given else None


def issue_take(subject: IssueTake, now: dt.datetime, holders: Mapping[ItemRef, Holder | None]) -> Take:
    """Spec 162 section 3's issue table, the first row that matches"""
    ref = subject.ref
    if not subject.open:
        return Take(Answer.NO, Action.NONE, None, (Because("state", None, "closed", CLOSED_CLEARS, Holder.NOBODY),))
    if subject.unread:
        found = tuple(
            Because("unread", on, why, f"a read of {on if on is not None else ref}", Holder.NOBODY)
            for on, why in subject.unread
        )
        return Take(Answer.UNKNOWN, Action.NONE, None, found)
    vetoes: list[dt.datetime | None] = []
    if subject.candidate is not None:
        vetoes = [
            h.until
            for h in subject.candidate.start.holds
            if h.kind is Kind.VETO and h.vetoed is None and h.until is not None and now < h.until
        ]
    when = earliest(subject.answer_by, subject.until, subject.hand.retry if subject.hand else None, *vetoes)
    if subject.candidate is None or subject.facts is None:
        clears, on = own_clears(subject)
        who = who_of(ref, on, subject.own, holders)
        reads = f"reads {subject.state}" if subject.state else "reads no state"
        return Take(Answer.NO, Action.NONE, when, (Because("state", on, reads, clears, who),))
    if subject.hand is not None:
        session = f"the session {subject.hand.session}" if subject.hand.session else "the session"
        hand = Because("hand", None, "the last tick handed it to a session", f"{session}'s end", Holder.AGENT)
        return Take(Answer.NO, Action.BUILD, when, (hand,))
    held = holds(subject.candidate, subject.facts, now)
    if not held:
        return Take(Answer.YES, Action.BUILD, when, ())
    because = tuple(
        Because(h.clause.value, h.on, h.reason, h.clears, who_of(ref, h.on, said_holder(h.holder), holders))
        for h in held
    )
    return Take(Answer.NO, Action.BUILD, when, because)


def said_holder(holder: str) -> Holder:
    """A `Held` holder read as a `model.Holder`: an item's own ref (`holder_of`'s, an item of the
    repo with no node placed) holds as nobody, its holder being unknown here"""
    return Holder(holder) if holder in set(Holder) else Holder.NOBODY


def pull_take(subject: PullTake, holders: Mapping[ItemRef, Holder | None]) -> Take:
    """Spec 162 section 3's pull request table, the first row that matches, from its stored
    verdict with the land window applied: it computes no verdict and runs no `pr_gate.py`"""
    ref = subject.ref
    when = earliest(subject.until)
    if not subject.open:
        said = "merged" if subject.merged else "closed"
        return Take(Answer.NO, Action.NONE, None, (Because("state", None, said, CLOSED_CLEARS, Holder.NOBODY),))
    if subject.asked:
        asked = Because("question", None, "it waits on your answer", f"the answer on {ref}", Holder.MAINTAINER)
        return Take(Answer.NO, Action.NONE, when, (asked,))
    if subject.waits:
        waits = tuple(
            Because("blocker", on, f"waits on {on}", f"{on} closing", who_of(ref, on, Holder.ELSEWHERE, holders))
            for on in subject.waits
        )
        return Take(Answer.NO, Action.NONE, when, waits)
    head = subject.head or "?"
    verdict = subject.verdict
    if verdict is None:
        if subject.error is not None:
            why = Because("verdict", None, subject.error, f"a read of {ref}'s stored verdict", Holder.AGENT)
        else:
            run = f"the gate's run of pr_gate.py at {head}"
            why = Because("verdict", None, f"not judged at {head}", run, Holder.AGENT)
        return Take(Answer.UNKNOWN, Action.REVIEW, when, (why,))
    if verdict.word == "READY":
        return Take(Answer.YES, Action.LAND, when, ())
    if verdict.word == "QUEUED":
        lines = verdict.queued or ("held by the land window",)
        window = tuple(Because("window", None, line, "the land window opening", Holder.NOBODY) for line in lines)
        return Take(Answer.NO, Action.LAND, earliest(when, verdict.opens), window)
    if verdict.word == "PENDING":
        ci = Because("ci", None, "its checks are pending", "its checks finishing", Holder.NOBODY)
        return Take(Answer.NO, Action.LAND, when, (ci,))
    if any(r[3] == "maintainer" for r in verdict.refusals):
        refused = tuple(
            Because(code, None, message, fix or "the maintainer's step", REFUSER.get(nxt, Holder.MAINTAINER))
            for code, message, fix, nxt in verdict.refusals
        )
        return Take(Answer.NO, Action.NONE, when, refused)
    return Take(Answer.YES, Action.REVIEW, when, ())


def take(subject: Subject, now: dt.datetime, holders: Mapping[ItemRef, Holder | None] | None = None) -> Take:
    """Spec 162 section 3: will the gate take this node, an issue, a pull request or a goal. An
    issue's rows read `holds` (D-186), never a second predicate; a pull request's its stored
    verdict; a goal is planned by product intake, never taken. `holders` are the placed holders of
    the nodes the entries name"""
    found = holders or {}
    if isinstance(subject, IssueTake):
        return issue_take(subject, now, found)
    if isinstance(subject, PullTake):
        return pull_take(subject, found)
    goal = Because("goal", None, subject.needs, subject.needs, subject.holder or Holder.NOBODY)
    return Take(Answer.NO, Action.NONE, None, (goal,))


def unread_take(why: str) -> Take:
    """Spec 162 section 2: an expanded node the read path couldn't read: unknown, and why"""
    found = Because("unread", None, why, "a read that succeeds", Holder.NOBODY)
    return Take(Answer.UNKNOWN, Action.NONE, None, (found,))
