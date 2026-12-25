"""`pool review`: the open items read as a whole, what they propose, and what became of the earlier
proposals (spec 145). It never decides a move that is the maintainer's"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.items.pool_findings import ItemRow, Near, PlanServes, find
from shipmill.domain.items.pool_held import HeldRow, held_stale
from shipmill.domain.items.pool_hub import PoolHub, PoolReads
from shipmill.domain.items.pool_proposal import Proposal, ProposalRow, ranked
from shipmill.domain.items.pool_record import line_text, run_comment
from shipmill.domain.items.pool_settle import crossed, digest_of_open, held_listed, settle, unchanged
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Writes
from shipmill.ops.pool_record import Ledger, Steps, Terms, held
from shipmill.ops.result import Result
from shipmill.policy.autonomy import Autonomy

NAME = "pool review"


@dataclass(frozen=True, slots=True)
class Spend:
    """What the run cost (S-145-14)"""

    graphql_points: int
    graphql_calls: int
    rest_calls: int


@dataclass(frozen=True, slots=True, kw_only=True)
class PoolReviewed(Result):
    """The open proposals, the seeds a session judges clusters from and a digest of every open item.
    `record` is the record issue's number, None before the first run that writes; `writes` has a line
    for each write, on a dry run for each it would make"""

    repo: str
    proposals: tuple[ProposalRow, ...]
    record: int | None
    level: str
    dry_run: bool
    unchanged: bool
    partial: bool
    spend: Spend
    events: tuple[str, ...] = ()
    references: tuple[Mapping[str, str], ...] = ()
    near: tuple[Near, ...] = ()
    items: tuple[ItemRow, ...] = ()
    held: tuple[HeldRow, ...] = ()
    writes: tuple[str, ...] = ()


def _rows(proposals: Sequence[Proposal], home: str) -> tuple[ProposalRow, ...]:
    return tuple(p.record(home, "open") for p in proposals)


def review(reads: PoolReads, hub: PoolHub, terms: Terms, line: PlanServes, dry_run: bool) -> Effect[PoolReviewed]:
    """Reads the record and the list query first, and when nothing changed since the newest run, and no
    held issue its run comment lists went stale since (S-165-13), gives the open proposals as they stand
    and writes nothing (S-145-13); else one full read, the proposals, the held pool, what became of the
    earlier ones, and under propose or act the record's body and one run comment (S-145-11)"""
    repo = hub.repo
    home = repo.lower()
    record = reads.record()
    listings = reads.listings(record)
    own = next(iter(listings.values()))
    direction = terms.direction
    digests = (digest_of_open(listings, record.number, home), None if direction is None else direction.digest)
    stage = terms.listed_level(own)
    dry = dry_run or stage is Autonomy.OBSERVE
    same = unchanged(record, listings, *digests, home)
    if same and crossed(record, own, terms.now, terms.self_found_since) == []:
        quiet = PoolReviewed(
            NAME,
            repo=repo,
            proposals=_rows(record.proposals, home),
            record=record.number,
            level=stage.value,
            dry_run=dry,
            unchanged=True,
            partial=False,
            spend=Spend(reads.points, reads.calls, hub.rest_calls),
            held=tuple(held_listed(record, own, home, terms.now)),
        )
        return Effect(quiet, NOTHING)
    pool = reads.pool(record)
    findings = find(pool, record.bot, direction, terms.slots, line)
    waiting = held(reads, pool, terms, record.bot)
    settled = settle(record, pool, ranked([*findings.proposals, *held_stale(waiting, home, terms.now)]))
    listed = None if terms.self_found_since is None else waiting
    text = run_comment(terms.now, *digests, len(settled.open), settled.lines, listed)
    ledger = Ledger(hub, record)
    hub.vet(ledger.listing(settled.open))
    hub.vet(text)
    with Writes() as writes:
        steps = Steps(dry, writes)
        number = ledger.list(steps, settled.open)
        ledger.run(steps, number, text)
    found = PoolReviewed(
        NAME,
        repo=repo,
        proposals=_rows(settled.open, home),
        record=number,
        level=stage.value,
        dry_run=dry,
        unchanged=False,
        partial=pool.partial,
        spend=Spend(reads.points, reads.calls, hub.rest_calls),
        events=tuple(line_text(x) for x in settled.lines),
        references=tuple(findings.references),
        near=tuple(findings.near),
        items=tuple(findings.items),
        held=tuple(h.shown(home, terms.now) for h in waiting),
        writes=tuple(steps.lines),
    )
    return Effect(found, writes.done)
