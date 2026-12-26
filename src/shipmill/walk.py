"""The listing of `gate --dry-run --walk` (spec 141) and a tick's items (spec 149), read from what the gate's
walk (`reconcile.walk`) met. Spec 173's slice 15 moves them
"""

import datetime as dt
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from shipmill import item_rules, model, triage_states
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.item_identity import (
    subjects,
    whole_number,
)
from shipmill.domain.gate.start import (
    Held,
)
from shipmill.domain.gate.triage_line import waits_on as issue_waits_on
from shipmill.domain.gate.walk_order import (
    LANDING,
    LISTED_TIERS,
    PLAN_TIER,
    tier_of,
)
from shipmill.domain.gate.walk_records import Questions, Snapshot, counted
from shipmill.domain.gate.walked import Met, Walked
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.grammar import WAITED_REPO
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.label import ROLE as ROLE_PREFIX
from shipmill.model import ItemRef
from shipmill.state import triage
from shipmill.store.gate_records import ITEMS, NEXT
from shipmill.store.gate_snapshot import role_values

# -- the listing (spec 141) -------------------------------------------------------------------

LISTING_SCHEMA = 2  # S-141-1: `gate --dry-run --walk --json`'s listing keys, raised from queue's 1
LISTING_ROOM = 1_000_000  # S-141-3: a listing's walk holds every untaken item, so it reads every tier to its end
VIEWS = ("holder", "tier")  # S-141-6: the text's views, the first the default
ROW_PART = re.compile(r"#(\d+)(?: \(([^)]*)\))?")  # a report row's `#N` or `#N (...)` part
REF_IN = re.compile(rf"({WAITED_REPO})#[1-9]\d*")  # an owner/name#N a WAITS_ON part names
NUMBERED = re.compile(r"#(\d+)")
REPORT_ROWS = frozenset(
    {"NEEDS_DECISION", "UNTRUSTED", "AGENT_DRAFT_HELD", "VETOED", model.PLAN_ROW}
)  # S-149-8: a plan
ROLE_MAINTAINER = f"{ROLE_PREFIX}maintainer"  # D-153's label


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
    """S-141-5: the listing's one pr_gate.py run: each pull request's verdict it printed, and the
    first line of what it said when it exited 2 or left a pull request out"""

    read: Mapping[int, GateVerdict]
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ListingReads:
    """S-141-1: what a listing reads beside its walks, each a read the tick already made: the
    checkout it ran in, tier 6's triage_state.py reading of every open issue (snapshot.json's,
    by number) and the flags it was read with, each open pull request's not-closed dependency
    targets, and the pr_gate.py run"""

    checkout: str
    triage: Mapping[int, Mapping[str, Any]]
    flags: tuple[str, ...]
    pull_waits: Mapping[int, tuple[model.ItemRef, ...]]
    verdicts: Verdicts


def row_names(row: Finding) -> dict[int, tuple[str, str]]:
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
    if (own := NUMBERED.fullmatch(row.subject)) is not None:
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
class Status:
    """One item's walk status before its record: S-141-1's walk, reason, until, session, own
    holder, and a held one's clause; S-149-10: walk None for an item a tick didn't walk, its
    reason saying why"""

    walk: model.Walk | None
    reason: str
    own: model.Holder
    until: dt.datetime | None = None
    session: str | None = None
    clause: model.ClauseHold | None = None


def met_status(
    n: int, seen: Met, handing: Sequence[int], order: Sequence[int], repo: str, retry: dt.timedelta, idle_days: int
) -> Status | None:
    """S-141-2: the status of a subject a tier's row named, as the walk met it; None for a held
    one, whose holder the listing reads from the item"""
    hand = seen.hand
    if seen.walk is model.Walk.HAND:
        if n in handing:
            return Status(model.Walk.HAND, f"would hand: tier {seen.tier} {seen.row.kind}", model.Holder.AGENT)
        at = order.index(n)
        before = next((m for m in reversed(order[:at])), None)
        reason = "due" if before is None else f"due: after #{before}"
        return Status(model.Walk.DUE, reason, model.Holder.AGENT)
    if seen.walk is model.Walk.CLAIMED and seen.claim is not None:
        until = seen.claim.until.value
        reason = f"claimed by {seen.claim.holder} until {utc(until)} UTC"
        return Status(model.Walk.CLAIMED, reason, model.Holder.AGENT, until)
    if hand is None:
        return None
    given = f"handed to session {hand.session} at {utc(hand.at)} UTC"
    if seen.walk is model.Walk.RUNNING:
        return Status(
            model.Walk.RUNNING, f"running in session {hand.session}", model.Holder.AGENT, session=hand.session
        )
    if seen.walk is model.Walk.HANDED:
        retried = hand.retried(retry)
        ended = "" if hand.ended is None else f", ended {hand.ended.value}"
        reason = f"{given}{ended}; handed again after {utc(retried)} UTC, or when it changes"
        return Status(model.Walk.HANDED, reason, model.Holder.AGENT, retried, hand.session)
    if seen.walk is model.Walk.BACKOFF:
        retried = hand.retried(retry)
        end = "" if hand.ended is None else hand.ended.value
        reason = f"{given}, ended {end}; retried after {utc(retried)} UTC"
        return Status(model.Walk.BACKOFF, reason, model.Holder.ATTENTION, retried, hand.session)
    if seen.walk is model.Walk.IDLE:
        since = f"idle since {utc(hand.at)} UTC"
        if hand.waits is not None:
            other = hand.waits.repo.casefold() != repo.casefold()
            own = model.Holder.ELSEWHERE if other else model.Holder.NOBODY
            return Status(model.Walk.IDLE, f"{since}: waits on {hand.waits}", own, session=hand.session)
        due = None if idle_days == 0 or hand.wake else hand.at + dt.timedelta(days=idle_days)
        reason = f"{since}: handed again once it changes"
        return Status(model.Walk.IDLE, reason, model.Holder.NOBODY, due, hand.session)
    return None


def clause_of(held: Held, repo: str) -> model.ClauseHold:
    """S-149-1: a held reading's clause, with the open item of this repo its holder comes through
    when spec 130 names one: a clause whose holder is nobody by itself is held through its item, and
    one with a holder of its own (a stack's maintainer, another repo's elsewhere) through none"""
    if str(held.clause) in model.DIRECT_CLAUSES:
        return model.ClauseHold(held.clause)
    on = held.on
    if held.holder is model.Holder.NOBODY and on is not None and on.repo.casefold() == repo.casefold():
        return model.ClauseHold(held.clause, on.number)
    return model.ClauseHold(held.clause)


def held_status(held: tuple[Held, ...], waiting: model.Holder, questions: Questions | None, repo: str) -> Status:
    """S-141-2, S-149-1: a held candidate: its first clause, its reason (a questions limit as spec
    141 words it), and its own holder: a direct clause's, or the item's waiting one"""
    first = held[0]
    clause = clause_of(first, repo)
    if first.clause is Clause.QUESTIONS and questions is not None:
        reason = f"questions limit: {len(questions.waiting)} wait on you"
    else:
        reason = f"{first.clause}: {first.reason}"
    if str(first.clause) in model.DIRECT_CLAUSES:
        own = first.holder
    elif clause.on is None and first.holder is model.Holder.ELSEWHERE:
        own = model.Holder.ELSEWHERE
    else:
        own = waiting
    return Status(model.Walk.HELD, reason, own, clause=clause)


@dataclass(frozen=True, slots=True)
class Listed:
    """S-141-1: the listing: the repo, the checkout it ran in, one reading per open item ascending
    by number, each reading's tier-and-row place in the walk's order (None for an item no tier's
    row names), and the open issue and pull request counts; S-149-5, S-149-6: each reading placed
    through its chain by model.chain, run once over the readings; S-149-9: what the walk takes and
    what an answer frees, by model.next_of"""

    repo: str
    checkout: str
    readings: tuple[model.Reading, ...]
    places: Mapping[int, tuple[int, int, int] | None]
    placed: Mapping[int, model.Placement]
    next: model.Next

    @property
    def issues(self) -> int:
        return sum(1 for r in self.readings if r.item.kind is model.Kind.ISSUE)

    @property
    def pulls(self) -> int:
        return sum(1 for r in self.readings if r.item.kind is model.Kind.PULL)

    def split(self) -> dict[str, dict[str, list[int]]]:
        """S-094-1's seven holders, each item on its record's holder, placed through its chain
        (spec 149, section 4)"""
        found: dict[str, dict[str, list[int]]] = {h.value: {"issues": [], "pulls": []} for h in model.Holder}
        for r in self.readings:
            holder = self.placed[r.number].holder
            found[holder.value]["issues" if r.item.kind is model.Kind.ISSUE else "pulls"].append(r.number)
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

    def lines(self, view: str) -> list[str]:
        """S-141-6: the repo, its totals, and its open items, then the records by holder or by
        the walk's tier and row; S-149-9: what the walk takes and what an answer frees first,
        right after the decision's line; S-149-11: the holder view groups each record under its
        placed holder, and a line whose holder came through the chain ends ` via #<root>`"""
        if view not in VIEWS:
            raise ValueError(f"a listing's view is one of {', '.join(VIEWS)}, got {view!r}")
        found = [
            *self.next.lines(),
            f"{self.repo}: {counted(self.issues, 'open issue', 'open issues')},"
            f" {counted(self.pulls, 'pull request', 'pull requests')}",
            f"  open items: {len(self.readings)}",
        ]
        behind = {r.number: waiting_behind(r, self.repo) for r in self.readings}

        def shown(r: model.Reading) -> list[str]:
            return reading_lines(r, behind[r.number], self.placed[r.number])

        if view == "holder":
            for holder in model.PRECEDENCE:
                label = dict(model.LINES)[holder]
                held = [r for r in self.readings if self.placed[r.number].holder is holder]
                if not held:
                    found.append(f"  {label}: none")
                    continue
                found.append(f"  {label}")
                lead = sorted((r for r in held if behind[r.number]), key=lambda r: (-len(behind[r.number]), r.number))
                for r in [*lead, *(r for r in held if not behind[r.number])]:
                    found += shown(r)
            return found
        placed = sorted((r for r in self.readings if self.places[r.number] is not None), key=self.place)
        heading = None
        for r in placed:
            item = r.item
            if (item.tier, item.row) != heading:
                heading = (item.tier, item.row)
                found.append(f"  tier {item.tier} {item.row}")
            found += shown(r)
        rest = [r for r in self.readings if self.places[r.number] is None]
        if rest:
            found.append("  no tier")
            for r in rest:
                found += shown(r)
        return found

    def place(self, reading: model.Reading) -> tuple[int, int, int]:
        found = self.places[reading.number]
        if found is None:
            raise ValueError(f"#{reading.number} has no place in the walk's order")
        return found


def waiting_behind(reading: model.Reading, repo: str) -> tuple[str, ...]:
    """S-094-7: the issues that wait on an item, its blocks, this repo's as #N first"""
    refs = sorted((w.ref for w in reading.item.blocks), key=lambda r: (r.repo.casefold() != repo.casefold(), r.key))
    return tuple(r.shown(repo) for r in refs)


def reading_lines(reading: model.Reading, behind: Sequence[str], placement: model.Placement) -> list[str]:
    """S-141-6: `#N <kind> <walk>: <reason>` with S-094-7's waiters, ending ` via #<root>` when its
    holder came through its chain (S-149-11), and under a pull request whose verdict was read its
    merge gate line and the verdict's lines beneath"""
    waiting = f" [{len(behind)} wait{'s' if len(behind) == 1 else ''} behind it: {', '.join(behind)}]" if behind else ""
    walked = "" if reading.walk is None else f" {reading.walk.value}"
    via = f" via #{placement.root}" if placement.chain else ""
    found = [f"    #{reading.number} {reading.item.kind.value}{walked}: {reading.reason}{waiting}{via}"]
    verdict = reading.verdict
    if verdict is not None:
        head = verdict.get("head")
        sha = head[:7] if isinstance(head, str) else "an unnamed head"
        found.append(f"      merge gate: {verdict['verdict']} at {sha}")
        lines = verdict.get("lines")
        found += [f"        {line.strip()}" for line in (lines if isinstance(lines, list) else [])[1:]]
    return found


def reading_record(reading: model.Reading, placement: model.Placement) -> dict[str, object]:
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
        "note": item.note if item.kind is model.Kind.ISSUE else None,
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


# S-149-10: the keys only the listing's record has: a tick runs no pr_gate.py for them
LISTING_ONLY = ("verdict", "verdict_error")


def tick_record_of(reading: model.Reading, placement: model.Placement, read_at: str | None) -> dict[str, object]:
    """S-149-10: one open item's record in a tick's `items`: the listing's record less the keys only
    the listing has, with when the readings it was built from were read"""
    found = reading_record(reading, placement)
    for key in LISTING_ONLY:
        del found[key]
    return found | {"read_at": read_at}


@dataclass(frozen=True, slots=True)
class RowsRead:
    """The walk's rows as item_status's row readers read them (S-141-1: accept, answer_by)"""

    rows: Sequence[Finding]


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
    unreached: Callable[[model.Item], str | None] | None = None,
) -> Listed:
    """S-141-1 to S-141-5: one reading per open issue (tier 6's triage_state.py readings) and
    open pull request (the change check's), ascending: the status the listing's walk gave it as
    it met it (trace; the items the tick's own walk, decided, hands read hand, the rest it would
    hand due), observe for a land row under land observe, else waiting with the holder of
    model.WAITING; each pull request with pr_gate.py's verdict, or the run's error. Its facts that
    decide no holder come from the rows and readings the walks read, with no read of their own.
    S-149-8: a goal plan the walk's tier 7 read names on its PLAN_OPEN row is a reading too, an
    issue on that row. S-149-10: unreached, a tick's, gives an item its walk didn't meet the reason
    it didn't reach it, which reads walk None"""
    from shipmill import item_status, status  # they import modules that import this one
    from shipmill.item_links import local_holds, waiters

    script = triage
    values = role_values(list(reads.flags))
    roles = script.parse_roles(values) if values else None
    mine = set() if roles is None else {name.casefold() for name in (*roles["maintainer"][0], *roles["maintainer"][1])}
    readings = {int(n): dict(r) for n, r in reads.triage.items()}
    issues = {i.number: i for i in status.parse_issues("\n".join(json.dumps(r) for r in readings.values()))}
    held_by = {n: model.Holder(script.held_by(r, roles)) for n, r in readings.items()}
    known = changes.known.get("prs", [])
    prs = {int(p["number"]): p for p in (known if isinstance(known, list) else []) if isinstance(p, dict)}
    handing = handed_subjects(decided)
    order = handed_subjects(listed)
    rows = listed.rows
    named: dict[int, tuple[Finding, str, str]] = {}  # the first row naming each item, its row name and part
    for row in rows:
        for n, (name, part) in row_names(row).items():
            named.setdefault(n, (row, name, part))
    plans = {n for row in rows if row.state == model.PLAN_ROW for n in row_names(row)}  # S-149-8
    kinds = {n: model.Kind.ISSUE for n in (*issues, *plans)} | {n: model.Kind.PULL for n in changes.pulls}
    observed = {} if lands else {n: r for r in rows if r.state in LANDING for n in row_names(r)}
    walk_rows = {r.kind: at for at, r in reversed(list(enumerate(rows)))}  # each row name's first place
    answer_dates = item_status.answer_dates(RowsRead(rows))

    def pull_row(n: int) -> model.PullRow:
        found = named.get(n)
        name = None if found is None or found[1] not in model.WAITING else found[1]
        node = prs.get(n, {})
        labels = {str(label.get("name")) for label in node.get("labels", []) if isinstance(label, dict)}
        assigned = {str(a.get("login")).casefold() for a in node.get("assignees", []) if isinstance(a, dict)}
        refs = [] if found is None else REF_IN.findall(found[2])
        return model.PullRow(
            name,
            draft=node.get("isDraft") is True and name is None,
            maintainers=ROLE_MAINTAINER in labels and bool(assigned & mine),
            elsewhere=any(r.casefold() != repo.casefold() for r in refs),
        )

    def base(n: int) -> model.Item:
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
            row_name = model.PLAN_ROW
        waits = issue_waits_on(repo, issue) if issue is not None else reads.pull_waits.get(n, ())
        since = reading.get("updated") if kind is model.Kind.ISSUE else None if pull is None else iso(pull.updated)
        facts = model.ItemFacts(
            model.ItemRef(repo, n),
            kind,
            title=None if issue is None else issue.title,
            updated_at=since if isinstance(since, str) else None,
            waits_on=tuple(dict.fromkeys(waits)),
            parent=None if issue is None else issue.parent,
        )
        return model.Item(
            facts,
            model.Holder.NOBODY,
            None,
            None if issue is None else item_status.accepts(RowsRead(rows), issue),
            "",
            "",
            None,
            (),
            answer_by=answer_dates.get(n) if kind is model.Kind.ISSUE else None,
            state=None if issue is None else issue.state,
            note=None if issue is None else issue.note,
            row=row_name,
            tier=tier,
        )

    def waiting(n: int, item: model.Item) -> Status:
        if item.kind is model.Kind.ISSUE:
            own = model.waiting_holder(item, held_by=held_by.get(n))
            if item.row == model.PLAN_ROW:  # S-149-8: a goal plan waits on the maintainer's accept
                return Status(model.Walk.WAITING, f"{model.PLAN_ROW}: {model.plan_waits(item.answer_by)}", own)
            note = f": {item.note}" if item.note else ""
            return Status(model.Walk.WAITING, f"{item.state}{note}", own)
        pull = pull_row(n)
        own = model.waiting_holder(item, pull=pull)
        found = named.get(n)
        if found is not None:
            reason = f"{found[1]}: {found[2]}"
        else:
            reason = "a person's draft, in no row" if pull.draft else "in no row"
        return Status(model.Walk.WAITING, reason, own)

    statuses: dict[int, Status] = {}
    items: dict[int, model.Item] = {}
    for n in sorted(kinds):
        item = base(n)
        items[n] = item
        seen = trace.get(n)
        found = None
        if seen is not None and seen.walk is model.Walk.HELD:
            found = held_status(seen.held, waiting(n, item).own, listed.questions, repo)
        elif seen is not None:
            found = met_status(n, seen, handing, order, repo, retry, idle_days)
        elif n in observed:
            found = Status(model.Walk.OBSERVE, "land is observe", model.Holder.MAINTAINER)
        elif unreached is not None and (why := unreached(item)) is not None:  # S-149-10: a tick's
            found = Status(None, why, waiting(n, item).own)
        statuses[n] = found if found is not None else waiting(n, item)
    holds = local_holds(
        repo, [(n, i.state or "", i.note or "", i.facts.title) for n, i in items.items() if i.kind is model.Kind.ISSUE]
    )
    # S-149-5, S-149-6: model.chain, run once, places every reading; a waiter's bucket is the
    # holder its record reads, its placed one (chain reads no reading's blocks)
    placed = model.chain([reading_of(n, items[n], statuses[n], reads) for n in items], repo)
    buckets = {n: p.holder.value for n, p in placed.items()}
    result = []
    places: dict[int, tuple[int, int, int] | None] = {}
    for n, item in items.items():
        blocks = waiters(model.ItemRef(repo, n), holds, buckets.get)
        result.append(reading_of(n, replace(item, blocks=blocks), statuses[n], reads))
        at = order.index(n) if n in order else len(order) + n
        places[n] = None if item.tier is None else (item.tier, walk_rows.get(item.row or "", len(rows)), at)
    return Listed(repo, reads.checkout, tuple(result), places, placed, model.next_of(result, placed, handing))


def reading_of(n: int, item: model.Item, state: Status, reads: ListingReads) -> model.Reading:
    """S-141-1, S-149-1: the listing's reading of one open item: its facts filled with its own
    holder and reason, its walk status, and a pull request's verdict or the run's error"""
    filled = replace(item, holder=state.own, why=state.reason, clears=state.reason)
    verdict = None
    error = None
    if item.kind is model.Kind.PULL:
        read = reads.verdicts.read.get(n)
        verdict = None if read is None else read.record()
        error = None if read is not None else reads.verdicts.error or "pr_gate.py printed no verdict for it"
    return model.Reading(
        filled, state.own, state.walk, state.reason, iso(state.until), state.session, state.clause, verdict, error
    )


# -- a tick's items (spec 149, section 4) ------------------------------------------------------

NO_WALK = "no walk this tick"  # S-149-10: the reason of every record of a tick that didn't walk
PULL_TIER = 3  # S-149-10: the first tier whose read names an open pull request (PRS_OPEN)


@dataclass(frozen=True, slots=True)
class TickItems:
    """S-149-10: a tick's records of the open items, built from its own reads: each reading, its
    placing by model.chain over that set, when the readings it was built from were read, and, for
    a walking tick, what the walk takes and an answer frees (S-149-9)"""

    readings: tuple[model.Reading, ...]
    placed: Mapping[int, model.Placement]
    read_at: Mapping[int, str | None]
    next: model.Next | None

    def record(self) -> dict[str, object]:
        """tick.json's `items`, ascending by number, and a walking tick's `next`"""
        found: dict[str, object] = {
            ITEMS: [tick_record_of(r, self.placed[r.number], self.read_at[r.number]) for r in self.readings]
        }
        if self.next is not None:
            found[NEXT] = self.next.record()
        return found


def natural_tier(item: model.Item) -> int | None:
    """S-149-10: the tier whose read would name an item the walk didn't meet: an issue's state's
    tier (None for a state no tier hands), a pull request's PRS_OPEN tier"""
    if item.kind is model.Kind.PULL:
        return PULL_TIER
    state = triage_states.states().get(item.state or "")
    return None if state is None else state.tier


def unreached_by(found: Walked) -> Callable[[model.Item], str | None]:
    """S-149-10: why a walking tick didn't reach an item its walk didn't meet: `not reached: the
    tick handed #N` behind the item it handed (D-58), for an agent's row it stopped before or a
    tier after the one it stopped in; `tier <n> skipped by the list read` for a tier the list
    read showed nothing due in (D-154). None for an item the tick's rows name otherwise, or whose
    state no tier hands: it reads waiting, as the listing reads it"""
    handed = handed_subjects(found)
    # stopped before its last tier: a walk that read every tier and held fewer picks than its room
    # (max_sessions above 1) reached every item; it stopped in the last tier it read
    stopped = found.item is not None and PLAN_TIER not in found.tiers
    last = found.tiers[-1] if found.tiers else None
    shown = f"#{handed[0]}" if handed else "" if found.item is None else found.item.kind
    passed = f"not reached: the tick handed {shown}"
    agents = {n for row in found.rows if row.agent for n in row_names(row)}
    named = {n for row in found.rows for n in row_names(row)}

    def why(item: model.Item) -> str | None:
        if stopped and item.number in agents:
            return passed
        if item.number in named:
            return None
        tier = natural_tier(item)
        if tier is None:
            return None
        if stopped and last is not None and tier > last:  # the tier it stopped in was read whole
            return passed
        if tier not in found.tiers and tier in LISTED_TIERS:
            return f"tier {tier} skipped by the list read"
        return None

    return why


def tick_items(
    repo: str,
    found: Walked,
    trace: Mapping[int, Met],
    changes: Changes,
    snapshot: Snapshot | None,
    pull_waits: Mapping[int, tuple[ItemRef, ...]],
    lands: bool,
    retry: dt.timedelta,
    idle_days: int,
    now: dt.datetime,
) -> TickItems:
    """S-149-10: a walking tick's items: the listing's readings built from the tick's own walk and
    reads alone (the open issues of snapshot.json, the open pull requests of its list read, and
    the plans of its tier 7 read when it reached tier 7), chained with model.chain over that set,
    each item it didn't reach read walk None with why; no pr_gate.py run and no read of its own.
    read_at is the tick's time for a pull request, the sweep's that printed a plan's rows, and
    snapshot.json's read time for an issue"""
    triage = {} if snapshot is None else snapshot.triage
    flags = () if snapshot is None else snapshot.flags
    reads = ListingReads("", triage, flags, pull_waits, Verdicts({}))
    walked = listing(repo, found, found, trace, changes, reads, lands, retry, idle_days, unreached_by(found))
    at, swept_at = iso(now), iso(found.swept.at)
    issue_at = None if snapshot is None else snapshot.at
    read_at = {
        r.number: at if r.item.kind is model.Kind.PULL else swept_at if r.item.row == model.PLAN_ROW else issue_at
        for r in walked.readings
    }
    readings = tuple(replace(r, verdict=None, verdict_error=None) for r in walked.readings)
    return TickItems(readings, walked.placed, read_at, walked.next)


def still_items(repo: str, snapshot: Snapshot | None) -> TickItems | None:
    """S-149-10: the items of a tick that didn't walk: the issues of snapshot.json alone, each walk
    None and reason `no walk this tick`, own its state's held_by, chained with model.chain over
    that set; None when snapshot.json keeps no readings"""
    from shipmill import status  # it imports modules that import this one

    if snapshot is None:
        return None
    values = role_values(list(snapshot.flags))
    roles = triage.parse_roles(values) if values else None
    issues = status.parse_issues("\n".join(json.dumps(dict(r)) for r in snapshot.triage.values()))
    readings = []
    for issue in sorted(issues, key=lambda i: i.number):
        held = model.Holder(item_rules.held_by(dict(snapshot.triage[issue.number]), roles))
        updated = snapshot.triage[issue.number].get("updated")
        facts = model.ItemFacts(
            model.ItemRef(repo, issue.number),
            model.Kind.ISSUE,
            title=issue.title,
            updated_at=updated if isinstance(updated, str) else None,
            waits_on=issue_waits_on(repo, issue),
            parent=issue.parent,
        )
        item = model.Item(facts, held, None, None, NO_WALK, NO_WALK, None, (), state=issue.state, note=issue.note)
        readings.append(model.Reading(item, model.waiting_holder(item, held_by=held), None, NO_WALK))
    placed = model.chain(readings, repo)
    return TickItems(tuple(readings), placed, {r.number: snapshot.at for r in readings}, None)
