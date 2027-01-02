"""#3843: the facts `shipmill status` shows by default, put together from what this host already keeps, with
nothing read here: the last full live read, over it what the gate's walk, sweep and triage read since, and
over both the item cache's list of the open items. Each part says when it was read, so the picture can name
its age, and the picture's own rules (the verdict, its reasons, the lines) run over the result unchanged.

A part newer than the full read replaces that read's rows of the states it covers and no other. With nothing
newer, the rows are the full read's, in its order. What only a full read finds (the goals' report, the
stalled chains, environments, milestones and the like) stays as that read left it. #3920: the goals' report a
later full `state watch` kept, the weekly retro's, replaces the full read's GOALS and PLANS rows, and a sweep
older than it leaves them so.

#4040 (S-009-66): over all of them, an open item's state as `items show` derives it from the item cache
(`ops.status_items`), where the cache's facts of it are newer than the read that placed it and give another state.
An issue then reads that state, and its rows are placed again from it; a pull request is set apart from the rows
that named it, with the row its facts give (`PullPlace`). An item whose state is unchanged keeps what the walk
recorded, its hand's retry included; one whose state changed keeps no row of its earlier state (S-009-67).
"""

import dataclasses
import datetime as dt
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from shipmill.domain.gate.gate_records import ago
from shipmill.domain.gate.hand_items import ItemsNow, items_now
from shipmill.domain.gate.kept_report import GOALS_PART, IssueReadings, Kept, KeptGoals, KeptPull, KeptWalk, Open
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_feedback import ACCEPTED, NEW_FEEDBACK, SPEC_DUE
from shipmill.domain.gate.watch_issues import UNTRUSTED, IssuesPlaced, decided_in, issue_rows
from shipmill.domain.gate.watch_landing import Placed, pull_rows, shared_rows
from shipmill.domain.gate.watch_plans import PLAN_OPEN, with_goals
from shipmill.domain.gate.watch_questions import Upgrades, triage_directions
from shipmill.domain.gate.watch_row import (
    FEEDBACK_DUE,
    HELD_ISSUES,
    ISSUES,
    NEEDS_DECISION,
    PRS_OPEN,
    PRS_PARKED,
    WatchRow,
    made,
)
from shipmill.domain.gate.watch_tiers import SWEPT, TIERS, VETOED, hold_fix
from shipmill.domain.items import label as label_names
from shipmill.domain.items.agent_as_person import Flagged
from shipmill.domain.items.item import ItemFacts, MergeState, PullFacts
from shipmill.domain.items.item_rules import BODY_AT, STATE_ROWS, facts_asked_at
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label_registry import READY, UPGRADE
from shipmill.domain.items.listing import Listed
from shipmill.domain.items.triage_rows import row_fields
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.reference import ItemRef
from shipmill.ops.status_items import CachedReading
from shipmill.policy.agents import Filler

HOLD = "HOLD"
LAND_QUEUED = "LAND_QUEUED"
PLANS = "PLANS"
# rows whose subject is the one open item they are about, `#N`: gone once it is closed
OF_AN_ITEM = frozenset(
    {
        "INCIDENT_OPEN",
        "UPGRADE_PENDING",
        "DIRECTION_PENDING",
        "CLASS_CONFLICT",
        "FIXED_DATE_NO_DATE",
        "FIXED_DATE_AT_RISK",
        "LAND_DUE",
        LAND_QUEUED,
        HOLD,
    }
)
# rows that list open items in their detail, after these words
CHAIN_CYCLE = "CHAIN_CYCLE"
LISTS = {UNTRUSTED: "", PRS_OPEN: "", PLAN_OPEN: "", "AGENT_DRAFT": "", SPEC_DUE: f"{ACCEPTED} "}
LISTS |= {FEEDBACK_DUE: f"{NEW_FEEDBACK} "}
ASKED_TIERS = frozenset({3, 4})  # the walk's tiers that read NEEDS_DECISION
# from this host's files, read again on each run, so a kept one is never shown
OF_THIS_HOST = frozenset({"LOOP", "GATE_SESSIONS_DEAD", "GATE_IDLE", "GATE_PAUSED", "GATE_RETRY", "GATE_NO_GITHUB"})
RUNS_ACTIVE = "RUNS_ACTIVE"  # over in minutes, so a kept one says nothing of now
NOT_PUBLISHED = "NOT_PUBLISHED"
# triage's states of recently closed issues, which no list of the open ones holds
CLOSED_STATES = frozenset({"SUSPECT_CLOSE", "VERIFY_CLOSED", "DECLINE_RECHECK"})
ASKED = frozenset({NEEDS_DECISION, VETOED})  # the states an answer, or a dropped label, ends
FULL_READ = "goals, plans, stalled chains and the rest"
GOALS_READ = "goals and plans"  # #3920: the goals' report a full `state watch` kept, the weekly retro's
REST_READ = "stalled chains and the rest"  # what only the full read's record gives once GOALS_READ is newer


@dataclass(frozen=True, slots=True)
class Part:
    """One part of the facts, and when it was read; at None: no record of it on this host"""

    name: str
    at: dt.datetime | None

    def text(self, now: dt.datetime) -> str:
        return f"{self.name} {'never read here' if self.at is None else f'{ago(now - self.at)} ago'}"

    def record(self) -> dict[str, object]:
        return {"part": self.name, "at": None if self.at is None else self.at.isoformat()}


TO_MERGE = "PRS_PARKED TO_MERGE"
WITH_PERSON = "PRS_PARKED WITH_PERSON"
WAITS_ON = "PRS_PARKED WAITS_ON"
AGENT_DRAFT = "AGENT_DRAFT"
AGENT_DRAFT_HELD = "AGENT_DRAFT_HELD"
DRAFT = "DRAFT"  # #4040: a person's draft, theirs until marked ready (D-67), which no row of the watch names
LAND_ROWS = frozenset({PRS_OPEN, "LAND_DUE", LAND_QUEUED, VETOED})  # a pull request in no waiting row


@dataclass(frozen=True, slots=True)
class PullPlace:
    """#4040: an open pull request set apart from the rows, placed by the row its cached facts give (S-009-66): one
    of the waiting rows `items show` reads (NEEDS_DECISION, UNTRUSTED, AGENT_DRAFT_HELD, or PRS_PARKED's WITH_PERSON
    and WAITS_ON), AGENT_DRAFT for the App's own draft, DRAFT for a person's, else PRS_OPEN, to land, as one the rows
    don't park TO_MERGE is (`reviewed_place`); with what it waits on and whom, as @login"""

    row: str
    waits: tuple[ItemRef, ...] = ()
    people: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Shown:
    """The facts put together, each part with its age, the open items no kept read has placed yet, and the open pull
    requests placed by their cached facts instead of a row (#4040)"""

    rows: tuple[WatchRow, ...]
    issues: tuple[TriageRow, ...]
    pulls: tuple[KeptPull, ...]
    people: Flagged | None
    parts: tuple[Part, ...]
    unplaced: tuple[int, ...] = ()
    goals_at: dt.datetime | None = None  # #3993: when the goals' report its rows give was read
    trusted_only: bool = False  # #4027: the issues' read gives each outsider's as UNTRUSTED
    apart: Mapping[int, PullPlace] = field(default_factory=dict)

    @property
    def partial(self) -> bool:
        return any(part.at is None for part in self.parts)

    def age(self, now: dt.datetime) -> str:
        """How old the facts are, from the newest part to the oldest, as the heading says it"""
        spans = [now - part.at for part in self.parts if part.at is not None]
        newest, oldest = ago(min(spans)), ago(max(spans))
        old = f"{newest} old" if newest == oldest else f"{newest} to {oldest} old"
        return f"{'part of the facts' if self.partial else 'facts'}, {old}"

    def value(self, now: dt.datetime, command: str) -> str:
        """The `facts` line: each part's age, what no read has placed yet, and the live read's command"""
        found = [part.text(now) for part in self.parts]
        if self.unplaced:
            found.append(f"open and not placed yet: {' '.join(f'#{n}' for n in self.unplaced)}")
        return f"{'; '.join(found)}; read now: {command} status --fresh"


def asked_at(facts: ItemFacts, bot_login: str | None) -> dt.datetime | None:
    """#3943: when the item's open question was asked, as the item cache keeps its facts: the time of the
    comment that asks it, or of its body where the body does; None while no question stands, or when the
    cache keeps no time for it. Never its text, which no read keeps (S-158-1)"""
    at = facts_asked_at(facts, bot_login)
    if at is None:
        return None
    if at == BODY_AT:
        return None if facts.body is None else facts.body.at
    return facts.comments[at].at


def newer[Found: (KeptWalk, Swept, IssueReadings, Open, KeptGoals)](
    part: Found | None, than: dt.datetime | None
) -> Found | None:
    """The part when it was read after than, which is None when nothing was"""
    return part if part is not None and (than is None or part.at > than) else None


def named(rows: Sequence[WatchRow], state: str) -> list[int]:
    return [n for row in rows if row.state == state for n in row.named]


def put(rows: Sequence[WatchRow], states: Collection[str], found: Sequence[WatchRow]) -> list[WatchRow]:
    """rows with found in the place of those of states: where the first was, else at the end"""
    at = next((i for i, row in enumerate(rows) if row.state in states), len(rows))
    before, after = rows[:at], rows[at:]
    return [*before, *found, *(row for row in after if row.state not in states)]


def pruned(row: WatchRow, open_: Collection[int], repo: str) -> list[WatchRow]:
    """The row less the items no longer open; none when it is about nothing else"""

    def left(numbers: Sequence[int]) -> tuple[int, ...]:
        return tuple(n for n in numbers if n in open_)

    if row.state in OF_AN_ITEM:
        number = row.subject.removeprefix("#")
        return [row] if not number.isdecimal() or int(number) in open_ else []
    if row.state == PRS_PARKED:
        people = tuple((n, list(who)) for n, who in row.people if n in open_)
        waits = tuple((n, list(on)) for n, on in row.waits if n in open_)
        placed = Placed((), {}, (), people, left(row.to_merge), waits, (), (), (), (), ())
        return pull_rows(repo, placed, None, None)
    if row.state == VETOED:
        return [row]  # it names closed pull requests too, which no list of the open ones holds
    if row.state == CHAIN_CYCLE:
        return [row]  # #3948: its named only say which items of its loop are the repo's own
    kept = left(row.named)
    if kept == row.named:
        return [row]
    if not kept:
        return []
    if row.state == NEEDS_DECISION:
        return shared_rows(repo, (), kept, ())
    if row.state in LISTS:
        heads = tuple((n, sha) for n, sha in row.heads if n in open_)
        return [
            dataclasses.replace(row, detail=LISTS[row.state] + " ".join(f"#{n}" for n in kept), named=kept, heads=heads)
        ]
    return [dataclasses.replace(row, named=kept)]


def still_open(
    rows: Sequence[WatchRow], read: dt.datetime, now_open: Open | None, asked: Collection[int], repo: str
) -> list[WatchRow]:
    """rows, read at read, less what a newer list of the open items no longer holds. asked: the closed issues
    whose question still waited then, which no list of the open ones holds"""
    listed = newer(now_open, read)
    if listed is None:
        return list(rows)
    return [kept for row in rows for kept in pruned(row, {*listed.listing.items, *asked}, repo)]


def pull_of(
    item: Listed, cached: tuple[dt.datetime, PullFacts] | None, before: KeptPull | None, full: dt.datetime | None
) -> KeptPull:
    """A listed pull request with what the newer of the item cache and the last full read knows of its merge
    state; GitHub's own UNKNOWN never replaces an answer"""
    known = None if cached is None else cached[1]
    if cached is not None and before is not None and full is not None:
        known = known if cached[0] > full and cached[1].merge is not MergeState.UNKNOWN else None
    draft, merge, base = False, MergeState.UNKNOWN, ""
    if known is not None:
        draft, merge, base = known.draft, known.merge, known.base
    elif before is not None:
        draft, merge, base = before.draft, before.merge, before.base
    maintainer = label_names.HUMAN in item.labels or f"{label_names.ROLE}maintainer" in item.labels
    asked = label_names.NEEDS_DECISION in item.labels
    ready = READY in item.labels
    # #3992: an edit of its body moves its updatedAt, so goals read before that say nothing of it now
    serves = None
    if cached is not None and cached[0] >= item.updated:
        serves = cached[1].serves
    elif before is not None and full is not None and full >= item.updated:
        serves = before.serves
    branch, fork, title = item.branch, item.fork, item.title
    return KeptPull(item.number, draft, merge, base, ready, maintainer, asked, branch, fork, title, serves)


def hold_rows(listed: Open, before: Sequence[WatchRow], repo: str) -> list[WatchRow]:
    """The open shipmill-hold issues: a hold the last full read saw as it gave it, a newer one by its title"""
    kept = {row.subject: row for row in before if row.state == HOLD}
    return [
        kept.get(f"#{n}") or made(HOLD, f"#{n}", listed.listing.items[n].title, hold_fix(n, repo))
        for n in sorted(listed.labelled(label_names.HOLD) - listed.requests, reverse=True)
    ]


def merged_pulls(before: Sequence[WatchRow], found: Sequence[WatchRow], forks: Collection[int]) -> Placed:
    """The pull requests to land and parked as found places them, and as before did for those of forks"""
    heads: dict[int, str] = {}
    people: dict[int, tuple[str, ...]] = {}
    to_merge: set[int] = set()
    waits: dict[int, tuple[str, ...]] = {}
    for row, wanted in [*((r, None) for r in found), *((r, forks) for r in before)]:
        if row.state in (PRS_OPEN, PRS_PARKED):
            heads |= {n: sha for n, sha in row.heads if wanted is None or n in wanted}
            people |= {n: who for n, who in row.people if wanted is None or n in wanted}
            to_merge |= {n for n in row.to_merge if wanted is None or n in wanted}
            waits |= {n: on for n, on in row.waits if wanted is None or n in wanted}
    order = {n: i for i, n in enumerate(n for r in (*found, *before) if r.state == PRS_OPEN for n in r.named)}
    ready = tuple(sorted(heads.items(), key=lambda pair: order.get(pair[0], len(order))))
    parked = tuple((n, list(who)) for n, who in people.items())
    held = tuple((n, list(on)) for n, on in waits.items())
    return Placed(ready, {}, (), parked, tuple(to_merge), held, (), (), (), (), ())


def requests_in(rows: Sequence[WatchRow]) -> frozenset[int]:
    """The pull requests tier 3's rows name"""
    found: set[int] = set()
    for row in rows:
        if row.state in TIERS[3]:
            found |= {*row.named, *row.to_merge, *(n for n, _ in row.people), *(n for n, _ in row.waits)}
            number = row.subject.removeprefix("#")
            found |= {int(number)} if number.isdecimal() else set()
    return frozenset(found)


def walked_over(
    rows: Sequence[WatchRow],
    walk: KeptWalk,
    found: Sequence[WatchRow],
    forks: Collection[int],
    tag: str | None,
    repo: str,
) -> list[WatchRow]:
    """rows with the walk's tiers in the place of their states, its rows found. ISSUES is triage's reading's
    to give, NEEDS_DECISION is shared with it, and what the sweep reads is the sweep's. The walk reads less
    than the full read: no outsider's pull request (D-16), so those of forks it doesn't name stay as they were,
    and the newest version tag alone, tag, so an older one missing from PyPI stays"""
    states = {state for tier in walk.tiers for state in TIERS.get(tier, ())} - {ISSUES, NEEDS_DECISION, *SWEPT}
    if NOT_PUBLISHED in states:
        checked = {tag, *(row.subject for row in found if row.state == NOT_PUBLISHED)}
        older = [row for row in rows if row.state == NOT_PUBLISHED and row.subject not in checked]
        found = [*found, *older]
    if 3 in walk.tiers and forks:
        placed = pull_rows(repo, merged_pulls(rows, found, forks), None, None)
        fixes = {row.state: row.fix for row in (*rows, *found)}
        others = [row for row in found if row.state not in (PRS_OPEN, PRS_PARKED)]
        found = [*others, *(dataclasses.replace(row, fix=fixes[row.state]) for row in placed)]
    merged = list(rows)
    for state in sorted(states):
        merged = put(merged, {state}, [row for row in found if row.state == state])
    if 3 in walk.tiers:  # only a full read says a pull request is queued: one the walk places has left the queue
        gone = {f"#{n}" for n in requests_in(found)}
        merged = [row for row in merged if row.state != LAND_QUEUED or row.subject not in gone]
    if 6 in walk.tiers:  # the specs nobody split, which tier 6 reads beside the issues
        merged = [row for row in merged if not (row.state == ISSUES and row.spec)]
        end = max((i + 1 for i, row in enumerate(merged) if row.state == ISSUES), default=len(merged))
        merged[end:end] = [row for row in found if row.state == ISSUES and row.spec]
    return merged


def swept_over(
    rows: Sequence[WatchRow], swept: Sequence[WatchRow], repo: str, newer_kept: Collection[str] = ()
) -> list[WatchRow]:
    """rows with the sweep's in the place of the states it reads. The goals due for a plan stay the full
    read's, since no sweep reads them (D-165), and so does a report-only FEEDBACK_DUE. newer_kept: the states a
    record newer than the sweep gave, which stay as it gave them (#3920)"""
    merged = list(rows)
    for state in (*SWEPT, PLAN_OPEN):  # the plans waiting on an answer are the sweep's too (S-149-8)
        if state in newer_kept:
            continue
        before = [row for row in rows if row.state == state]
        if state == FEEDBACK_DUE and any(row.report_only for row in before):
            continue
        found = [row for row in swept if row.state == state]
        if state == PLANS:
            found = with_goals(next(iter(found), None), next(iter(before), None), repo)
        merged = put(merged, {state}, found)
    return merged


def placed_issues(
    repo: str, rows: Sequence[WatchRow], issues: Sequence[TriageRow], owned: frozenset[int]
) -> tuple[list[WatchRow], IssuesPlaced]:
    """rows with the issues' own in the place of theirs, as the watch places triage's rows (`issue_rows`),
    and that placement. The specs nobody split are no issue's, and stay"""
    untrusted = frozenset(named(rows, UNTRUSTED))
    found = issue_rows(repo, issues, True, Upgrades([], [], owned), untrusted, triage_directions(issues))
    unsplit = [row for row in rows if row.state == ISSUES and row.spec]
    held = [row for row in found.rows if row.state == HELD_ISSUES]
    acted = [row for row in found.rows if row.state == ISSUES]
    return put(put(rows, {ISSUES}, [*acted, *unsplit]), {HELD_ISSUES}, held), found


def asked_in(walked: Sequence[WatchRow]) -> dict[int, str]:
    """The state a walk's tier 4 read each question it names in: one it hands, says waits, or vetoed"""
    found = decided_in(walked) | dict.fromkeys(named(walked, NEEDS_DECISION), NEEDS_DECISION)
    return found | dict.fromkeys(named(walked, VETOED), VETOED)


def asked_over(
    issues: Sequence[TriageRow], walked: Sequence[WatchRow], trusted: Collection[int], listed: Open | None
) -> tuple[TriageRow, ...]:
    """issues with what a newer walk's tier 4 read of the questions: one it hands, or says waits, is in that
    state. One it no longer names has left the state it had, for one no read has placed yet, so it goes. An
    issue the gate isn't known to trust is one tier 4 leaves out, so its state stays"""
    found = asked_in(walked)
    placed: list[TriageRow] = []
    for issue in issues:
        state = found.get(issue.number)
        if state is not None and state != issue.state:
            placed.append(dataclasses.replace(issue, state=state, note="", **row_fields(state)))
        elif state is not None or issue.state not in ASKED or issue.number not in trusted:
            placed.append(issue)
    seen = {i.number for i in issues}
    items = {} if listed is None else listed.listing.items
    for number, state in found.items():
        if number in items and number not in seen and items[number].kind is not Kind.PULL:
            row = {"number": number, "state": state, "title": items[number].title, "note": "", **row_fields(state)}
            placed.append(TriageRow.of(row))
    return tuple(placed)


def of_closed(issue: TriageRow) -> bool:
    """Whether triage read the issue as a closed one"""
    return issue.closed or issue.state in CLOSED_STATES


def shared_over(
    rows: Sequence[WatchRow], state: str, issues: Sequence[int], placed: Collection[int], repo: str
) -> list[WatchRow]:
    """rows with the row of state naming issues, and what it named that isn't among the placed ones"""
    numbers = [*issues, *(n for n in named(rows, state) if n not in placed)]
    vetoed, waiting = (numbers, ()) if state == VETOED else ((), numbers)
    return put(rows, {state}, shared_rows(repo, vetoed, waiting, ()))


def items_of(
    rows: Iterable[WatchRow],
    issues: Iterable[TriageRow],
    pulls: Iterable[KeptPull],
    maintainers: Callable[[], Iterable[Filler]],
) -> ItemsNow:
    """#4028: where the rows put the open items, for when the gate takes each it handed out again"""
    return items_now(rows, issues, {p.number: p.maintainer for p in pulls}, lambda: [str(m) for m in maintainers()])


def after(changed_at: dt.datetime, placed_at: dt.datetime | None) -> bool:
    """#4040: whether facts that last changed at changed_at, read or written through by shipmill since, are newer
    than the read that placed an item, at placed_at, None for none"""
    return placed_at is None or changed_at > placed_at


def cached_issue(reading: CachedReading, before: TriageRow | None, title: str) -> TriageRow:
    """#4040: an open issue as its cached reading gives it, with the fields of its state's row and the holder its
    own reading gives, as the triage read's row holds it; what it waits on comes from its facts. Its title and parent
    stay those of the read before, which no state changes"""
    state = reading.state or ""
    blocked = tuple(str(r) for r in reading.blocked_by)
    depends = tuple(str(r) for r in reading.waits if str(r) not in blocked)
    row = {
        "number": reading.number,
        "state": state,
        "title": title if before is None else before.title,
        "note": reading.note,
        **row_fields(state),
        "holder": reading.held_by.value,
        "parent": None if before is None else before.parent,
        "assignees": list(reading.assignees) if state == "WITH_PERSON" else None,
        "blocked_by": list(blocked) or None,
        "depends": list(depends) or None,
    }
    return TriageRow.of(row)


def cached_issues(
    issues: Sequence[TriageRow],
    cached: Mapping[int, CachedReading],
    listed: Open,
    placed_at: Callable[[int], dt.datetime | None],
) -> tuple[TriageRow, ...]:
    """#4040 (S-009-66): issues with each open one's state as the item cache gives it, where its facts there are
    newer than the read that placed it (placed_at) and give another state, and with the listed open issues no read
    placed that the cache keeps. A state no triage row has leaves the issue as the read placed it"""
    items = listed.listing.items
    found: list[TriageRow] = []
    for issue in issues:
        reading = cached.get(issue.number)
        if (
            reading is None
            or reading.kind is not Kind.ISSUE
            or of_closed(issue)
            or reading.state == issue.state
            or reading.state not in STATE_ROWS
            or not after(reading.changed_at, placed_at(issue.number))
        ):
            found.append(issue)
            continue
        found.append(cached_issue(reading, issue, issue.title))
    seen = {i.number for i in issues}
    for number, reading in sorted(cached.items()):
        listed_one = items.get(number)
        if number in seen or listed_one is None or listed_one.kind is not Kind.ISSUE:
            continue
        if reading.kind is Kind.ISSUE and reading.state in STATE_ROWS:
            found.append(cached_issue(reading, None, listed_one.title))
    return tuple(found)


def pull_row_of(rows: Sequence[WatchRow], number: int) -> str | None:
    """#4040: the row the rows place an open pull request in, as `status` reads them: a waiting row, PRS_OPEN for one
    of the rows that land it (LAND_ROWS), or None for none"""
    for state in (NEEDS_DECISION, UNTRUSTED, AGENT_DRAFT_HELD, AGENT_DRAFT):
        if number in named(rows, state):
            return state
    for row in rows:
        if row.state != PRS_PARKED:
            continue
        if number in row.to_merge:
            return TO_MERGE
        if any(n == number for n, _ in row.people):
            return WITH_PERSON
        if any(n == number for n, _ in row.waits):
            return WAITS_ON
    landing = {row.subject for row in rows if row.state in ("LAND_DUE", LAND_QUEUED)}
    if any(number in named(rows, state) for state in (PRS_OPEN, VETOED)) or f"#{number}" in landing:
        return PRS_OPEN
    return None


def pull_place(reading: CachedReading) -> PullPlace:
    """#4040: where an open pull request's cached reading puts it: its waiting row, else a draft's, else to land"""
    row = reading.state
    if row is None:
        row = (AGENT_DRAFT if reading.by_app else DRAFT) if reading.draft else PRS_OPEN
    return PullPlace(row, reading.waits, tuple(f"@{login}" for login in reading.assignees))


def reviewed_place(place: PullPlace, row: str | None) -> PullPlace:
    """#4040: where a pull request goes by its cached reading, with TO_MERGE only where the rows give it too: that
    reading doesn't ask the merge gate whether a session must review it first, which takes GitHub calls, and status
    lists to merge only what the watch places in TO_MERGE (D-239), so one the rows don't is to land, as an unlabelled
    one is"""
    if place.row == TO_MERGE and row != TO_MERGE:
        return dataclasses.replace(place, row=PRS_OPEN)
    return place


def numbers_in(rows: Sequence[WatchRow]) -> set[int]:
    """Every item number the rows name, in a list or as their subject"""
    found: set[int] = set()
    for row in rows:
        found |= {*row.named, *row.to_merge, *(n for n, _ in row.people), *(n for n, _ in row.waits)}
        found |= {n for n, _ in row.heads}
        number = row.subject.removeprefix("#")
        found |= {int(number)} if number.isdecimal() else set()
    return found


def set_apart(
    rows: Sequence[WatchRow],
    cached: Mapping[int, CachedReading],
    listed: Open,
    placed_at: Callable[[int], dt.datetime | None],
    repo: str,
) -> tuple[list[WatchRow], dict[int, PullPlace]]:
    """#4040 (S-009-66, S-009-67): the rows less each open pull request whose cached facts are newer than the read
    that placed it (placed_at; any, for one no row names) and give it another row, and where each of those goes"""
    apart: dict[int, PullPlace] = {}
    for number in sorted(listed.requests):
        reading = cached.get(number)
        if reading is None or reading.kind is not Kind.PULL:
            continue
        row = pull_row_of(rows, number)
        if row is not None and not after(reading.changed_at, placed_at(number)):
            continue
        place = reviewed_place(pull_place(reading), row)
        if place.row != row:
            apart[number] = place
    if not apart:
        return list(rows), apart
    keep = numbers_in(rows) - set(apart)
    return [left for row in rows for left in pruned(row, keep, repo)], apart


def together(repo: str, kept: Kept, tag: str | None = None, cached: Mapping[int, CachedReading] | None = None) -> Shown:
    """The facts of repo from what this host keeps; tag is the newest version tag there was at the walk, the
    one it checked on PyPI; cached: each open item's reading from the item cache (#4040, `ops.status_items`), which
    places it where it is newer than the read that did. Refused without a read that placed the issues
    (`Kept.answers`), as there is nothing to answer from"""
    if not kept.answers:
        raise ValueError(f"{repo}: this host keeps no read of the issues to answer from")
    report = kept.report
    full = None if report is None else report.at
    walk, swept = newer(kept.walk, full), newer(kept.swept, full)
    readings, listed = newer(kept.readings, full), newer(kept.open, full)
    base = () if report is None else report.rows
    rows = [row for row in base if row.state not in OF_THIS_HOST and row.state != RUNS_ACTIVE]
    asked_closed = {
        i.number for i in (() if report is None else report.issues) if i.closed and i.state == NEEDS_DECISION
    }
    if full is not None:
        rows = still_open(rows, full, listed, asked_closed, repo)
    goals = newer(kept.goals, full)  # #3920: each part from the newest record that has it
    if goals is not None:
        for state in sorted(GOALS_PART):
            rows = put(rows, {state}, [row for row in goals.rows if row.state == state])
    walked = [] if walk is None else still_open(walk.rows, walk.at, listed, asked_closed, repo)
    tiers = frozenset() if walk is None else frozenset(walk.tiers)
    pulls = () if report is None else report.pulls
    # an outsider can push no branch here, so its pull request is a fork's; the walk reads none of an outsider's
    forks = {p.number for p in pulls if p.fork} - requests_in(walked)
    asked_before = named(rows, NEEDS_DECISION)
    if walk is not None:
        rows = walked_over(rows, walk, walked, forks, tag, repo)
    if swept is not None:
        kept_goals = GOALS_PART if goals is not None and goals.at >= swept.at else frozenset()
        rows = swept_over(rows, still_open(swept.rows, swept.at, listed, (), repo), repo, kept_goals)
    if listed is not None:
        rows = put(rows, {HOLD}, hold_rows(listed, rows, repo))

    before = () if report is None else report.issues
    issues, issues_at = before, full
    if readings is not None:  # with no full read, always so (`Kept.answers`)
        placed_now = {i.number for i in readings.issues}  # one reopened since is an open issue again
        closed = (i for i in before if of_closed(i) and i.number not in placed_now)
        issues, issues_at = (*readings.issues, *closed), readings.at
    by_walk: set[int] = set()  # #4040: the issues the walk's questions placed, at its time
    asked_by_walk = asked_in(walked) if 4 in tiers else {}  # #4040: the questions, of both, the walk placed
    if walk is not None and 4 in tiers and newer(walk, issues_at) is not None:
        read = () if kept.readings is None else kept.readings.issues
        trusted = {i.number for i in read if i.state != UNTRUSTED}
        earlier = {i.number: i for i in issues}
        issues = asked_over(issues, walked, trusted, listed)
        # one it names in the state triage gave is placed by the walk too, at the walk's time
        by_walk = {i.number for i in issues if earlier.get(i.number) != i or i.number in asked_by_walk}
    current = newer(listed, issues_at)
    if current is not None:
        open_now = current.listing.items
        issues = tuple(i for i in issues if of_closed(i) != (i.number in open_now))
    if cached and listed is not None:
        walk_at = None if walk is None else walk.at
        issues = cached_issues(issues, cached, listed, lambda n: walk_at if n in by_walk else issues_at)
    if readings is not None or issues != before or tiers & ASKED_TIERS:
        owned = frozenset() if listed is None else listed.labelled(UPGRADE)
        placed_rows, placed = placed_issues(repo, rows, issues, owned)
        # what only a pull request's row says, or an upgrade issue's, which triage's readings don't place
        elsewhere = {i.number for i in (*before, *issues)} - owned
        if readings is not None or issues != before:
            rows = shared_over(placed_rows, VETOED, placed.vetoed, elsewhere, repo)
        asked = [n for n in named(walked, NEEDS_DECISION) if n not in elsewhere]
        # tier 4 reads the questions of both; tier 3 the pull requests' alone; neither an outsider's (D-16)
        requests = {p.number for p in pulls}
        reread = {3: requests - forks, 4: {*asked_before} - forks}
        answered = {n for tier, numbers in reread.items() if tier in tiers for n in numbers}
        asked += [n for n in asked_before if n not in elsewhere and n not in answered]
        rows = put(rows, {NEEDS_DECISION}, shared_rows(repo, (), [*placed.waiting, *asked], ()))

    unplaced: tuple[int, ...] = ()
    apart: dict[int, PullPlace] = {}
    if cached and listed is not None:  # #4040: a pull request's rows are the walk's tier 3's, else the full read's
        pulls_at = walk.at if walk is not None and 3 in tiers else full
        walk_at = None if walk is None else walk.at  # and its question tier 4's, where the walk named it
        rows, apart = set_apart(rows, cached, listed, lambda n: walk_at if n in asked_by_walk else pulls_at, repo)
    if listed is not None:
        before_pulls = {p.number: p for p in pulls}
        numbers = sorted(listed.requests, reverse=True)
        items = listed.listing.items
        pulls = tuple(pull_of(items[n], listed.pulls.get(n), before_pulls.get(n), full) for n in numbers)
        seen = {i.number for i in issues} | {*before_pulls} | requests_in(rows) | set(apart)
        seen |= {n for row in rows if row.state in (HOLD, "UPGRADE_PENDING") for n in items if row.subject == f"#{n}"}
        unplaced = tuple(sorted(n for n in items if n not in seen))
    parts = [
        *([Part("open items", listed.at)] if listed is not None else []),
        *([Part("issues", readings.at)] if readings is not None else []),
        *([Part(f"the gate's walk (tiers {' '.join(map(str, walk.tiers))})", walk.at)] if walk is not None else []),
        *([Part("its sweep", swept.at)] if swept is not None else []),
        *([Part(GOALS_READ, goals.at), Part(REST_READ, full)] if goals is not None else [Part(FULL_READ, full)]),
    ]
    people = None if report is None else report.people
    goals_at = full if goals is None else goals.at
    told = readings is not None and readings.trusted_only
    return Shown(tuple(rows), tuple(issues), pulls, people, tuple(parts), unplaced, goals_at, told, apart)
