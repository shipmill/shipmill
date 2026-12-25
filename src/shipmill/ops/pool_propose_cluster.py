"""`pool propose cluster`: a root-cause cluster a session judged, recorded with its case (S-145-4)"""

from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.pool_findings import cluster
from shipmill.domain.items.pool_hub import PoolHub, PoolReads
from shipmill.domain.items.pool_item import linked, waits_on
from shipmill.domain.items.pool_proposal import ProposalRow, ranked, ref_of
from shipmill.domain.items.pool_record import OPEN_CAP, Event, event_line
from shipmill.domain.reference import ItemRef
from shipmill.ops.effect import Effect, Writes
from shipmill.ops.pool_record import Ledger, Steps, Terms
from shipmill.ops.refusal import Code, Next, Refusal, collect
from shipmill.ops.result import Result
from shipmill.policy.autonomy import Autonomy

NAME = "pool propose cluster"


@dataclass(frozen=True, slots=True, kw_only=True)
class Cluster:
    """What the command asks: the root and the members as given, and why they share the cause"""

    root: str
    members: tuple[str, ...]
    case: str
    dry_run: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class ClusterProposed(Result):
    """The cluster's root and the proposal as recorded"""

    item: ItemRef
    proposal: ProposalRow
    record: int | None
    level: str
    dry_run: bool
    writes: tuple[str, ...]


def parse_item(text: str, home: str) -> ItemRef | None:
    """`N`, `#N`, or `owner/name#N`; None for anything else"""
    given = text.strip()
    try:
        found = ItemRef.parse(given if "#" in given else f"#{given}", home=home)
    except ShipmillError:
        return None
    return ref_of(found.repo, found.number)


def _bad(said: str) -> Refusal:
    return Refusal(Code.BAD_ARGUMENTS, said, rule="S-145-5")


def propose_cluster(reads: PoolReads, hub: PoolHub, terms: Terms, given: Cluster) -> Effect[ClusterProposed]:
    """Records the cluster in the record's body and run comment, after every rule holds (S-145-5). The body
    goes first, and a run after a failure writes both"""
    home = hub.repo.lower()
    root, members = parse_item(given.root, home), [parse_item(m, home) for m in given.members]
    unread = [t for t, r in zip((given.root, *given.members), (root, *members), strict=True) if r is None]
    case = given.case.strip()
    collect(
        _bad(f"{', '.join(unread)} is no item: write N, #N, or owner/name#N") if unread else None,
        _bad("--case is empty or on several lines; give the session's case on one line")
        if len(case.splitlines()) != 1  # empty, or any break str.splitlines reads, as the record's reader splits
        else None,
    )
    assert root is not None
    named = [m for m in members if m is not None]
    collect(
        _bad("a cluster's root is never one of its members") if root in named else None,
        _bad("a member is named twice") if len(set(named)) != len(named) else None,
    )
    record = reads.record()
    pool = reads.pool(record)
    stage = terms.level(pool)
    others = [r for r in (root, *named) if r.repo != home]
    closed = [r for r in (root, *named) if r.repo == home and not pool.open_issue(r)]
    behind = waits_on(pool, root)
    cycle = [m for m in named if m in behind]
    proposal = cluster(pool, root, named, case)
    until = record.declines.get(proposal.id)
    held = f" while its fingerprint is {until}" if until is not None else " until the maintainer says otherwise"
    away = f"{', '.join(map(str, others))} is in another repository; a review writes only in {hub.repo}"
    looped = f"{root.shown(home)} already waits on {', '.join(m.shown(home) for m in cycle)}: linking would cycle"
    collect(
        Refusal(Code.OTHER_REPO, away, next=Next.YOU) if others else None,
        Refusal(Code.NOT_OPEN, f"{', '.join(r.shown(home) for r in closed)} is no open issue") if closed else None,
        Refusal(Code.ALREADY_LINKED, f"every member already waits on {root.shown(home)}")
        if not closed and not others and linked(pool, root, named)
        else None,
        Refusal(Code.LINK_CYCLE, looped) if cycle else None,
        Refusal(Code.PROPOSAL_DECLINED, f"{proposal.id} was declined{held}", next=Next.MAINTAINER)
        if record.declined(proposal)
        else None,
    )
    kept = ranked(p for p in record.proposals if p.id != proposal.id)
    dropped = kept[OPEN_CAP - 1 :]  # the judged cluster is recorded; the lowest-ranked kept one lapses
    proposals = ranked([*kept[: OPEN_CAP - 1], proposal])
    events = [event_line(Event.PROPOSED, proposal), *(event_line(Event.LAPSED, p) for p in dropped)]
    ledger = Ledger(hub, record)
    hub.vet(ledger.listing(proposals))
    hub.vet(ledger.told(events, terms.now))
    dry = given.dry_run or stage is Autonomy.OBSERVE
    with Writes() as writes:
        steps = Steps(dry, writes)
        number = ledger.list(steps, proposals)
        ledger.add(steps, number, events, terms.now)
    result = ClusterProposed(
        NAME,
        item=ItemRef(hub.repo, root.number),
        proposal=proposal.record(home, "open"),
        record=number,
        level=stage.value,
        dry_run=dry,
        writes=tuple(steps.lines),
    )
    return Effect(result, writes.done)
