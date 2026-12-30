"""`pool take`: an open proposal the App may take, a cluster's links or an issue's close, with the comment
that says why and the record (spec 145, spec 165).

The links or the close go first, then the record's `taken` event, then the comments, and the record's
body last: while the body lists a proposal whose event says it is taken, the take isn't finished, and the
same command run again makes the steps that are left"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import ADVISORY
from shipmill.domain.items.item import Closed
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.label_registry import DECIDED
from shipmill.domain.items.pool_held import STALE, STALE_DAYS
from shipmill.domain.items.pool_hub import PoolHub, PoolReads
from shipmill.domain.items.pool_item import Pool, joins, linked, project_head, waits_on
from shipmill.domain.items.pool_proposal import (
    MAINTAINER_KINDS,
    Proposal,
    ProposalId,
    ProposalKind,
    ProposalRow,
    is_proposal_id,
)
from shipmill.domain.items.pool_record import BY_APP, Event, PoolRecord, event_line
from shipmill.domain.items.pool_settle import current
from shipmill.domain.items.pool_text import quoted
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks import question_family, verdicts
from shipmill.domain.marks.agent_marker import unmarked
from shipmill.domain.reference import ItemRef
from shipmill.ops.composed import write
from shipmill.ops.decision_decide import decided_body
from shipmill.ops.effect import Effect, Partial, Writes
from shipmill.ops.link import Link, link
from shipmill.ops.pool_record import Ledger, Steps, Terms, held, within
from shipmill.ops.refusal import Code, Next, Refusal, Refused, collect, refuse
from shipmill.ops.result import Result
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.decide import Level, Zone

NAME = "pool take"

DECIDED_AT = {  # the levels at which a take posts the decided comment (D-184; spec 145, cluster; S-165-10)
    ProposalKind.DUPLICATE: frozenset({Level.NOTIFY, Level.ASK}),
    ProposalKind.CLUSTER: frozenset({Level.NOTIFY}),
    ProposalKind.HELD_STALE: frozenset({Level.NOTIFY, Level.ASK}),
}
CLOSES = {ProposalKind.DUPLICATE: Closed.DUPLICATE, ProposalKind.HELD_STALE: Closed.NOT_PLANNED}


@dataclass(frozen=True, slots=True, kw_only=True)
class PoolTaken(Result):
    """The item the take wrote on, the cluster's root or the issue closed, and the proposal. `resumed` is
    true when an earlier run had begun the take, so this one made the steps that were left"""

    item: ItemRef
    proposal: ProposalRow
    record: int | None
    level: str
    zone: str
    zone_level: str
    dry_run: bool
    resumed: bool
    writes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Begun:
    """What the record and the items say of an earlier run of the same take: its links or its close are
    there (`written`), and its event is in the record (`noted`)"""

    written: bool = False
    noted: bool = False

    @property
    def undone(self) -> bool:
        """The record says the App took it and what it wrote is gone: someone took it back (S-145-12)"""
        return self.noted and not self.written


def _begun(found: Proposal, record: PoolRecord, pool: Pool, hub: PoolHub) -> Begun:
    last = record.latest().get(found.id)
    noted = last is not None and last.event is Event.TAKEN and last.by_app
    first, rest = found.items[0], found.items[1:]
    if first.repo != pool.home or pool.partial:
        return Begun(noted=noted, written=noted)
    if found.kind is ProposalKind.CLUSTER:
        there = linked(pool, first, rest) and (noted or all(r in pool.items for r in found.items))
        ours = noted or (there and all(_ours(hub.linked_by(_own(hub, m), first), record) for m in rest))
        return Begun(there and ours, noted)
    if first in pool.items:
        return Begun(False, noted)
    if noted:
        return Begun(True, True)
    closed = hub.closed(_own(hub, first))
    ours = closed is not None and closed.reason is CLOSES[found.kind] and _ours(closed.actor, record)
    return Begun(ours, False)


def _ours(login: str | None, record: PoolRecord) -> bool:
    return login is not None and same_login(login, record.bot)


def _own(hub: PoolHub, ref: ItemRef) -> ItemRef:
    """A home item's reference with its repo spelled as the hub's"""
    return ItemRef(hub.repo, ref.number)


def take(reads: PoolReads, hub: PoolHub, terms: Terms, pid_text: str, dry_run: bool) -> Effect[PoolTaken]:
    """Checks every rule before any write (S-145-8 to S-145-10), then writes a cluster's links and its
    root's comment, a duplicate's close, or a held-stale issue's close as not planned (S-165-10), at
    notify the decided comment too, and the record"""
    if not is_proposal_id(pid_text):
        raise refuse(Code.BAD_ARGUMENTS, f"{pid_text!r} is no proposal id: P- and eight hex digits", rule="S-145-10")
    pid = ProposalId(pid_text)
    record = reads.record()
    found = record.opened(pid)
    if found is None:
        said = f"{pid} is no open proposal of the record"
        raise refuse(Code.PROPOSAL_UNKNOWN, said, f"{cli_command()} pool review --json")
    pool = reads.pool(record)
    if found.kind in MAINTAINER_KINDS:
        said = f"{pid} is a {found.kind} proposal: a focus, hold or close is the maintainer's move (spec 108)"
        raise refuse(Code.MAINTAINER_MOVE, said, maintainer_fix(found, terms, pool), Next.MAINTAINER)
    stage = terms.level(pool)
    zone = Zone.IMPLEMENTATION if found.kind is ProposalKind.CLUSTER else Zone.TRIAGE_VERDICT
    at = terms.decisions.level(zone)
    begun = _begun(found, record, pool, hub)
    now = found if begun.written else current(found, pool)
    collect(
        *_moved(found, now, begun, record, pool),
        _unheld(found, begun, record, pool, terms, reads),
        *_levels(pid, found.kind, stage, zone, at),
    )
    assert now is not None
    target = _own(hub, now.items[0])
    thread = hub.thread(target.number)
    decided = at in DECIDED_AT[now.kind]
    comment = said_of(now, pool.home)
    earlier = _decided(thread, now)
    decision = decided_comment(now, terms, zone) if decided else None
    if decision is not None and earlier is None:
        _refuse_advisory(thread, decision, now, pool.home)
    linking = [] if begun.written else _unlinked(now, pool)
    wrote = _wrote(now, linking, pool.home) + (f", decided at {at}" if decided else "")
    ledger = Ledger(hub, record)
    events = [] if begun.noted else [event_line(Event.TAKEN, now, f"{BY_APP} ({wrote})")]
    left = [p for p in record.proposals if p.id != pid]
    for text in (comment, None if earlier else decision, ledger.told(events, terms.now), ledger.listing(left)):
        if text is not None:
            hub.vet(text)
    dry = dry_run or stage is Autonomy.OBSERVE
    home = pool.home
    shown = target.shown(home)
    with Writes() as writes:
        steps = Steps(dry, writes)
        if not begun.written:
            _write(now, linking, hub, steps, home)
        if events:
            ledger.add(steps, record.number, events, terms.now)
        if not _posted(thread, comment):
            steps.take(f"comment: {shown}: {_headline(comment)}", lambda: hub.comment(target, comment))
        if decision is not None:
            _decide(steps, hub, thread, decision, earlier, f"{shown}: decided zone={zone}")
        ledger.list(steps, left)
    result = PoolTaken(
        NAME,
        item=target,
        proposal=now.record(home, "taken"),
        record=record.number,
        level=stage.value,
        zone=zone.value,
        zone_level=at.value,
        dry_run=dry,
        resumed=begun.written,
        writes=tuple(steps.lines),
    )
    return Effect(result, writes.done)


# -- the rules -------------------------------------------------------------------------------------


def _moved(found: Proposal, now: Proposal | None, begun: Begun, record: PoolRecord, pool: Pool) -> list[Refusal | None]:
    """What changed since the proposal was recorded"""
    home, pid, root = pool.home, found.id, found.items[0]
    others = [r for r in found.items if r.repo != home]
    gone = [r for r in found.items if r not in pool.items]
    whole = found.kind is ProposalKind.CLUSTER and not gone and not others
    cycle = [m for m in found.items[1:] if m in waits_on(pool, root)] if whole and not begun.written else []
    there = whole and not begun.written and not begun.undone and linked(pool, root, found.items[1:])
    joined = (
        found.kind is ProposalKind.DUPLICATE
        and not gone
        and not others
        and found.items[1] in joins(pool, record.bot).get(root, set())
    )
    declined = begun.undone or (not begun.written and now is not None and record.declined(now))
    looped = f"{root.shown(home)} now waits on {', '.join(m.shown(home) for m in cycle)}: linking would cycle"
    tied = f"{root.shown(home)} and {found.items[-1].shown(home)} were linked since {pid} was proposed"
    why = "what the App wrote for it was undone" if begun.undone else "its evidence is unchanged"
    return [
        Refusal(Code.OTHER_REPO, f"{pid} names {', '.join(map(str, others))}, another repository's", rule="S-145-10")
        if others
        else None,
        Refusal(Code.PROPOSAL_STALE, f"{', '.join(r.shown(home) for r in gone)} closed since {pid} was proposed")
        if gone and not others and not begun.written
        else None,
        Refusal(Code.PROPOSAL_STALE, f"every member of {pid} already waits on its root") if there else None,
        Refusal(Code.PROPOSAL_STALE, f"{tied}, so neither is a copy to close") if joined else None,
        Refusal(Code.LINK_CYCLE, looped) if cycle else None,
        Refusal(
            Code.PROPOSAL_DECLINED,
            f"the maintainer declined {pid} and {why}",
            next=Next.MAINTAINER,
            rule="S-145-10",
        )
        if declined
        else None,
    ]


def _unheld(
    found: Proposal, begun: Begun, record: PoolRecord, pool: Pool, terms: Terms, reads: PoolReads
) -> Refusal | None:
    """S-165-10: a held-stale proposal's issue that no longer reads held and stale: accepted work
    freed it (which may move no updatedAt), or it was updated, by the maintainer's acceptance too"""
    ref = found.items[0]
    if found.kind is not ProposalKind.HELD_STALE or begun.written or ref not in pool.items or ref.repo != pool.home:
        return None
    if any(terms.now - h.updated >= STALE for h in held(reads, pool, terms, record.bot, (ref,))):
        return None
    return Refusal(
        Code.PROPOSAL_STALE,
        f"{ref.shown(pool.home)} is no longer held, or was updated in the last {STALE_DAYS} days, since {found.id}"
        " was proposed",
        rule="S-165-10",
    )


def _levels(pid: ProposalId, kind: ProposalKind, stage: Autonomy, zone: Zone, at: Level) -> list[Refusal | None]:
    """What the config leaves to the maintainer"""
    proposes = f"[autonomy] triage is {stage} here, so the App only proposes; the maintainer takes {pid} by hand"
    by_hand = f"[decisions] {zone} is {at}, so the maintainer takes {pid} by hand"
    asks = at is Level.NEVER or (kind is ProposalKind.CLUSTER and at is Level.ASK)
    return [
        Refusal(Code.LEVEL_PROPOSES, proposes, next=Next.MAINTAINER) if stage is Autonomy.PROPOSE else None,
        Refusal(Code.LEVEL_PROPOSES, by_hand, next=Next.MAINTAINER) if asks else None,
    ]


def _refuse_advisory(thread: Thread, decision: str, p: Proposal, home: str) -> None:
    texts = (thread.opened.body, *(post.body for post in thread.posts), decision)
    named = next((m[0] for m in map(ADVISORY.search, texts) if m is not None), None)
    if named is not None:
        raise refuse(
            Code.LEVEL_PROPOSES,
            f"{p.items[0].shown(home)} names {named}, and a decision on a known vulnerability is asked whatever its "
            f"zone's level (D-104), so the maintainer takes {p.id} by hand",
            next=Next.MAINTAINER,
        )


def maintainer_fix(p: Proposal, terms: Terms, pool: Pool) -> str | None:
    """S-145-8: the spec 108 command that takes a maintainer's move, None when it is by hand"""
    by = terms.maintainer or "<login>"
    if p.kind is ProposalKind.FOCUS:
        return f"{cli_command()} project focus {p.items[0].number} --by {by}"
    if p.kind is ProposalKind.NO_GOAL:
        head = project_head(pool, p.items[0]) if p.items and p.items[0] in pool.items else None
        return None if head is None else f"{cli_command()} project hold {head.number} --by {by}"
    return None


# -- the writes ------------------------------------------------------------------------------------


def _unlinked(p: Proposal, pool: Pool) -> list[ItemRef]:
    """A cluster's members that don't wait on its root yet"""
    if p.kind is not ProposalKind.CLUSTER:
        return []
    return [m for m in p.items[1:] if p.items[0] not in pool.items[m].blockers]


def _write(p: Proposal, linking: Sequence[ItemRef], hub: PoolHub, steps: Steps, home: str) -> None:
    """The links, or the close"""
    first = p.items[0]
    if p.kind is ProposalKind.CLUSTER:
        for member in linking:
            steps.lines.append(f"link: {member.shown(home)} --blocked-by {first.shown(home)}")
            if not steps.dry:
                _link(hub, steps.writes, _own(hub, member), _own(hub, first))
        return
    how = "a duplicate" if p.kind is ProposalKind.DUPLICATE else "not planned"
    line = f"close: {first.shown(home)} as {how}"
    steps.take(line, lambda: hub.close_issue(_own(hub, first), CLOSES[p.kind]))


def _link(hub: PoolHub, writes: Writes, member: ItemRef, root: ItemRef) -> None:
    """A member's blocked-by relation, as `shipmill link --no-text` writes it: the pool reads relations alone, so
    no text stands in for one. A link refused is `LINK_REFUSED` with its reasons, and `FAILED` once another landed
    (S-145-10)"""
    try:
        within(writes, lambda: link(hub, Link(command=NAME, item=member, other=root, relation_only=True)).done)
    except Partial:
        raise
    except Refused as refused:
        said = f"{member} --blocked-by {root}: {refused}"
        if writes.done.wrote:
            raise ShipmillError(said) from None
        raise refuse(Code.LINK_REFUSED, said, rule="S-145-10") from None


def _decide(steps: Steps, hub: PoolHub, thread: Thread, decision: str, posted: Post | None, line: str) -> None:
    """The decided comment, unless an earlier run posted it, and its label, as `decision decide` writes them"""
    adds = DECIDED not in thread.labels
    if adds and not hub.has_label(DECIDED):
        steps.lines.append(f"label: create `{DECIDED}`")
    if posted is None:
        steps.lines.append(f"comment: {line}")
    if adds:
        steps.lines.append(f"label: {line.partition(':')[0]} add `{DECIDED}`")
    if not steps.dry:
        within(steps.writes, lambda: write(hub, hub, thread, decision, posted, DECIDED)[1])


def _posted(thread: Thread, text: str) -> bool:
    """Whether an earlier run posted the comment"""
    ours = (post.body for post in thread.posts if same_login(post.author.login, thread.viewer))
    return any(unmarked(body).rstrip() == text.rstrip() for body in ours)


def _decided(thread: Thread, p: Proposal) -> Post | None:
    """The proposal's decided comment as an earlier run posted it, whose veto window stands"""
    ours = (post for post in thread.posts if same_login(post.author.login, thread.viewer))
    return next((post for post in ours if question_family.is_decided(post.body) and f"({p.id})" in post.body), None)


# -- the texts -------------------------------------------------------------------------------------


def _headline(text: str) -> str:
    """A comment's first line under its marker"""
    lines = text.splitlines()
    return lines[max((at + 1 for at, line in enumerate(lines) if line.startswith("<!--")), default=0)]


def _wrote(p: Proposal, linking: Sequence[ItemRef], home: str) -> str:
    """What the take did, as the record's event says it; linking is empty when an earlier run linked all"""
    first = p.items[0].shown(home)
    if p.kind is ProposalKind.CLUSTER:
        return f"linked {', '.join(m.shown(home) for m in linking or p.items[1:])} to {first}"
    if p.kind is ProposalKind.DUPLICATE:
        return f"closed {first} as a duplicate of {p.items[1].shown(home)}"
    return f"closed {first} as not planned"


def said_of(p: Proposal, home: str) -> str:
    """The comment a take leaves on the root or on the closed issue"""
    if p.kind is ProposalKind.DUPLICATE:
        return verdict_comment(p, home)
    e = p.evidence
    if p.kind is ProposalKind.CLUSTER:
        return (
            f"Pool review {p.id}: {', '.join(m.shown(home) for m in p.items[1:])} wait on this issue as their root "
            f"cause, each now blocked by it.\n\nCase: {quoted(e['case'])}\n"
        )
    return (
        f"Pool review {p.id}: closed as not planned. This issue is self-found, held until the maintainer accepts "
        f"it (spec 165), and was not updated for {e['days']} days.\n\n"
        "Reopen it to keep it: the pool review then records the close as undone, and the issue stays held until "
        "the maintainer accepts it with `decision note <n> --by <login> --accept`.\n"
    )


def verdict_comment(p: Proposal, home: str) -> str:
    """S-145-9: the duplicate's triage verdict: its `verdict` pair (spec 160), then for people
    `Triage: **duplicate** of #<n>.`, the id and evidence"""
    e = p.evidence
    lines = [
        verdicts.pair(home, "duplicate"),
        f"Triage: **duplicate** of {p.items[1].shown(home)}.",
        "",
        f"Pool review {p.id}: {e['shared']} eight-word phrases these two issues share and no other open item holds, "
        f'such as "{e["phrase"]}".',
    ]
    if e.get("cites"):
        lines += ["", f"The line that names the other: {quoted(e['cites'])}"]
    return "\n".join(lines) + "\n"


def decided_comment(p: Proposal, terms: Terms, zone: Zone) -> str:
    """D-184: the decided comment a close carries at notify and at ask, and a cluster's links at notify"""
    until = terms.now.astimezone(dt.UTC) + dt.timedelta(hours=int(terms.decisions.veto_hours))
    home, e = p.items[0].repo, p.evidence
    if p.kind is ProposalKind.CLUSTER:
        did = f"linked {', '.join(e['members'])} to {e['root']} as their root cause"
        why = f"the session's case, {quoted(e['case'])} (S-145-4)"
        instead = "leave the members unlinked, so each is worked as its own cause"
    elif p.kind is ProposalKind.HELD_STALE:
        did = f"closed {p.items[0].shown(home)} as not planned"
        why = (
            f"it is self-found, held until the maintainer accepts it, and was not updated for {e['days']} days"
            " (S-165-10, D-184); reopen it to keep it"
        )
        instead = "keep it open and held, so the held pool grows with no end"
    else:
        did = f"closed {p.items[0].shown(home)} as a duplicate of {p.items[1].shown(home)}"
        why = f"the two share {e['shared']} eight-word phrases no other open item holds (S-145-9, D-184)"
        instead = "keep both open, so the same report is worked twice"
    return decided_body(str(zone), until, terms.maintainer, f"{did} ({p.id})", why, instead)
