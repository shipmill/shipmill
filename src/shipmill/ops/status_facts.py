"""#3843: the facts `shipmill status` shows by default, put together from what this host already keeps, with
nothing read here: the last full live read, over it what the gate's walk, sweep and triage read since, and
over both the item cache's list of the open items. Each part says when it was read, so the picture can name
its age, and the picture's own rules (the verdict, its reasons, the lines) run over the result unchanged.

A part newer than the full read replaces that read's rows of the states it covers and no other. With nothing
newer, the rows are the full read's, in its order. What only a full read finds (the goals' report, the
stalled chains, environments, milestones and the like) stays as that read left it.
"""

import dataclasses
import datetime as dt
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from shipmill.domain.gate.gate_records import ago
from shipmill.domain.gate.kept_report import Kept, KeptWalk, Open, Pull, Readings
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_issues import SPEC_UNSPLIT, issue_rows
from shipmill.domain.gate.watch_landing import Placed, pull_rows, shared_rows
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
from shipmill.domain.gate.watch_tiers import SWEPT, TIERS, hold_fix
from shipmill.domain.items import label as label_names
from shipmill.domain.items.agent_as_person import Flagged
from shipmill.domain.items.item import MergeState, PullFacts
from shipmill.domain.items.label_registry import READY, UPGRADE
from shipmill.domain.items.listing import Listed
from shipmill.domain.items.triage_shown import TriageRow

UNTRUSTED = "UNTRUSTED"
HOLD = "HOLD"
PLANS = "PLANS"
PLAN_OPEN = "PLAN_OPEN"
# rows whose subject is the one open item they are about, `#N`: gone once it is closed
OF_AN_ITEM = frozenset({"INCIDENT_OPEN", "UPGRADE_PENDING", HOLD})
# read again for each run on this host, by the gate check, so a kept one is never shown
ASKED_TIERS = frozenset({3, 4})  # the walk's tiers that read NEEDS_DECISION
OF_THIS_HOST = frozenset({"LOOP", "GATE_SESSIONS_DEAD"})
# triage's states of recently closed issues, which no list of the open ones holds
CLOSED_STATES = frozenset({"SUSPECT_CLOSE", "VERIFY_CLOSED", "DECLINE_RECHECK"})
FULL_READ = "goals, plans, stalled chains and the rest"


@dataclass(frozen=True, slots=True)
class Part:
    """One part of the facts, and when it was read; at None: no record of it on this host"""

    name: str
    at: dt.datetime | None

    def text(self, now: dt.datetime) -> str:
        return f"{self.name} {'never read here' if self.at is None else f'{ago(now - self.at)} ago'}"

    def record(self) -> dict[str, object]:
        return {"part": self.name, "at": None if self.at is None else self.at.isoformat()}


@dataclass(frozen=True, slots=True)
class Shown:
    """The facts put together, each part with its age, and the open items no kept read has placed yet"""

    rows: tuple[WatchRow, ...]
    issues: tuple[TriageRow, ...]
    pulls: tuple[Pull, ...]
    people: Flagged | None
    parts: tuple[Part, ...]
    unplaced: tuple[int, ...] = ()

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
            found.append(f"opened since and not placed yet: {' '.join(f'#{n}' for n in self.unplaced)}")
        return f"{'; '.join(found)}; read now: {command} status --fresh"


def newer[Found: (KeptWalk, Swept, Readings, Open)](part: Found | None, than: dt.datetime | None) -> Found | None:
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
    kept = left(row.named)
    if kept == row.named:
        return [row]
    if not kept:
        return []
    if row.state == NEEDS_DECISION:
        return shared_rows(repo, (), kept, ())
    if row.state in (UNTRUSTED, PRS_OPEN, PLAN_OPEN):
        heads = tuple((n, sha) for n, sha in row.heads if n in open_)
        return [dataclasses.replace(row, detail=" ".join(f"#{n}" for n in kept), named=kept, heads=heads)]
    return [dataclasses.replace(row, named=kept)]


def still_open(rows: Sequence[WatchRow], read: dt.datetime, now_open: Open | None, repo: str) -> list[WatchRow]:
    """rows, read at read, less what a newer list of the open items no longer holds"""
    listed = newer(now_open, read)
    if listed is None:
        return list(rows)
    return [kept for row in rows for kept in pruned(row, listed.listing.items, repo)]


def pull_of(item: Listed, known: PullFacts | None, before: Pull | None) -> Pull:
    """A listed pull request with what the item cache, else the last full read, knows of its merge state"""
    draft, merge, base = False, MergeState.UNKNOWN, ""
    if known is not None:
        draft, merge, base = known.draft, known.merge, known.base
    elif before is not None:
        draft, merge, base = before.draft, before.merge, before.base
    maintainer = label_names.HUMAN in item.labels or f"{label_names.ROLE}maintainer" in item.labels
    asked = label_names.NEEDS_DECISION in item.labels
    return Pull(item.number, draft, merge, base, READY in item.labels, maintainer, asked, item.branch, item.fork)


def hold_rows(listed: Open, before: Sequence[WatchRow], repo: str) -> list[WatchRow]:
    """The open shipmill-hold issues: a hold the last full read saw as it gave it, a newer one by its title"""
    kept = {row.subject: row for row in before if row.state == HOLD}
    return [
        kept.get(f"#{n}") or made(HOLD, f"#{n}", listed.listing.items[n].title, hold_fix(n, repo))
        for n in sorted(listed.labelled(label_names.HOLD) - listed.requests, reverse=True)
    ]


def walked_over(rows: Sequence[WatchRow], walk: KeptWalk, found: Sequence[WatchRow]) -> list[WatchRow]:
    """rows with the walk's tiers in the place of their states, its rows found. ISSUES is triage's reading's
    to give, NEEDS_DECISION is shared with it, and what the sweep reads is the sweep's"""
    states = {state for tier in walk.tiers for state in TIERS.get(tier, ())} - {ISSUES, NEEDS_DECISION, *SWEPT}
    merged = list(rows)
    for state in sorted(states):
        merged = put(merged, {state}, [row for row in found if row.state == state])
    return merged


def swept_over(rows: Sequence[WatchRow], swept: Sequence[WatchRow]) -> list[WatchRow]:
    """rows with the sweep's in the place of the states it reads. PLANS stays the full read's when it has
    one, whose goal triggers no sweep reads (D-165), and so does a report-only FEEDBACK_DUE"""
    merged = list(rows)
    for state in SWEPT:
        before = [row for row in rows if row.state == state]
        if (state == PLANS and before) or (state == FEEDBACK_DUE and any(row.report_only for row in before)):
            continue
        merged = put(merged, {state}, [row for row in swept if row.state == state])
    return merged


def placed_issues(
    repo: str, rows: Sequence[WatchRow], issues: Sequence[TriageRow], owned: frozenset[int]
) -> tuple[list[WatchRow], list[int]]:
    """rows with the issues' own in the place of theirs, as the watch places triage's rows (`issue_rows`),
    and the issues that wait on a decision. The specs nobody split are no issue's, and stay"""
    untrusted = frozenset(named(rows, UNTRUSTED))
    found = issue_rows(repo, issues, True, Upgrades([], [], owned), untrusted, triage_directions(issues))
    unsplit = [row for row in rows if row.state == ISSUES and row.detail.startswith(f"{SPEC_UNSPLIT} ")]
    held = [row for row in found.rows if row.state == HELD_ISSUES]
    acted = [row for row in found.rows if row.state == ISSUES]
    return put(put(rows, {ISSUES}, [*acted, *unsplit]), {HELD_ISSUES}, held), found.waiting


def together(repo: str, kept: Kept) -> Shown:
    """The facts of repo from what this host keeps. Refused without a read that placed the issues
    (`Kept.answers`), as there is nothing to answer from"""
    if not kept.answers:
        raise ValueError(f"{repo}: this host keeps no read of the issues to answer from")
    report = kept.report
    full = None if report is None else report.at
    walk, swept = newer(kept.walk, full), newer(kept.swept, full)
    readings, listed = newer(kept.readings, full), newer(kept.open, full)
    base = () if report is None else report.rows
    rows = [row for row in base if row.state not in OF_THIS_HOST]
    if full is not None:
        rows = still_open(rows, full, listed, repo)
    walked = [] if walk is None else still_open(walk.rows, walk.at, listed, repo)
    if walk is not None:
        rows = walked_over(rows, walk, walked)
    if swept is not None:
        rows = swept_over(rows, still_open(swept.rows, swept.at, listed, repo))
    if listed is not None:
        rows = put(rows, {HOLD}, hold_rows(listed, rows, repo))

    before = () if report is None else report.issues
    issues, issues_at = before, full
    if readings is not None:  # with no full read, always so (`Kept.answers`)
        issues = (*readings.issues, *(i for i in before if i.closed or i.state in CLOSED_STATES))
        issues_at = readings.at
    seen = {i.number for i in issues}
    current = newer(listed, issues_at)
    if current is not None:
        open_now = current.listing.items
        issues = tuple(i for i in issues if i.closed or i.state in CLOSED_STATES or i.number in open_now)
    pulls = () if report is None else report.pulls
    tiers = frozenset() if walk is None else frozenset(walk.tiers)
    if readings is not None or issues != before or tiers & ASKED_TIERS:
        owned = frozenset() if listed is None else listed.labelled(UPGRADE)
        placed, waiting = placed_issues(repo, rows, issues, owned)
        if readings is not None or issues != before:
            rows = placed
        # a pull request's question, or an upgrade issue's, which triage's readings don't place
        elsewhere = {i.number for i in issues} - owned
        asked = [n for n in named(walked, NEEDS_DECISION) if n not in elsewhere]
        if 4 not in tiers:  # tier 4 reads both; tier 3 the pull requests' alone
            requests = {p.number for p in pulls} if 3 in tiers else frozenset()
            asked += [n for n in named(rows, NEEDS_DECISION) if n not in elsewhere and n not in requests]
        rows = put(rows, {NEEDS_DECISION}, shared_rows(repo, (), [*waiting, *asked], ()))

    unplaced: tuple[int, ...] = ()
    if listed is not None:
        known = {p.number: p for p in pulls}
        numbers = sorted(listed.requests, reverse=True)
        pulls = tuple(pull_of(listed.listing.items[n], listed.pulls.get(n), known.get(n)) for n in numbers)
        if current is not None:
            unplaced = tuple(sorted(n for n in listed.listing.items if n not in seen and n not in listed.requests))
    parts = [
        *([Part("open items", listed.at)] if listed is not None else []),
        *([Part("issues", readings.at)] if readings is not None else []),
        *([Part(f"the gate's walk (tiers {' '.join(map(str, walk.tiers))})", walk.at)] if walk is not None else []),
        *([Part("its sweep", swept.at)] if swept is not None else []),
        Part(FULL_READ, full),
    ]
    people = None if report is None else report.people
    return Shown(tuple(rows), tuple(issues), pulls, people, tuple(parts), unplaced)
