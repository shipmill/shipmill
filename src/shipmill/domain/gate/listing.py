"""The listing of `gate --dry-run --walk` (spec 141): one reading per open item, from what the gate's walk
(`reconcile.walk`) met and the reads the tick already made, and its JSON record. A tick's items (spec 149) are
built of the same readings (`tick_items`), and its text is `views.gate`'s. Lifted from `walk.py` (spec 173,
slice 15)"""

import datetime as dt
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import Hand
from shipmill.domain.gate.item_identity import subjects, whole_number
from shipmill.domain.gate.item_status import accepts, answer_dates, parse_issues
from shipmill.domain.gate.start import Held
from shipmill.domain.gate.taken_again import Again, Seen, taken_again
from shipmill.domain.gate.triage_line import waits_on as issue_waits_on
from shipmill.domain.gate.walk_order import LANDING, tier_of
from shipmill.domain.gate.walk_records import Questions
from shipmill.domain.gate.walked import Met, Walked
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.grammar import NAMED_NUMBER, ROW_PART, WAITED
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import Item, ItemFacts
from shipmill.domain.items.item_links import local_holds, waiters
from shipmill.domain.items.item_rules import Roles, held_by
from shipmill.domain.items.item_text import loose_labels, maintainers_item
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.state import PLAN_ROW, WAITING, PullRow, cleared_by, plan_waits, waiting_holder
from shipmill.domain.items.walk import DIRECT_CLAUSES, ClauseHold, Next, Placement, Reading, Walk, chain, next_of
from shipmill.domain.reference import ItemRef

LISTING_SCHEMA = 2  # S-141-1: `gate --dry-run --walk --json`'s listing keys, raised from queue's 1
LISTING_ROOM = 1_000_000  # S-141-3: a listing's walk holds every untaken item, so it reads every tier to its end
REPORT_ROWS = frozenset({"NEEDS_DECISION", "UNTRUSTED", "AGENT_DRAFT_HELD", "VETOED", PLAN_ROW})  # S-149-8: a plan


@dataclass(frozen=True, slots=True)
class GateVerdict:
    """S-141-5: pr_gate.py's verdict of one pull request as the merge reads it: its word, the full
    head its line names (None without one), and its lines as printed, the verdict line first"""

    word: str
    head: str | None
    lines: tuple[str, ...]

    def record(self) -> dict[str, object]:
        return {"verdict": self.word, "head": self.head, "lines": list(self.lines)}


@dataclass(frozen=True, slots=True)
class Verdicts:
    """S-141-5: what `script pr-gate` read for the listing in one go: each pull request's verdict it printed, and the
    first line of what it said when it exited 2 or left a pull request out"""

    read: Mapping[int, GateVerdict]
    error: str | None = None


LISTING_VIEWS = ("holder", "tier")
"""S-141-6: the orders of a listing's text, the first the default"""

type VerdictRead = Callable[[Sequence[int], Path, str | None], Verdicts]
"""S-141-5: the port the listing's verdicts come through: the open pull requests, the checkout and the bot
login in, each verdict or the read's error out (`commands.script_pr__gate.listing_verdicts`)"""


@dataclass(frozen=True, slots=True)
class ListingReads:
    """S-141-1: what a listing reads beside its walks, each a read the tick already made: the
    checkout it ran in, tier 6's triage_state.py reading of every open issue (snapshot.json's,
    by number) and the roles it was read with, each open pull request's not-closed dependency
    targets, and the pr_gate.py run"""

    checkout: str
    triage: Mapping[int, Mapping[str, Any]]
    roles: Roles | None
    pull_waits: Mapping[int, tuple[ItemRef, ...]]
    verdicts: Verdicts


def row_names(row: WatchRow) -> dict[int, tuple[str, str]]:
    """S-141-1: the open items a watch row names, each with the row as the listing names it (an
    ISSUES row by its triage state, a PRS_PARKED row by its part) and its part of the detail"""
    numbers = subjects(row)
    if numbers is not None:
        return {n: (row.kind, row.detail) for n in numbers}
    if row.state == "PRS_PARKED":
        found: dict[int, tuple[str, str]] = {}
        for part in row.detail.split("; "):
            word, _, rest = part.partition(" ")
            for m in ROW_PART.finditer(rest):
                found.setdefault(int(m[1]), (f"PRS_PARKED {word}", f"{word} {m[0]}"))
        return found
    if row.state in REPORT_ROWS:
        return {int(m[1]): (row.state, m[0]) for m in ROW_PART.finditer(row.detail)}
    if (own := NAMED_NUMBER.fullmatch(row.subject)) is not None:
        return {int(own[1]): (row.kind, row.detail)}
    return {}


def handed_subjects(found: Walked) -> tuple[int, ...]:
    """The subjects a walk's items hold, in walk order: its first item's, then its more's"""
    items = ([] if found.item is None else [found.item]) + [p.item for p in found.more]
    named = ((subjects(item), item) for item in items)
    return tuple(dict.fromkeys(n for found, item in named for n in (whole_number(item) if found is None else found)))


def utc(at: dt.datetime) -> str:
    """A time as a listing's reason names it: `2026-12-13 09:12`, before ` UTC`"""
    return at.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M")


def iso(at: dt.datetime | None) -> str | None:
    return None if at is None else at.astimezone(dt.UTC).isoformat()


@dataclass(frozen=True, slots=True)
class WalkStatus:
    """One item's walk status before its record: S-141-1's walk, reason, until, session, own
    holder, and a held one's clause; S-149-10: walk None for an item a tick didn't walk, its
    reason saying why"""

    walk: Walk | None
    reason: str
    own: Holder
    until: dt.datetime | None = None
    session: str | None = None
    clause: ClauseHold | None = None


def met_again(seen: Met, hand: Hand, retry: dt.timedelta, idle_days: int) -> Again:
    """#4028: when the walk takes the subject again, by its own rule at the moment that decided what it met: a hand
    that holds its subject read nothing of it yet, and an idle one is past its hold and unchanged"""
    if seen.walk is Walk.IDLE:
        return taken_again(hand, hand.retried(retry), retry, idle_days, Seen(unchanged=True, waits=hand.waits))
    unread = Seen(unchanged=False if subjects(seen.row) is None else None)  # a whole item is never idle
    return taken_again(hand, hand.at, retry, idle_days, unread)


def met_status(
    n: int, seen: Met, handing: Sequence[int], order: Sequence[int], repo: str, retry: dt.timedelta, idle_days: int
) -> WalkStatus | None:
    """S-141-2: the status of a subject a tier's row named, as the walk met it; None for a held
    one, whose holder the listing reads from the item"""
    hand = seen.hand
    if seen.walk is Walk.HAND:
        if n in handing:
            return WalkStatus(Walk.HAND, f"would hand: tier {seen.tier} {seen.row.kind}", Holder.AGENT)
        at = order.index(n)
        before = next((m for m in reversed(order[:at])), None)
        reason = "due" if before is None else f"due: after #{before}"
        return WalkStatus(Walk.DUE, reason, Holder.AGENT)
    if seen.walk is Walk.CLAIMED and seen.claim is not None:
        until = seen.claim.until.value
        reason = f"claimed by {seen.claim.holder} until {utc(until)} UTC"
        return WalkStatus(Walk.CLAIMED, reason, Holder.AGENT, until)
    if hand is None:
        return None
    again = met_again(seen, hand, retry, idle_days)
    given = f"handed to session {hand.session} at {utc(hand.at)} UTC"
    if seen.walk is Walk.RUNNING:
        return WalkStatus(Walk.RUNNING, f"running in session {hand.session}", Holder.AGENT, session=hand.session)
    if seen.walk is Walk.HANDED:
        retried = hand.retried(retry)
        ended = "" if hand.ended is None else f", ended {hand.ended.value}"
        reason = f"{given}{ended}; handed again {again.said}"
        return WalkStatus(Walk.HANDED, reason, Holder.AGENT, retried, hand.session)
    if seen.walk is Walk.BACKOFF:
        retried = hand.retried(retry)
        end = "" if hand.ended is None else hand.ended.value
        reason = f"{given}, ended {end}; retried {again.said}"
        return WalkStatus(Walk.BACKOFF, reason, Holder.ATTENTION, retried, hand.session)
    if seen.walk is Walk.IDLE:
        since = f"idle since {utc(hand.at)} UTC"
        if hand.waits is not None:
            other = hand.waits.repo.casefold() != repo.casefold()
            own = Holder.ELSEWHERE if other else Holder.NOBODY
            return WalkStatus(Walk.IDLE, f"{since}: waits on {hand.waits}", own, session=hand.session)
        return WalkStatus(Walk.IDLE, f"{since}: handed again {again.said}", Holder.NOBODY, again.at, hand.session)
    return None


def clause_of(held: Held, repo: str) -> ClauseHold:
    """S-149-1: a held reading's clause, with the open item of this repo its holder comes through
    when spec 130 names one: a clause whose holder is nobody by itself is held through its item, and
    one with a holder of its own (a stack's maintainer, another repo's elsewhere) through none"""
    if str(held.clause) in DIRECT_CLAUSES:
        return ClauseHold(held.clause)
    on = held.on
    if held.holder is Holder.NOBODY and on is not None and on.repo.casefold() == repo.casefold():
        return ClauseHold(held.clause, on.number)
    return ClauseHold(held.clause)


def held_status(held: tuple[Held, ...], waiting: Holder, questions: Questions | None, repo: str) -> WalkStatus:
    """S-141-2, S-149-1: a held candidate: its first clause, its reason (a questions limit as spec
    141 words it), and its own holder: a direct clause's, or the item's waiting one"""
    first = held[0]
    clause = clause_of(first, repo)
    if first.clause is Clause.QUESTIONS and questions is not None:
        reason = f"questions limit: {len(questions.waiting)} wait on you"
    else:
        reason = f"{first.clause}: {first.reason}"
    if str(first.clause) in DIRECT_CLAUSES:
        own = first.holder
    elif clause.on is None and first.holder is Holder.ELSEWHERE:
        own = Holder.ELSEWHERE
    else:
        own = waiting
    return WalkStatus(Walk.HELD, reason, own, clause=clause)


@dataclass(frozen=True, slots=True)
class Listed:
    """S-141-1: the listing: the repo, the checkout it ran in, one reading per open item ascending
    by number, each reading's tier-and-row place in the walk's order (None for an item no tier's
    row names), and the open issue and pull request counts; S-149-5, S-149-6: each reading placed
    through its chain by chain, run once over the readings; S-149-9: what the walk takes and
    what an answer frees, by next_of"""

    repo: str
    checkout: str
    readings: tuple[Reading, ...]
    places: Mapping[int, tuple[int, int, int] | None]
    placed: Mapping[int, Placement]
    next: Next

    @property
    def issues(self) -> int:
        return sum(1 for r in self.readings if r.item.kind is Kind.ISSUE)

    @property
    def pulls(self) -> int:
        return sum(1 for r in self.readings if r.item.kind is Kind.PULL)

    def split(self) -> dict[str, dict[str, list[int]]]:
        """S-094-1's seven holders, each item on its record's holder, placed through its chain
        (spec 149, section 4)"""
        found: dict[str, dict[str, list[int]]] = {h.value: {"issues": [], "pulls": []} for h in Holder}
        for r in self.readings:
            holder = self.placed[r.number].holder
            found[holder.value]["issues" if r.item.kind is Kind.ISSUE else "pulls"].append(r.number)
        return found

    def record(self) -> dict[str, object]:
        """S-141-1: the keys `--json` prints beside the decision's, schema first"""
        return {
            "schema": LISTING_SCHEMA,
            "repo": self.repo,
            "checkout": self.checkout,
            "totals": {"issues": self.issues, "pulls": self.pulls},
            "split": self.split(),
            "items": [reading_record(r, self.placed[r.number]) for r in self.readings],
            "next": self.next.record(),  # S-149-9
        }

    def place(self, reading: Reading) -> tuple[int, int, int]:
        found = self.places[reading.number]
        if found is None:
            raise ValueError(f"#{reading.number} has no place in the walk's order")
        return found


def reading_record(reading: Reading, placement: Placement) -> dict[str, object]:
    """S-141-1: one open item's record; S-149-5: its holder placed through its chain, beside its
    own, the chain, its root, and what clears the root; S-149-7: its last activity, its title, and
    a held reading's clause"""
    item = reading.item
    return {
        "number": item.number,
        "kind": item.kind.value,
        "row": item.row,
        "tier": item.tier,
        "state": item.state,
        "note": item.note if item.kind is Kind.ISSUE else None,
        "walk": None if reading.walk is None else reading.walk.value,
        "reason": reading.reason,
        "until": reading.until,
        "session": reading.session,
        "holder": placement.holder.value,
        "own": reading.own.value,
        "chain": list(placement.chain),
        "root": f"#{placement.root}",
        "clears": placement.clears,
        "verdict": None if reading.verdict is None else dict(reading.verdict),
        "verdict_error": reading.verdict_error,
        "waits_on": [str(r) for r in item.facts.waits_on],
        "accept": item.accept,
        "parent": None if item.facts.parent is None else str(item.facts.parent),
        "blocks": [w.record() for w in item.blocks],
        "answer_by": item.answer_by,
        "since": item.facts.since,
        "title": item.facts.title,
        "clause": None if reading.clause is None else str(reading.clause.clause),
    }


@dataclass(frozen=True, slots=True)
class RowsRead:
    """The walk's rows as item_status's row readers read them (S-141-1: accept, answer_by)"""

    rows: Sequence[WatchRow]


def listing(
    repo: str,
    decided: Walked,
    listed: Walked,
    trace: Mapping[int, Met],
    changes: Changes,
    reads: ListingReads,
    lands: bool,
    retry: dt.timedelta,
    idle_days: int,
    unreached: Callable[[Item], str | None] | None = None,
) -> Listed:
    """S-141-1 to S-141-5: one reading per open issue (tier 6's triage_state.py readings) and
    open pull request (the change check's), ascending: the status the listing's walk gave it as
    it met it (trace; the items the tick's own walk, decided, hands read hand, the rest it would
    hand due), observe for a land row under land observe, else waiting with the holder of
    WAITING; each pull request with pr_gate.py's verdict, or the run's error. Its facts that
    decide no holder come from the rows and readings the walks read, with no read of their own.
    S-149-8: a goal plan the walk's tier 7 read names on its PLAN_OPEN row is a reading too, an
    issue on that row. S-149-10: unreached, a tick's, gives an item its walk didn't meet the reason
    it didn't reach it, which reads walk None"""
    roles = reads.roles
    mine = set() if roles is None else {name.casefold() for name in (*roles["maintainer"][0], *roles["maintainer"][1])}
    readings = {int(n): dict(r) for n, r in reads.triage.items()}
    issues = {i.number: i for i in parse_issues("\n".join(json.dumps(r) for r in readings.values()))}
    holders = {n: Holder(held_by(r, roles)) for n, r in readings.items()}
    known = changes.known.get("prs", [])
    prs = {int(p["number"]): p for p in (known if isinstance(known, list) else []) if isinstance(p, dict)}
    handing = handed_subjects(decided)
    order = handed_subjects(listed)
    rows = listed.rows
    named: dict[int, tuple[WatchRow, str, str]] = {}  # the first row naming each item, its row name and part
    for row in rows:
        for n, (name, part) in row_names(row).items():
            named.setdefault(n, (row, name, part))
    plans = {n for row in rows if row.state == PLAN_ROW for n in row_names(row)}  # S-149-8
    kinds = {n: Kind.ISSUE for n in (*issues, *plans)} | {n: Kind.PULL for n in changes.pulls}
    observed = {} if lands else {n: r for r in rows if r.state in LANDING for n in row_names(r)}
    walk_rows = {r.kind: at for at, r in reversed(list(enumerate(rows)))}  # each row name's first place
    dates = answer_dates(RowsRead(rows))

    def pull_row(n: int) -> PullRow:
        found = named.get(n)
        name = None if found is None or found[1] not in WAITING else found[1]
        node = prs.get(n, {})
        labels = loose_labels(node.get("labels", []))
        assigned = {str(a.get("login")).casefold() for a in node.get("assignees", []) if isinstance(a, dict)}
        refs = [] if found is None else [ref[1] for ref in WAITED.finditer(found[2])]
        return PullRow(
            name,
            draft=node.get("isDraft") is True and name is None,
            maintainers=maintainers_item(labels) and bool(assigned & mine),
            elsewhere=any(r.casefold() != repo.casefold() for r in refs),
        )

    def base(n: int) -> Item:
        kind = kinds[n]
        issue = issues.get(n)
        reading = readings.get(n, {})
        pull = changes.pulls.get(n)
        seen = trace.get(n)
        land = observed.get(n)
        row_name = None
        tier = None
        if seen is not None:
            row_name, tier = seen.row.kind, seen.tier
        elif land is not None:
            row_name, tier = land.kind, tier_of(land)
        elif n in named:
            row_name = named[n][1]
        if n in plans:  # S-149-8: a plan reads its PLAN_OPEN row, whatever row met or named it first
            row_name = PLAN_ROW
        waits = issue_waits_on(repo, issue) if issue is not None else reads.pull_waits.get(n, ())
        since = reading.get("updated") if kind is Kind.ISSUE else None if pull is None else iso(pull.updated)
        facts = ItemFacts(
            ItemRef(repo, n),
            kind,
            title=None if issue is None else issue.title,
            updated_at=since if isinstance(since, str) else None,
            waits_on=tuple(dict.fromkeys(waits)),
            parent=None if issue is None else issue.parent,
        )
        return Item(
            facts,
            Holder.NOBODY,
            None,
            None if issue is None else accepts(RowsRead(rows), issue),
            "",
            "",
            None,
            (),
            answer_by=dates.get(n) if kind is Kind.ISSUE else None,
            state=None if issue is None else issue.state,
            note=None if issue is None else issue.note,
            row=row_name,
            tier=tier,
        )

    def waiting(n: int, item: Item) -> WalkStatus:
        if item.kind is Kind.ISSUE:
            own = waiting_holder(item, held_by=holders.get(n))
            if item.row == PLAN_ROW:  # S-149-8: a goal plan waits on the maintainer's accept
                return WalkStatus(Walk.WAITING, f"{PLAN_ROW}: {plan_waits(item.answer_by)}", own)
            clears = cleared_by(item.state, item.note)  # S-173-32: never its list of linked pull requests
            return WalkStatus(Walk.WAITING, f"{item.state}: {clears}" if clears else f"{item.state}", own)
        pull = pull_row(n)
        own = waiting_holder(item, pull=pull)
        found = named.get(n)
        if found is not None:
            reason = f"{found[1]}: {found[2]}"
        else:
            reason = "a person's draft, in no row" if pull.draft else "in no row"
        return WalkStatus(Walk.WAITING, reason, own)

    statuses: dict[int, WalkStatus] = {}
    items: dict[int, Item] = {}
    for n in sorted(kinds):
        item = base(n)
        items[n] = item
        seen = trace.get(n)
        found = None
        if seen is not None and seen.walk is Walk.HELD:
            found = held_status(seen.held, waiting(n, item).own, listed.questions, repo)
        elif seen is not None:
            found = met_status(n, seen, handing, order, repo, retry, idle_days)
        elif n in observed:
            found = WalkStatus(Walk.OBSERVE, "land is observe", Holder.MAINTAINER)
        elif unreached is not None and (why := unreached(item)) is not None:  # S-149-10: a tick's
            found = WalkStatus(None, why, waiting(n, item).own)
        statuses[n] = found if found is not None else waiting(n, item)
    holds = local_holds(
        repo, [(n, i.state or "", i.note or "", i.facts.title) for n, i in items.items() if i.kind is Kind.ISSUE]
    )
    # S-149-5, S-149-6: chain, run once, places every reading; a waiter's bucket is the
    # holder its record reads, its placed one (chain reads no reading's blocks)
    placed = chain([reading_of(n, items[n], statuses[n], reads) for n in items], repo)
    buckets = {n: p.holder.value for n, p in placed.items()}
    result = []
    places: dict[int, tuple[int, int, int] | None] = {}
    for n, item in items.items():
        blocks = waiters(ItemRef(repo, n), holds, buckets.get)
        result.append(reading_of(n, replace(item, blocks=blocks), statuses[n], reads))
        at = order.index(n) if n in order else len(order) + n
        places[n] = None if item.tier is None else (item.tier, walk_rows.get(item.row or "", len(rows)), at)
    return Listed(repo, reads.checkout, tuple(result), places, placed, next_of(result, placed, handing))


def reading_of(n: int, item: Item, state: WalkStatus, reads: ListingReads) -> Reading:
    """S-141-1, S-149-1: the listing's reading of one open item: its facts filled with its own
    holder and reason, its walk status, and a pull request's verdict or the run's error"""
    filled = replace(item, holder=state.own, why=state.reason, clears=state.reason)
    verdict = None
    error = None
    if item.kind is Kind.PULL:
        read = reads.verdicts.read.get(n)
        verdict = None if read is None else read.record()
        error = None if read is not None else reads.verdicts.error or "pr_gate.py printed no verdict for it"
    return Reading(
        filled, state.own, state.walk, state.reason, iso(state.until), state.session, state.clause, verdict, error
    )
