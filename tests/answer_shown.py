"""One item's reading as `items show`'s answer makes it, for the tests that check its parts without the
graph around it: the drill, the reading placed through its chain, the links it couldn't read, and an
open pull request's stored verdict, each by the function the answer calls"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.source import Unread
from shipmill.domain.items.state import Rules
from shipmill.domain.items.walk import GateRecord, Placement, Reading, chain, derive
from shipmill.domain.reference import ItemRef
from shipmill.ops.item_answer import (
    Drilled,
    ItemStore,
    ShownVerdict,
    VerdictInputs,
    drill,
    linked,
    root_facts,
    root_verdict,
    with_parents,
)


@dataclass(frozen=True, slots=True)
class Shown:
    """S-158-14, S-158-15: N's facts, its reading placed through its chain and the links the read
    path couldn't read; spec 162: what waits on N is the graph's (D-216: no cache ages)"""

    facts: ItemFacts
    reading: Reading | None  # None for a closed item
    placement: Placement | None
    unread: tuple[Unread, ...]
    now: dt.datetime
    bot_login: str | None = None  # D-62: the --bot-login, whose App alone writes shipmill's own text
    verdict: ShownVerdict | None = None  # S-159-9: the stored verdict whose key matches, the window applied
    verdicts: bool = False  # S-159-10: N is an open pull request whose verdict was looked up
    verdict_error: str | None = None  # S-161-5: why no verdict is shown, for a looked-up one (#3076 F-5)


def show(
    source: ItemStore,
    ref: ItemRef,
    gate: GateRecord,
    rules: Rules,
    now: dt.datetime,
    max_age: dt.timedelta,
    bot_login: str | None = None,
    found: Drilled | None = None,
    verdicts: VerdictInputs | None = None,
) -> Shown:
    """S-158-14 to S-158-17: N's answer through the read path, or from a drill already made (with
    its parents read, `with_parents`); a failed read of N itself raises a ShipmillError naming why, a
    failed read of a link is kept as unread. With verdicts, an open pull request's stored verdict
    whose key matches (spec 159, section 5)"""
    if found is None:
        found = drill(source, ref, max_age, bot_login=bot_login)
        found = Drilled(ref, *with_parents(source, found.known, found.unread, max_age))
    facts = root_facts(found)
    known = {r: k.facts for r, k in found.known.items()}
    reading: Reading | None = None
    placement: Placement | None = None
    if facts.open:
        readings, _ = derive(tuple(known.values()), gate, now, rules)
        home = [r for r in linked(readings) if r.item.facts.ref.repo.casefold() == ref.repo.casefold()]
        placed = chain(home, ref.repo)
        reading = next(r for r in home if r.number == ref.number)
        placement = placed[ref.number]
    unread = tuple(found.unread[r] for r in sorted(found.unread))
    looked = verdicts is not None and facts.open and facts.kind is Kind.PULL
    verdict, verdict_error = root_verdict(source, facts, verdicts, max_age, found.known, now)
    return Shown(
        facts,
        reading,
        placement,
        unread,
        now,
        bot_login=bot_login,
        verdict=verdict,
        verdicts=looked,
        verdict_error=verdict_error,
    )
