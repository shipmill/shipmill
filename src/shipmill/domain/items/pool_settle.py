"""What became of a pool review's earlier proposals, and whether anything changed since its newest run
(S-145-12, S-145-13, S-165-13)"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label_registry import FOCUS
from shipmill.domain.items.listing import Listing
from shipmill.domain.items.pool_findings import cluster, duplicate_print
from shipmill.domain.items.pool_held import STALE, Held, HeldRow, stale_print
from shipmill.domain.items.pool_item import Pool, linked
from shipmill.domain.items.pool_proposal import (
    Fingerprint,
    Proposal,
    ProposalId,
    ProposalKind,
    digest,
    ranked,
    ref_of,
)
from shipmill.domain.items.pool_record import (
    BY_HAND,
    NEW_CAP,
    OPEN_CAP,
    Event,
    EventData,
    PoolRecord,
    event_line,
    hidden,
)


def crossed(record: PoolRecord, listing: Listing, now: dt.datetime, since: dt.date | None = None) -> list[int] | None:
    """S-165-13: the held issues the newest run comment lists, open in the list read, that crossed
    STALE_DAYS without an update since that run, by number; read from the list read alone. None
    when the newest run read the held pool under another setting of the key (a `Held:` line with
    since None, or none with since set), so the key's change reads in full"""
    if not record.runs:
        return []
    run = record.runs[-1]
    if (run.held is None) != (since is None):
        return None
    found = []
    for number in sorted(run.held or {}):
        listed = listing.items.get(number)
        if listed is None or listed.kind is not Kind.ISSUE:
            continue
        if run.time - listed.updated < STALE <= now - listed.updated:
            found.append(number)
    return found


def held_listed(record: PoolRecord, listing: Listing, home: str, now: dt.datetime) -> list[HeldRow]:
    """The held issues an unchanged run lists: the newest run comment's, still open in the list
    read, with their titles and updates from it, the least recently updated first"""
    run = record.runs[-1] if record.runs else None
    found = []
    for number, (created, _) in (run.held or {}).items() if run is not None else ():
        listed = listing.items.get(number)
        if listed is not None and listed.kind is Kind.ISSUE:
            found.append(Held(ref_of(home, number), listed.title, created, listed.updated))
    return [h.shown(home, now) for h in sorted(found, key=lambda h: (h.updated, h.ref))]


def digest_of_open(listings: Mapping[str, Listing], record: int | None, home: str) -> str:
    """The digest of the open items a run ran on, the record left out"""
    refs = sorted(
        f"{repo.lower()}#{n}"
        for repo, listing in listings.items()
        for n in listing.items
        if not (repo.lower() == home and n == record)
    )
    return digest(*refs)


def unchanged(
    record: PoolRecord, listings: Mapping[str, Listing], open_digest: str, direction: str | None, home: str
) -> bool:
    """S-145-13: nothing changed since the newest run comment: no open item updated after its
    time, the same open set and direction, and no comment on the record since"""
    if not record.runs:
        return False
    run = record.runs[-1]
    if run.open_digest != open_digest or run.direction != direction:
        return False
    if any(at > run.created for at in record.comments):
        return False
    return all(
        item.updated <= run.time
        for repo, listing in listings.items()
        for n, item in listing.items.items()
        if not (repo.lower() == home and n == record.number)
    )


def current(p: Proposal, pool: Pool) -> Proposal | None:
    """A recorded cluster or duplicate re-read on the pool, its evidence and fingerprint as they
    stand; None when one of its items is no longer open"""
    if not all(r in pool.items for r in p.items):
        return None
    if p.kind is ProposalKind.CLUSTER:
        return cluster(pool, p.items[0], p.items[1:], str(p.evidence.get("case", "")))
    if p.kind is ProposalKind.DUPLICATE:
        return Proposal(
            p.id, p.kind, p.items, p.evidence, duplicate_print(pool.items[p.items[0]], pool.items[p.items[1]]), p.score
        )
    if p.kind is ProposalKind.HELD_STALE:
        return Proposal(p.id, p.kind, p.items, p.evidence, stale_print(p.items[0], pool.items[p.items[0]].updated))
    return p


@dataclass(frozen=True, slots=True)
class Settled:
    """A run's open proposals, ranked, and its run comment's event lines"""

    open: list[Proposal]
    lines: list[str]
    proposed: list[Proposal]


def settle(record: PoolRecord, pool: Pool, found: Sequence[Proposal]) -> Settled:
    """What became of each earlier proposal, and the new ones this run adds: a recorded one is
    taken by hand when its links, close or focus are there, lapses when its cause is gone or an
    item closed, and is declined by a note; an App's write that was undone declines it
    (S-145-12); a take of the App's that isn't finished stays open; at most NEW_CAP new ones, the
    best evidenced first, in the room OPEN_CAP leaves beside the kept ones"""
    computed = {p.id: p for p in found}
    lines: list[str] = []
    undone: dict[ProposalId, Fingerprint] = {}
    for pid, last in record.latest().items():
        if last.event is not Event.TAKEN or not last.by_app or not all(r in pool.items for r in last.items):
            continue
        if last.kind is ProposalKind.CLUSTER and not linked(pool, last.items[0], last.items[1:]):
            again = cluster(pool, last.items[0], last.items[1:], "")
        elif last.kind is ProposalKind.DUPLICATE:  # the App closed it, and it is open again
            print_ = duplicate_print(pool.items[last.items[0]], pool.items[last.items[1]])
            again = Proposal(pid, ProposalKind.DUPLICATE, last.items, {}, print_)
        elif last.kind is ProposalKind.HELD_STALE:  # S-165-10: the App closed it, and the reopen is the veto
            print_ = stale_print(last.items[0], pool.items[last.items[0]].updated)
            again = Proposal(pid, ProposalKind.HELD_STALE, last.items, {}, print_)
        else:
            continue
        undone[pid] = again.fingerprint
        lines.append(_undone(again))
    kept: list[Proposal] = []
    latest = record.latest()
    for prev in record.proposals:
        if pool.partial and any(r not in pool.items for r in prev.items):
            kept.append(prev)  # an item the capped read didn't reach is unknown, not closed
            continue
        now = current(prev, pool) if prev.kind is ProposalKind.CLUSTER else computed.get(prev.id)
        told = latest.get(prev.id)
        if _by_hand(prev, pool) and told is not None and told.event is Event.TAKEN and told.by_app:
            kept.append(prev)  # `pool take` failed after its links or close: run again, it finishes (S-171-3)
        elif _by_hand(prev, pool):
            lines.append(event_line(Event.TAKEN, now or prev, BY_HAND))
        elif now is None:
            lines.append(event_line(Event.LAPSED, prev))
        elif record.declined(now, undone):
            lines.append(event_line(Event.DECLINED, now))
        else:
            kept.append(now)
            if told is None:  # the run that proposed it failed before its run comment
                lines.append(event_line(Event.PROPOSED, now))
    known = {p.id for p in record.proposals}
    room = max(0, min(NEW_CAP, OPEN_CAP - len(kept)))  # a kept proposal is never cut for a new one
    proposed = [p for p in found if p.id not in known and not record.declined(p, undone)][:room]
    opened = ranked([*kept, *proposed])
    lines += [event_line(Event.PROPOSED, p) for p in proposed]
    return Settled(opened, lines, proposed)


def _by_hand(p: Proposal, pool: Pool) -> bool:
    """A proposal whose links, close, or focus are found already there"""
    if p.kind is ProposalKind.CLUSTER:
        return all(r in pool.items for r in p.items) and linked(pool, p.items[0], p.items[1:])
    if p.kind is ProposalKind.DUPLICATE:
        return p.items[0] not in pool.items and p.items[1] in pool.items
    if p.kind is ProposalKind.FOCUS:
        return p.items[0] in pool.items and FOCUS in pool.items[p.items[0]].labels
    if p.kind is ProposalKind.HELD_STALE:
        return p.items[0] not in pool.items
    return False


def _undone(p: Proposal) -> str:
    """The event line of an App's write found undone, named by its kind and items"""
    data: EventData = {"kind": p.kind.value, "items": [str(r) for r in p.items]}
    named = ", ".join(str(r) for r in p.items)
    return f"- {Event.UNDONE} {p.id} (fingerprint {p.fingerprint}): {p.kind} {named} {hidden(data)}"
