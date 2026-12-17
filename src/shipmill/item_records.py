"""Spec 094's records of the open items: who holds each, why, and what clears it, built from
one read of the repo's facts by the code `status --item` explains one item with (spec 088).
`status --summary` folds them onto its four lines (S-094-13) and `status --item --json` carries
one. `shipmill queue` no longer reads them: it is the gate's dry-run walk (spec 141)."""

import re
from collections.abc import Callable, Mapping, Sequence

from shipmill import item_status
from shipmill.item_links import Holds, local_holds, waiters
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
    PRECEDENCE,
    Condition,
    Item,
    ItemFacts,
    ItemRef,
    Kind,
    Waiter,
    carrier,
    own_holder,
    placed,
)
from shipmill.start import Held
from shipmill.status import CLOSED_STATES, Facts, Issue

SCHEMA = 1  # S-094-9: raised by a change that removes or renames a key, or changes a value's meaning
LINKED_STATES = frozenset({"IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"})  # its open pull requests, as --item reads
OPEN_PULL = re.compile(r"(?<![\w/])#(\d+):(?:open|draft)\b")
DONE = frozenset({"closed", "merged", "not_planned"})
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
    if issue.state == "TRIAGED" and issue.verdict == "opportunity" and not issue.proposal:
        return tuple(dict.fromkeys(ItemRef(repo, n) for n in issue.grouped))
    return note_waits(repo, issue.state, issue.note)


def note_waits(repo: str, state: str, note: str) -> tuple[ItemRef, ...]:
    """#2947: what an open issue's state note says it waits on, as `status --item` reads it: the
    open pull requests of an IN_PROGRESS or AGENT_DRAFT note, the not-closed targets of a BLOCKED
    note (an `unknown` one among them), of this repo or another; none for any other state"""
    if state in LINKED_STATES:
        found = [ItemRef(repo, int(n)) for n in OPEN_PULL.findall(note)]
    elif state == "BLOCKED":
        found = [ItemRef.parse(w["ref"]) for w in WAIT.finditer(note) if w["state"].lower() not in DONE]
    else:
        found = []
    return tuple(dict.fromkeys(found))


def pull_links(repo: str, number: int, on: Sequence[ItemRef], opened: frozenset[int]) -> tuple[int, ...]:
    """S-041-22: the open items of the repo a pull request held by what it depends on (S-160-23) counts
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
    requests held by what they depend on, parked (S-041-22, S-160-23)"""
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
        waits = tuple(
            dict.fromkeys(
                (
                    *(pull_waits.get(n, ()) if issue is None else waits_on(facts.repo, issue)),
                    *checks,
                    *idle.get(n, ()),
                )
            )
        )
        record = ItemFacts(
            ItemRef(facts.repo, n), kinds[n], waits_on=waits, parent=None if issue is None else issue.parent
        )
        found[n] = Item(
            record,
            holder,
            via,
            None if issue is None else item_status.accepts(facts, issue),
            decided.reason,
            named(decided.clears, via, carrier(lines, n)),
            decided.step,
            conditions[n],
            blocking(facts.repo, n, holds, buckets),
            None if issue is None else dates.get(n),
        )
    return found


def named(clears: str, via: int | None, on: int) -> str:
    """S-094-7, #2551: the clears of an item placed through another names the item it acts on,
    `on` the carrier at the end of its via links, in the text and the JSON alike"""
    return clears if via is None else ON_IT.sub(f"on #{on}", clears)
