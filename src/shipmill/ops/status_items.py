"""#4040 (S-009-66): each open item's state and holder as `shipmill items show N` gives them, for `status` to place
the item by: the same derivation (`domain.items.walk.derive`, then `chain` over the readings `item_answer.linked`
gives) over the facts the item cache keeps, with the gate's own record and the clock. Nothing is read here: the
caller hands in what the cache keeps (`KnownOf`), and the rules, which read only what the cache keeps too, so a run
makes no GitHub call more than before (S-009-69)."""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.source import Known
from shipmill.domain.items.state import Rules
from shipmill.domain.items.walk import GateRecord, chain, derive
from shipmill.domain.reference import ItemRef
from shipmill.ops.item_answer import DEPTH, linked, reached

type KnownOf = Callable[[Sequence[ItemRef]], Mapping[ItemRef, Known]]
"""The facts the item cache keeps of each of the refs, with when they were read and written; a ref it keeps none of is
left out"""


@dataclass(frozen=True, slots=True)
class CachedReading:
    """One open item of the repo as `items show` reads it from the cached facts: its state (an issue's triage state, a
    pull request's waiting row, None for a pull request in no row), that state's note, its holder placed through its
    chain, the holder its own reading gives (`held_by`, as the triage read's row holds it), when the facts it is read
    from last changed (`Known.changed_at`: read from GitHub, or moved by shipmill's own write since), whether it is a
    draft and the App's own, what it waits on, its blocked-by relations and its assignees"""

    number: int
    kind: Kind
    state: str | None
    note: str
    holder: Holder
    held_by: Holder
    changed_at: dt.datetime
    draft: bool = False
    by_app: bool = False
    waits: tuple[ItemRef, ...] = ()
    blocked_by: tuple[ItemRef, ...] = ()
    assignees: tuple[str, ...] = ()


def links_of(facts: ItemFacts, bot_login: str | None) -> tuple[ItemRef, ...]:
    """What an item's links reach, as `items show` drills them (`item_answer.reached`), and its parent"""
    return (*reached(facts, bot_login), *([] if facts.parent is None else [facts.parent]))


def gathered(opened: Sequence[ItemRef], known_of: KnownOf, bot_login: str | None) -> dict[ItemRef, Known]:
    """The facts kept of the open items, and of what their links reach and their parents, round by round to DEPTH:
    the triage rules read a linked item's state, and an issue's parent, among the facts they are given. What the
    cache keeps no facts of stays out: nothing is read for it"""
    found = dict(known_of(opened))
    asked = set(opened)
    for _ in range(DEPTH):
        more = [r for k in found.values() if k.facts.open for r in links_of(k.facts, bot_login)]
        fresh = [r for r in dict.fromkeys(more) if r not in asked]
        if not fresh:
            break
        asked.update(fresh)
        found.update(known_of(fresh))
    return found


def readings(
    known: Mapping[ItemRef, Known], gate: GateRecord, now: dt.datetime, rules: Rules, repo: str, bot_login: str | None
) -> dict[int, CachedReading]:
    """Each open item of repo among known, by number, read as `item_answer.built` reads it: its state, `state or row`,
    and its holder through the chain of the repo's readings. One whose links reach an item known keeps no facts of is
    left out: `items show` would read that row from GitHub (S-158-14), and read without it, as an open one, the item
    could read as held by what has closed, so the walk's record places it instead"""
    facts = tuple(k.facts for k in known.values())
    if not any(f.open for f in facts):
        return {}
    derived, _ = derive(facts, gate, now, rules)
    home = [r for r in linked(derived) if r.item.facts.ref.repo.casefold() == repo.casefold()]
    placed = chain(home, repo)
    found = {}
    for reading in home:
        item, ref = reading.item, reading.item.facts.ref
        if any(r not in known for r in links_of(known[ref].facts, bot_login)):
            continue
        pull = item.facts.pull
        author = item.facts.author
        app = bot_login is not None and author is not None and author.login.casefold() == bot_login.casefold()
        found[ref.number] = CachedReading(
            ref.number,
            item.kind,
            item.state or item.row,
            item.note or "",
            placed[ref.number].holder,
            reading.own,
            known[ref].changed_at,
            draft=pull is not None and pull.draft,
            by_app=app,
            waits=tuple(r for r in item.facts.waits_on if r != ref),
            blocked_by=item.facts.blocked_by,
            assignees=item.facts.assignees,
        )
    return found
