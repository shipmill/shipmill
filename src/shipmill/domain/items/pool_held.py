"""The held pool (spec 165): the self-found issues that wait on the maintainer, and which of them went
stale"""

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TypedDict

from shipmill.domain.items import item_marks, item_rules
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_text import author_named, body_own, part_covered, same_login, spec_for, trusted, unbound
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.pool_item import Pool, PoolItem
from shipmill.domain.items.pool_proposal import (
    Fingerprint,
    Proposal,
    ProposalKind,
    fingerprint,
    proposal_id,
    ref_of,
    stamp,
)
from shipmill.domain.reference import ItemRef

STALE_DAYS = 30  # days without an update after which a held issue is proposed held-stale (S-165-9)
STALE = dt.timedelta(days=STALE_DAYS)


class HeldRow(TypedDict):
    """A held issue, as `held` lists it"""

    number: str
    title: str
    created: str
    days: int


@dataclass(frozen=True, slots=True)
class Held:
    """One open self-found issue: its reference, title, creation and last update"""

    ref: ItemRef
    title: str
    created: dt.datetime
    updated: dt.datetime

    def days(self, now: dt.datetime) -> int:
        return (now - self.updated).days

    def shown(self, home: str, now: dt.datetime) -> HeldRow:
        """S-165-9: the issue as `held` lists it"""
        return {
            "number": self.ref.shown(home),
            "title": self.title,
            "created": stamp(self.created),
            "days": self.days(now),
        }


def pulled(pool: Pool, bot: str) -> set[ItemRef]:
    """The home's issues an open pull request of it is on, as the triage read reads one off an
    issue's timeline (S-165-3 keeps such an issue's state): it closes the issue, builds part of it
    (part_covered), or is its spec by an author D-16 trusts (item_rules.spec_prs)"""
    found: set[ItemRef] = set()
    for pull in pool.pulls():
        found.update(pull.closes)
        if pull.ref.repo != pool.home:
            continue
        part = item_marks.part_of(pull.body)
        # read without its createdAt or its comments, so a person's body binds no reading (unbound)
        if part is not None and part_covered(
            body_own(pull.body, author_named(pull.author, pull.association), bot), pull.body, part, unbound
        ):
            found.add(ref_of(pool.home, part))
        spec = spec_for(pull.body)
        if spec is not None and trusted(pull.author, pull.association, bot):
            found.add(ref_of(spec[0] or pool.home, spec[1]))
    return found


def candidates(pool: Pool, bot: str, since: dt.date | None, only: Iterable[ItemRef] | None = None) -> list[PoolItem]:
    """The home's open issues that may be held: those the App filed on or after `[agents]
    self_found_held_since`, none without the key; with ``only``, of those issues alone (a take's
    check). One an open pull request is on is none (pulled)"""
    if since is None:
        return []
    wanted = None if only is None else set(only)
    on = pulled(pool, bot)
    return [
        i
        for i in pool.issues()
        if i.ref.repo == pool.home
        and (wanted is None or i.ref in wanted)
        and i.ref not in on
        and same_login(i.author, bot)
        and i.created.astimezone(dt.UTC).date() >= since
    ]


def held(
    found: Sequence[PoolItem],
    facts: Mapping[ItemRef, ItemFacts],
    pool: Pool,
    setup: item_rules.Setup,
    work: item_rules.WorkReads,
    now: dt.datetime,
) -> list[Held]:
    """S-165-9: the candidates the triage read's own rule reads as self-found
    (item_rules.self_found), each by its facts, the least recently updated first"""
    parents = {
        i.parent: ItemFacts(i.parent, Kind.ISSUE, labels=pool.items[i.parent].labels)
        for i in found
        if i.parent is not None and i.parent in pool.items
    }
    owner, _, name = pool.home.partition("/")
    context = item_rules.ReadContext(  # the rule reads only its items (a parent's labels) and work here
        repo=(owner, name),
        gates={},
        loops={},
        states={},
        closes={},
        issues=(),
        planned=(),
        windows={},
        held={},
        started={},
        opportunities={},
        stable=None,
        revisits=None,
        ids=None,
        items=item_rules.KnownItems(parents, now),
        work=work,
    )
    listed = [
        Held(i.ref, i.title, i.created, i.updated) for i in found if item_rules.self_found(facts[i.ref], setup, context)
    ]
    return sorted(listed, key=lambda h: (h.updated, h.ref))


def stale_print(ref: ItemRef, updated: dt.datetime) -> Fingerprint:
    """A held-stale proposal's fingerprint: its issue and its last update, so an update, a reopen
    among them, changes it"""
    return fingerprint(str(ref), stamp(updated))


def held_stale(found: Sequence[Held], home: str, now: dt.datetime) -> list[Proposal]:
    """S-165-9: held-stale for each held issue not updated for STALE_DAYS, the least recently
    updated ranking first (its score the days since its update)"""
    proposals = []
    for h in found:
        days = h.days(now)
        if now - h.updated < STALE:
            continue
        evidence = {"issue": h.ref.shown(home), "title": h.title, "updated": stamp(h.updated), "days": days}
        proposals.append(
            Proposal(
                proposal_id(ProposalKind.HELD_STALE, (h.ref,)),
                ProposalKind.HELD_STALE,
                (h.ref,),
                evidence,
                stale_print(h.ref, h.updated),
                (now - h.updated).total_seconds() / 86400,
            )
        )
    return proposals
