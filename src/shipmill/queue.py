"""Spec 094: who holds each open issue and pull request of a gated repo, why, and what clears
it. `shipmill queue` builds one record per open item from one read of the repo's facts, by the
code `status --item` explains one item with (spec 088), places each on a holder (finer than spec
091's four lines), and with --fleet does so for every gate job on this host, one repo at a time.
It only reads."""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from shipmill import item_status
from shipmill.item_links import Holds, local_holds, merged, waiters
from shipmill.item_status import (
    CHILDREN,
    HELD_ON,
    WAIT,
    PullDetail,
    Ref,
    bucket,
    explain,
    held_condition,
    start_facts,
    start_read,
)
from shipmill.land_window import LandWindow
from shipmill.model import (
    LINES,
    PRECEDENCE,
    Condition,
    Holder,
    Item,
    ItemRef,
    Kind,
    Waiter,
    carrier,
    own_holder,
    placed,
)
from shipmill.start import Held
from shipmill.status import CLOSED_STATES, Facts, Issue, QuestionsRoom, questions_room

SCHEMA = 1  # S-094-9: raised by a change that removes or renames a key, or changes a value's meaning
LINKED_STATES = frozenset({"IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"})  # its open pull requests, as --item reads
OPEN_PULL = re.compile(r"(?<![\w/])#(\d+):(?:open|draft)\b")
DONE = frozenset({"closed", "merged", "not_planned"})
RATE_LIMIT = re.compile(r"rate limit", re.IGNORECASE)  # S-094-12: GitHub's primary or secondary limit
ON_IT = re.compile(r"\bon it\b")  # S-094-7: a clears that acts on the item, named for one placed through another


def linked(repo: str, issue: Issue, opened: frozenset[int]) -> tuple[int, ...]:
    """S-091-7: the open items of the repo the issue counts with: its open pull requests
    (IN_PROGRESS, AGENT_DRAFT) or the open items it waits on (BLOCKED), as --item names them; a
    parent moving through its children counts by its own conditions alone (S-094-5)"""
    found: list[int] = []
    if issue.state in LINKED_STATES:
        found = [int(n) for n in OPEN_PULL.findall(issue.note)]
    elif issue.state == "BLOCKED" and not issue.note.startswith(CHILDREN):
        for w in WAIT.finditer(issue.note):
            if w["state"].lower() in DONE:
                continue  # a closed wait counts for nothing, and is never parsed (a gone #0 among them)
            ref = ItemRef.parse(w["ref"])
            if ref.repo.casefold() == repo.casefold():
                found.append(ref.number)
    return tuple(dict.fromkeys(n for n in found if n in opened and n != issue.number))


def waits_on(repo: str, issue: Issue) -> tuple[ItemRef, ...]:
    """S-094-3: the not-closed targets of a BLOCKED note, of this repo or another, and the open
    pull requests of an IN_PROGRESS or AGENT_DRAFT note; and the open opportunity issues a
    request triaged as an opportunity is grouped into (S-094-6, #1643). S-153-4: each parsed
    once here, and one item under two spellings of its repo is one, the first"""
    if issue.state in LINKED_STATES:
        found = [ItemRef(repo, int(n)) for n in OPEN_PULL.findall(issue.note)]
    elif issue.state == "BLOCKED":
        found = [ItemRef.parse(w["ref"]) for w in WAIT.finditer(issue.note) if w["state"].lower() not in DONE]
    elif issue.state == "TRIAGED" and issue.verdict == "opportunity" and not issue.proposal:
        found = [ItemRef(repo, n) for n in issue.grouped]
    else:
        found = []
    return tuple(dict.fromkeys(found))


def pull_links(repo: str, number: int, on: Sequence[ItemRef], opened: frozenset[int]) -> tuple[int, ...]:
    """S-041-22: the open items of the repo a pull request held by its Depends on lines counts
    with, as a BLOCKED issue counts with what it waits on"""
    found = []
    for ref in on:
        if ref.repo.casefold() == repo.casefold() and ref.number in opened and ref.number != number:
            found.append(ref.number)
    return tuple(dict.fromkeys(found))


def blocking(repo: str, number: int, holds: Holds, buckets: Mapping[int, str]) -> tuple[Waiter, ...]:
    """S-094-14: the open issues that wait on the item, by the code --item's blocks come from
    (S-088-14): each of the repo with its bucket, any other with its walk state's line"""
    return waiters(ItemRef(repo, number), holds, buckets.get)


def local_links(facts: Facts) -> tuple[Holds, dict[int, str]]:
    """S-094-14: the repo's BLOCKED open issues with what each waits on, from the notes the
    facts already hold, and the bucket of each, as --item reads them (S-088-14); and its pull
    requests held by their Depends on lines, parked (S-041-22)"""
    opened = [i for i in facts.issues if i.state not in CLOSED_STATES and not i.closed]
    holds = local_holds(facts.repo, [(i.number, i.state, i.note, i.title) for i in opened])  # S-104-11: their titles
    buckets = {ref.number: bucket(facts, ref.number, Kind.ISSUE) for ref, _, _, _ in holds.values()}
    pulls = item_status.pull_holds(facts)
    buckets |= {ref.number: bucket(facts, ref.number, Kind.PULL) for ref, _, _, _ in pulls.values()}
    return holds | pulls, buckets


def held_first(facts: Facts) -> dict[int, Held]:
    """S-130-16: the first clause of the start predicate that holds each open candidate, from
    queue's own read of the repo's facts; never held.json, the gate's cache"""
    found = start_facts(facts)
    held = {}
    for issue in facts.issues:
        if issue.state in CLOSED_STATES or issue.closed or issue.start is None:
            continue
        holds = start_read(facts, issue, found).holds
        if holds:
            held[issue.number] = holds[0]
    return held


def items(
    facts: Facts,
    read_detail: Callable[[int], PullDetail],
    window: LandWindow | None,
    start: Sequence[int] | None = None,
    held: tuple[Holds, Mapping[int, str]] | None = None,
) -> dict[int, Item]:
    """S-094-1, S-094-2, S-094-8: the records of the open items from start (every open item
    when None) and of the open items of the repo they count with, by number; --item and the
    summary both build theirs here"""
    issues = {i.number: i for i in facts.issues if i.state not in CLOSED_STATES and not i.closed}
    kinds = {n: Kind.ISSUE for n in issues} | {p.number: Kind.PULL for p in facts.pulls}
    opened = frozenset(kinds)
    links = {n: linked(facts.repo, i, opened) for n, i in issues.items()}
    pull_waits = {p.number: item_status.pull_waits(facts, p.number) for p in facts.pulls}
    links |= {n: pull_links(facts.repo, n, on, opened) for n, on in pull_waits.items() if on}
    # #1981: an idle item counts with the open item its hand waits on, as --item reads it
    idle = {n: (on,) for n in kinds if (on := item_status.idle_waits(facts, n)) is not None}
    links |= {
        n: tuple(dict.fromkeys((*links.get(n, ()), *pull_links(facts.repo, n, on, opened)))) for n, on in idle.items()
    }
    # S-130-16: a held candidate whose first clause names a holder sits on that holder alone,
    # with that clause's reason and clears, and counts with no other item
    first = {n: h for n, h in held_first(facts).items() if h.holder in HELD_ON}
    links |= {n: () for n in first}
    todo = list(kinds if start is None else start)
    conditions: dict[int, tuple[Condition, ...]] = {}
    while todo:  # the closure over links, each item explained once
        n = todo.pop()
        if n not in conditions:
            conditions[n] = explain(facts, Ref(str(n), n, kinds.get(n)), read_detail, window).conditions
            todo.extend(links.get(n, ()))
    own = {n: HELD_ON[first[n].holder] if n in first else own_holder(found) for n, found in conditions.items()}
    lines = placed(own, {n: links.get(n, ()) for n in conditions}, PRECEDENCE)

    def deciding(n: int) -> Condition:
        on = carrier(lines, n)
        if on in first:  # S-130-16: its first clause's reason and clears place it
            return held_condition(first[on])
        return next(c for c in conditions[on] if c.holder is lines[on][0])

    holds, buckets = local_links(facts) if held is None else held
    dates = item_status.answer_dates(facts)  # S-094-17: read once, from the rows the facts carry
    # read only where explain read it already: an issue's conditions read the project heads
    heads = item_status.projects(facts).heads if any(n in issues for n in conditions) else {}
    found = {}
    for n in sorted(conditions):
        holder, via = lines[n]
        issue = issues.get(n)
        decided = deciding(n)
        head = heads.get(n)
        # #2188: a closing head waits on what its check waits on, the items its why names
        checks = () if issue is None or head is None else item_status.check_waits(facts, head)
        found[n] = Item(
            n,
            kinds[n],
            holder,
            via,
            None if issue is None else item_status.accepts(facts, issue),
            decided.reason,
            named(decided.clears, via, carrier(lines, n)),
            decided.step,
            tuple(
                dict.fromkeys(
                    (
                        *(pull_waits.get(n, ()) if issue is None else waits_on(facts.repo, issue)),
                        *checks,
                        *idle.get(n, ()),
                    )
                )
            ),
            conditions[n],
            blocking(facts.repo, n, holds, buckets),
            None if issue is None else issue.parent,
            None if issue is None else dates.get(n),
        )
    return found


def split_of(found: Mapping[int, Item]) -> dict[Holder, dict[Kind, tuple[int, ...]]]:
    """S-094-1: each holder's issues and pull requests, ascending"""
    by: dict[Holder, dict[Kind, list[int]]] = {h: {Kind.ISSUE: [], Kind.PULL: []} for h in Holder}
    for n, item in found.items():
        by[item.holder][item.kind].append(n)
    return {h: {k: tuple(sorted(ns)) for k, ns in kinds.items()} for h, kinds in by.items()}


@dataclass(frozen=True, slots=True)
class Queue:
    """S-094-1, S-094-7: the repo's open items by who holds them"""

    repo: str
    issues: int
    pulls: int
    items: tuple[Item, ...]
    holds: Holds = field(default_factory=dict)  # S-094-15: its BLOCKED issues' holds, for the fleet
    buckets: Mapping[int, str] = field(default_factory=dict)  # and their buckets
    questions: QuestionsRoom | None = None  # S-120-10: [agents] questions against what waits; None without the key
    clauses: Mapping[int, str] = field(default_factory=dict)  # S-130-16: each held candidate's first clause

    def linked(self, fleet: Holds) -> Queue:
        """S-094-15: its records with what waits on each across the fleet's repos, its own
        holds and the other repos' together"""
        held = merged(self.holds, fleet)
        found = tuple(replace(i, blocks=blocking(self.repo, i.number, held, self.buckets)) for i in self.items)
        return replace(self, items=found)

    def record(self) -> dict[str, object]:
        split = split_of({i.number: i for i in self.items})
        found: dict[str, object] = {
            "schema": SCHEMA,
            "repo": self.repo,
            "totals": {"issues": self.issues, "pulls": self.pulls},
            "split": {
                h.value: {"issues": list(ks[Kind.ISSUE]), "pulls": list(ks[Kind.PULL])} for h, ks in split.items()
            },
            "items": [self.item_record(i) for i in self.items],
        }
        if self.questions is not None:  # S-120-10: an added key, there only with [agents] questions
            found["questions"] = self.questions.record()
        return found

    def item_record(self, item: Item) -> dict[str, object]:
        """S-094-1's record of the item; a held candidate's adds the clause that places it (S-130-16)"""
        found = item.record()
        if item.number in self.clauses:
            found["clause"] = self.clauses[item.number]
        return found

    def text(self) -> str:
        """S-094-7: each holder's label with its items, an item others wait behind first (most
        waiting first, then by number), the rest ascending; an item placed through another names
        it, and the waits on you label counts the items to act on once it holds such an item"""
        behind = waiting_behind(self.repo, self.items)
        lines = [f"{self.repo}: {counted(self.issues, 'open issue')}, {counted(self.pulls, 'pull request')}"]
        if self.questions is not None:  # S-120-10
            lines.append(f"  questions: {self.questions.text()}")
        for holder, label in LINES:
            held = sorted((i for i in self.items if i.holder is holder), key=lambda i: i.number)
            lead = sorted((i for i in held if behind[i.number]), key=lambda i: (-len(behind[i.number]), i.number))
            if not held:
                lines.append(f"  {label}: none")
            elif holder is Holder.MAINTAINER and any(i.via is not None for i in held):
                own = sum(1 for i in held if i.via is None)
                lines.append(f"  {label}: {own} to act on, {counted(len(held), 'item')}")
            else:
                lines.append(f"  {label}")
            ordered = [*lead, *(i for i in held if not behind[i.number])]
            lines += [f"    {item_line(i, behind[i.number])}" for i in ordered]
        return "\n".join(lines) + "\n"


def named(clears: str, via: int | None, on: int) -> str:
    """S-094-7, #2551: the clears of an item placed through another names the item it acts on,
    `on` the carrier at the end of its via links, in the text and the JSON alike"""
    return clears if via is None else ON_IT.sub(f"on #{on}", clears)


def waiting_behind(repo: str, found: Sequence[Item]) -> dict[int, tuple[str, ...]]:
    """S-094-7: for each item, the items that count with it through their via links and the
    issues that wait on it (its blocks, S-094-14), this repo's as #N first by number, then the
    others' as owner/name#N"""
    by_number = {i.number: i for i in found}
    refs: dict[int, dict[tuple[str, int], ItemRef]] = {i.number: {} for i in found}
    for item in found:
        for waiter in item.blocks:
            refs[item.number].setdefault(waiter.ref.key, waiter.ref)
        own = ItemRef(repo, item.number)
        on = item.via
        while on is not None:
            refs[on].setdefault(own.key, own)
            on = by_number[on].via
    return {
        n: tuple(
            r.shown(repo) for r in sorted(held.values(), key=lambda r: (r.repo.casefold() != repo.casefold(), r.key))
        )
        for n, held in refs.items()
    }


def item_line(item: Item, behind: Sequence[str]) -> str:
    """S-094-7: `#N <kind>: [via #M: ]<why> (clears: <clears>)[ [K wait behind it: #a, #b]]`;
    the clears of an item placed through another already says which item it acts on (named)"""
    via = "" if item.via is None else f"via #{item.via}: "
    waiting = f" [{len(behind)} wait{'s' if len(behind) == 1 else ''} behind it: {', '.join(behind)}]" if behind else ""
    return f"#{item.number} {item.kind.value}: {via}{item.why} (clears: {item.clears}){waiting}"


def counted(count: int, what: str) -> str:
    return f"{count} {what}{'' if count == 1 else 's'}"


def queue(facts: Facts, read_detail: Callable[[int], PullDetail], window: LandWindow | None) -> Queue:
    issues = sum(1 for i in facts.issues if i.state not in CLOSED_STATES and not i.closed)
    holds, buckets = local_links(facts)
    found = tuple(items(facts, read_detail, window, held=(holds, buckets)).values())
    clauses = {n: h.clause.value for n, h in held_first(facts).items()}
    return Queue(facts.repo, issues, len(facts.pulls), found, holds, buckets, questions_room(facts), clauses)


def fleet_linked(queues: Sequence[Queue]) -> list[Queue]:
    """S-094-15: each repo's queue with the waiters of every repo the fleet read"""
    fleet = merged(*(q.holds for q in queues))
    return [q.linked(fleet) for q in queues]


def rate_limited(error: str) -> bool:
    """S-094-12: a read GitHub refused for its rate limit"""
    return RATE_LIMIT.search(error) is not None


def not_read(repo: str) -> dict[str, object]:
    """S-094-12: a fleet entry left unread once GitHub's rate limit was reached"""
    return {"schema": SCHEMA, "repo": repo, "error": "not read: GitHub's rate limit was reached on an earlier repo"}
