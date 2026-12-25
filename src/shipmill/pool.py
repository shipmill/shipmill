"""Spec 145: a pool review reads one repository's open issues and pull requests, or a product's
from its home, and proposes: duplicates among the issues, root-cause clusters a session judged
from the review's seeds, focus moves, and the pool against the direction (work serving no open
goal, open goals no work serves). It never decides a move that is the maintainer's.

Its record lives on the forge (N-2): one issue per repository, labelled `shipmill-pool-review`,
whose body holds the open proposals and whose run comments hold the history a later run reads.
What it writes as the App it writes through operations shaped as spec 143 says: every rule is
checked before any write, and a refusal names each rule that failed with its stable `Code`.

What a review finds, its record's text and what a run settles are the domain's (`domain.items`
`pool_findings`, `pool_held`, `pool_record` and `pool_settle`, spec 171), read by `forge.pool_reads`;
this module holds the settings, the writes and the operations.

Every GitHub read is one GraphQL call through `shipmill gh`'s path, given here as a `GraphQL`
callable, and every write goes through a `Hub`, so tests pass fakes."""

import datetime as dt
import json
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from shipmill import cli_command, link
from shipmill.app_gh import ADVISORY
from shipmill.asking import decided_body
from shipmill.domain.items import item_rules, pool_held
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import HOLD, Labels
from shipmill.domain.items.label_registry import DECIDED, POOL_REVIEW, look
from shipmill.domain.items.listing import Listed, Listing
from shipmill.domain.items.pool_findings import PlanServes, PoolDirection, cluster, find
from shipmill.domain.items.pool_held import STALE, STALE_DAYS, Held, held_stale
from shipmill.domain.items.pool_item import Pool, PoolItem, linked, project_head, waits_on
from shipmill.domain.items.pool_proposal import (
    MAINTAINER_KINDS,
    Proposal,
    ProposalId,
    ProposalKind,
    is_proposal_id,
    ranked,
    ref_of,
)
from shipmill.domain.items.pool_record import (
    BY_APP,
    OPEN_CAP,
    TITLE,
    Event,
    PoolRecord,
    body,
    event_line,
    line_text,
    run_comment,
)
from shipmill.domain.items.pool_settle import crossed, current, digest_of_open, held_listed, settle, unchanged
from shipmill.domain.items.pool_text import quoted
from shipmill.domain.marks import agent_marker, verdicts
from shipmill.domain.reference import ItemRef
from shipmill.errors import ReleaseError
from shipmill.forge import item_list
from shipmill.forge.item_list import GraphQL
from shipmill.forge.pool_reads import Meter, read_full, read_record, self_found_facts
from shipmill.link import ChainsRunner
from shipmill.operations import Code, Next, Refusal, collect, failure, refuse
from shipmill.policy import role_table
from shipmill.policy.agents import MAINTAINER
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy, Hold, Stage, StageKind
from shipmill.policy.decide import DecisionPolicy, Level, Zone
from shipmill.state import triage

_REF = re.compile(r"(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(?P<number>[1-9][0-9]*)")

type Reader = Callable[[str], GraphQL]  # a repository's GraphQL: the home's as the App, another's with the read token


# -- writes, through `shipmill gh`'s path ---------------------------------------------------------


class LinkRefused(ReleaseError):
    """chains.py link refused a link, with its message"""


class Hub(Protocol):
    """The record's and the takes' writes, each one `shipmill gh`'s; rest_calls counts the REST
    calls they made"""

    rest_calls: int

    def open_issue(self, title: str, text: str, label: str) -> int:
        """Open an issue labelled label; its number"""
        ...

    def edit_body(self, number: int, text: str) -> None: ...

    def comment(self, number: int, text: str) -> str:
        """Post a comment; its URL"""
        ...

    def edit_comment(self, comment_id: str, text: str) -> None: ...

    def close_duplicate(self, number: int) -> None:
        """Close the issue with GitHub's `duplicate` state reason"""
        ...

    def close_not_planned(self, number: int) -> None:
        """Close the issue with GitHub's `not_planned` state reason (spec 165, held-stale)"""
        ...

    def add_label(self, number: int, label: str) -> None: ...

    def repo_labels(self) -> frozenset[str]: ...

    def create_label(self, name: str, color: str, description: str) -> None: ...

    def thread(self, number: int) -> str:
        """An item's body and every comment of it, the text `shipmill gh` reads before a decided
        comment posts (D-104)"""
        ...

    def link(self, member: ItemRef, root: ItemRef) -> None:
        """member's blocked-by link to root, through `shipmill link`'s path; LinkRefused when
        chains.py refuses it"""
        ...


def chains_link(runner: ChainsRunner, root_dir: Path, member: ItemRef, root: ItemRef) -> None:
    """S-145-4: member's blocked-by link to root through chains.py link, run from the checkout as
    `shipmill link` runs it (spec 041, spec 126); LinkRefused with its message when it refuses"""
    request = link.LinkRequest(False, member, root, False)
    proc = runner(request.command(sys.executable, link.chains_script()), root_dir)
    if proc.returncode != 0:
        said = (proc.stderr.strip() or proc.stdout.strip() or f"chains.py link exited {proc.returncode}").splitlines()
        raise LinkRefused(f"{member} --blocked-by {root}: {said[-1]}")


# -- the operations (spec 143's shape) ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Settings:
    """What a pool command reads besides GitHub: the home repository, the policy's autonomy and
    decision levels, `[agents] projects`, the maintainer a decided comment names, the direction
    on the default branch, the plan reader, the moment, and with --product the other repos"""

    repo: str
    autonomy: AutonomyPolicy
    decisions: DecisionPolicy
    slots: int | None
    maintainer: str | None
    direction: PoolDirection | None
    plan_serves: PlanServes
    now: dt.datetime
    product: tuple[str, ...] = ()
    # spec 165: [agents] self_found_held_since (None: no held pool), every login the maintainer
    # role resolves (whose `+1` accepts a self-found issue), and the reader of accepted work
    self_found_since: dt.date | None = None
    maintainers: tuple[str, ...] = ()
    work: Callable[[], item_rules.WorkReads] = triage.LiveWork

    @property
    def home(self) -> str:
        return self.repo.lower()


# -- the held pool (spec 165) ---------------------------------------------------------------------


def held(
    pool: Pool, settings: Settings, bot: str, graphql: GraphQL, only: Iterable[ItemRef] | None = None
) -> list[Held]:
    """S-165-9: the home's held issues, their acceptance read for the candidates alone; with ``only``,
    of those issues (a take's check)"""
    found = pool_held.candidates(pool, bot, settings.self_found_since, only)
    if not found:
        return []
    roles = role_table.table([(MAINTAINER, settings.maintainers)]) if settings.maintainers else None
    setup = item_rules.Setup(bot_login=bot, roles=roles, self_found_since=settings.self_found_since)
    facts = self_found_facts(graphql, settings.repo, found, bot)
    return pool_held.held(found, facts, pool, setup, settings.work(), settings.now)


def level(settings: Settings, listing: Listing) -> Autonomy:
    """The triage stage's effective level: an open shipmill-hold issue turns act into propose"""
    held = tuple(f"#{i.number} {i.title}" for i in listing.items.values() if i.kind is Kind.ISSUE and HOLD in i.labels)
    return settings.autonomy.effective(Stage(StageKind.TRIAGE), Hold(held))


def _pool(settings: Settings, meters: Mapping[str, Meter], record: PoolRecord) -> Pool:
    items: dict[ItemRef, PoolItem] = {}
    partial = False
    for repo, meter in meters.items():
        found, cut = read_full(repo, meter)
        partial = partial or cut
        items |= {i.ref: i for i in found if not (i.ref.repo == settings.home and i.ref.number == record.number)}
    return Pool(settings.home, items, partial)


@dataclass(slots=True)
class Writer:
    """The record's writes for one command: what it would write, and, unless dry, the writes"""

    hub: Hub
    repo: str
    dry: bool
    lines: list[str] = field(default_factory=list)

    def steps(self, steps: Sequence[tuple[str | None, Callable[[], object]]]) -> None:
        """Each write in order, its line kept even when dry; a step with no line is the record's,
        which keeps its own lines and runs dry too. A refused first link is LINK_REFUSED; a write
        that fails after others landed is FAILED, its message naming what is already written, so
        the caller knows what stands half done"""
        done: list[str] = []
        for line, do in steps:
            if line is not None:
                self.lines.append(line)
            if self.dry and line is not None:
                continue
            try:
                do()
            except ReleaseError as exc:
                if done:
                    raise refuse(Code.FAILED, f"{exc}; already written: {'; '.join(done)}") from None
                if isinstance(exc, LinkRefused):
                    raise refuse(Code.LINK_REFUSED, str(exc), rule="S-145-10") from None
                raise
            done.append("the record's taken event" if line is None else line)

    def ensure_label(self) -> None:
        if POOL_REVIEW in Labels.of(self.hub.repo_labels()):
            return
        self.lines.append(f"label: create `{POOL_REVIEW}`")
        if not self.dry:
            self.hub.create_label(POOL_REVIEW, *look(POOL_REVIEW))

    def record(self, record: PoolRecord, proposals: Sequence[Proposal]) -> int | None:
        """Open the record with these proposals, or rewrite its body; its number (None on a dry
        run that would open it)"""
        if record.number is None:
            if self.dry:
                self.lines.append(f"open: `{TITLE}`, labelled `{POOL_REVIEW}`, with {len(proposals)} open proposals")
                return None
            self.ensure_label()
            number = self.hub.open_issue(TITLE, body(None, proposals, cli_command()), POOL_REVIEW)
            self.hub.edit_body(number, body(number, proposals, cli_command()))
            return number
        self.lines.append(f"body: #{record.number} lists {len(proposals)} open proposals")
        if not self.dry:
            self.hub.edit_body(record.number, body(record.number, proposals, cli_command()))
        return record.number

    def run(self, number: int | None, text: str) -> None:
        self.lines.append(f"comment: {text.splitlines()[0]}")
        if not self.dry and number is not None:
            self.hub.comment(number, text)

    def add_to_run(
        self,
        record: PoolRecord,
        number: int | None,
        extra: Sequence[str],
        at: dt.datetime,
        digests: tuple[str, str | None],
    ) -> None:
        """S-145-11: `pool propose` and `pool take` add to the run comment of the run they follow,
        by editing it; with no run yet, they post the first"""
        if not record.runs:
            self.run(number, run_comment(at, digests[0], digests[1], len(record.proposals), extra))
            return
        last = record.runs[-1]
        text = agent_marker.unmarked(last.body).rstrip("\n")
        text = text.replace("\nNothing proposed, taken, declined, or lapsed.", "")
        self.lines.append(f"edit: run comment {last.id}: {len(extra)} lines")
        if not self.dry:
            self.hub.edit_comment(last.id, text + "\n" + "\n".join(extra) + "\n")


def _result(settings: Settings, proposals: Sequence[Proposal], **more: Any) -> dict[str, Any]:
    return {"proposals": [p.record(settings.home, "open") for p in proposals], **more}


def _spend(meters: Iterable[Meter], hub: Hub, start: int) -> dict[str, int]:
    found = list(meters)
    return {
        "graphql_points": sum(m.points for m in found),
        "graphql_calls": sum(m.calls for m in found),
        "rest_calls": hub.rest_calls - start,
    }


def review(settings: Settings, reader: Reader, hub: Hub, dry_run: bool) -> dict[str, Any]:
    """`pool review`: reads the record and the list query first, and when nothing changed since
    the newest run, and no held issue its run comment lists crossed STALE_DAYS since (S-165-13),
    prints the open proposals as they stand and writes nothing (S-145-13); else one full read, the
    proposals, the held pool and its held-stale proposals (S-165-9), what became of the earlier
    ones, and under propose or act the record's body and one run comment (S-145-11)"""
    start = hub.rest_calls
    repos = (settings.repo, *settings.product)
    meters = {repo: Meter(reader(repo)) for repo in repos}
    record = read_record(settings.repo, meters[settings.repo])
    listings = {repo: item_list.read(repo, meters[repo], record.bot) for repo in repos}
    digests = (
        digest_of_open(listings, record.number, settings.home),
        settings.direction.digest if settings.direction else None,
    )
    stage = level(settings, listings[settings.repo])
    common = {"record": record.number, "level": stage.value, "dry_run": dry_run or stage is Autonomy.OBSERVE}
    home = listings[settings.repo]
    if (
        unchanged(record, listings, *digests, settings.home)
        and crossed(record, home, settings.now, settings.self_found_since) == []
    ):
        return _result(
            settings,
            record.proposals,
            events=[],
            references=[],
            near=[],
            items=[],
            held=held_listed(record, home, settings.home, settings.now),
            unchanged=True,
            partial=False,
            spend=_spend(meters.values(), hub, start),
            writes=[],
            **common,
        )
    pool = _pool(settings, meters, record)
    findings = find(pool, record.bot, settings.direction, settings.slots, settings.plan_serves)
    found = held(pool, settings, record.bot, meters[settings.repo])
    proposals = ranked([*findings.proposals, *held_stale(found, settings.home, settings.now)])
    settled = settle(record, pool, proposals)
    writer = Writer(hub, settings.repo, bool(common["dry_run"]))
    number = writer.record(record, settled.open)
    listed = None if settings.self_found_since is None else found
    writer.run(number, run_comment(settings.now, *digests, len(settled.open), settled.lines, listed))
    return _result(
        settings,
        settled.open,
        events=[line_text(x) for x in settled.lines],
        references=findings.references,
        near=findings.near,
        items=findings.items,
        held=[h.shown(settings.home, settings.now) for h in found],
        unchanged=False,
        partial=pool.partial,
        spend=_spend(meters.values(), hub, start),
        writes=writer.lines,
        **(common | {"record": number}),
    )


def parse_item(text: str, home: str) -> ItemRef | None:
    """`N`, `#N`, or `owner/name#N`; None for anything else"""
    given = text.strip()
    if re.fullmatch(r"#?[1-9][0-9]*", given):
        return ref_of(home, int(given.lstrip("#")))
    found = _REF.fullmatch(given)
    return None if found is None else ref_of(found["repo"], int(found["number"]))


def propose_cluster(
    settings: Settings, reader: Reader, hub: Hub, root_text: str, member_texts: Sequence[str], case: str, dry_run: bool
) -> dict[str, Any]:
    """`pool propose cluster`: records the cluster a session judged, with its case, after every
    rule (S-145-5) holds, in the record's body and the run comment"""
    home = settings.home
    root, members = parse_item(root_text, home), [parse_item(m, home) for m in member_texts]
    bad = [t for t, r in zip((root_text, *member_texts), (root, *members), strict=True) if r is None]
    text = case.strip()
    argued = [
        Refusal(Code.BAD_ARGUMENTS, f"{', '.join(bad)} is no item: write N, #N, or owner/name#N", rule="S-145-5")
        if bad
        else None,
        Refusal(
            Code.BAD_ARGUMENTS,
            "--case is empty or on several lines; give the session's case on one line",
            rule="S-145-5",
        )
        if len(text.splitlines()) != 1  # empty, or any break str.splitlines reads, as the record's reader splits
        else None,
    ]
    collect(*argued)
    assert root is not None
    named = [m for m in members if m is not None]
    collect(
        Refusal(Code.BAD_ARGUMENTS, "a cluster's root is never one of its members", rule="S-145-5")
        if root in named
        else None,
        Refusal(Code.BAD_ARGUMENTS, "a member is named twice", rule="S-145-5")
        if len(set(named)) != len(named)
        else None,
    )
    meter = Meter(reader(settings.repo))
    record = read_record(settings.repo, meter)
    pool = _pool(settings, {settings.repo: meter}, record)
    stage = level(settings, Listing({r.number: _listed(i) for r, i in pool.items.items() if r.repo == home}))
    others = [r for r in (root, *named) if r.repo != home]
    closed = [r for r in (root, *named) if r.repo == home and not pool.open_issue(r)]
    cycle = [m for m in named if m in waits_on(pool, root) or m == root]
    proposal = cluster(pool, root, named, text)
    until = record.declines.get(proposal.id)
    collect(
        Refusal(
            Code.OTHER_REPO,
            f"{', '.join(map(str, others))} is in another repository; a review writes only in {settings.repo}",
            next=Next.YOU,
        )
        if others
        else None,
        Refusal(Code.NOT_OPEN, f"{', '.join(r.shown(home) for r in closed)} is no open issue") if closed else None,
        Refusal(Code.ALREADY_LINKED, f"every member already waits on {root.shown(home)}")
        if not closed and not others and linked(pool, root, named)
        else None,
        Refusal(
            Code.LINK_CYCLE,
            f"{root.shown(home)} already waits on {', '.join(m.shown(home) for m in cycle)}: linking would cycle",
        )
        if cycle
        else None,
        Refusal(
            Code.PROPOSAL_DECLINED,
            f"{proposal.id} was declined"
            + (f" while its fingerprint is {until}" if until is not None else " until the maintainer says otherwise"),
            next=Next.MAINTAINER,
        )
        if record.declined(proposal)
        else None,
    )
    writer = Writer(hub, settings.repo, dry_run or stage is Autonomy.OBSERVE)
    kept = ranked(p for p in record.proposals if p.id != proposal.id)
    dropped = kept[OPEN_CAP - 1 :]  # the judged cluster is recorded; the lowest-ranked kept one lapses
    proposals = ranked([*kept[: OPEN_CAP - 1], proposal])
    number = writer.record(record, proposals)
    digests = (record.runs[-1].open_digest or "0" * 8, record.runs[-1].direction) if record.runs else ("0" * 8, None)
    events = [event_line(Event.PROPOSED, proposal), *(event_line(Event.LAPSED, p) for p in dropped)]
    writer.add_to_run(record, number, events, settings.now, digests)
    return {
        "proposal": proposal.record(home, "open"),
        "record": number,
        "level": stage.value,
        "dry_run": writer.dry,
        "writes": writer.lines,
    }


def _listed(item: PoolItem) -> Listed:
    return Listed(item.ref.number, item.kind, item.title, item.updated, item.labels)


def maintainer_fix(p: Proposal, settings: Settings, pool: Pool) -> str | None:
    """S-145-8: the spec 108 command that takes a maintainer's move, None when it is by hand"""
    by = settings.maintainer or "<login>"
    if p.kind is ProposalKind.FOCUS:
        return f"{cli_command()} project focus {p.items[0].number} --by {by}"
    if p.kind is ProposalKind.NO_GOAL:
        head = project_head(pool, p.items[0]) if p.items and p.items[0] in pool.items else None
        return None if head is None else f"{cli_command()} project hold {head.number} --by {by}"
    return None


def take(settings: Settings, reader: Reader, hub: Hub, pid_text: str, dry_run: bool) -> dict[str, Any]:
    """`pool take`: checks every rule before any write (S-145-8 to S-145-10), then writes a
    cluster's links and its root's comment, a duplicate's close, or a held-stale issue's close as
    not planned (S-165-10), and the record"""
    if not is_proposal_id(pid_text):
        raise refuse(Code.BAD_ARGUMENTS, f"{pid_text!r} is no proposal id: P- and eight hex digits", rule="S-145-10")
    pid = ProposalId(pid_text)
    home = settings.home
    meter = Meter(reader(settings.repo))
    record = read_record(settings.repo, meter)
    found = record.opened(pid)
    if found is None:
        raise refuse(
            Code.PROPOSAL_UNKNOWN,
            f"{pid} is no open proposal of the record",
            f"{cli_command()} pool review --json",
        )
    pool = _pool(settings, {settings.repo: meter}, record)
    if found.kind in MAINTAINER_KINDS:
        raise refuse(
            Code.MAINTAINER_MOVE,
            f"{pid} is a {found.kind} proposal: a focus, hold or close is the maintainer's move (spec 108)",
            maintainer_fix(found, settings, pool),
            Next.MAINTAINER,
        )
    stage = level(settings, Listing({r.number: _listed(i) for r, i in pool.items.items() if r.repo == home}))
    zone = Zone.IMPLEMENTATION if found.kind is ProposalKind.CLUSTER else Zone.TRIAGE_VERDICT
    at = settings.decisions.level(zone)
    others = [r for r in found.items if r.repo != home]
    gone = [r for r in found.items if r not in pool.items]
    now = current(found, pool)
    done = now is not None and found.kind is ProposalKind.CLUSTER and linked(pool, found.items[0], found.items[1:])
    root = found.items[0]
    cycle = (
        [m for m in found.items[1:] if m in waits_on(pool, root)]
        if found.kind is ProposalKind.CLUSTER and not gone
        else []
    )
    stale_take = found.kind is ProposalKind.HELD_STALE and not gone and not others
    unheld = stale_take and _unheld(pool, settings, record.bot, meter, root)
    collect(
        Refusal(Code.OTHER_REPO, f"{pid} names {', '.join(map(str, others))}, another repository's", rule="S-145-10")
        if others
        else None,
        Refusal(Code.PROPOSAL_STALE, f"{', '.join(r.shown(home) for r in gone)} closed since {pid} was proposed")
        if gone and not others
        else None,
        Refusal(Code.PROPOSAL_STALE, f"every member of {pid} already waits on its root") if done else None,
        Refusal(
            Code.PROPOSAL_STALE,
            f"{root.shown(home)} is no longer held, or was updated in the last {STALE_DAYS} days, since {pid} was"
            " proposed",
            rule="S-165-10",
        )
        if unheld
        else None,
        Refusal(
            Code.LINK_CYCLE,
            f"{root.shown(home)} now waits on {', '.join(m.shown(home) for m in cycle)}: linking would cycle",
        )
        if cycle
        else None,
        Refusal(
            Code.PROPOSAL_DECLINED,
            f"the maintainer declined {pid} and its evidence is unchanged",
            next=Next.MAINTAINER,
            rule="S-145-10",
        )
        if now is not None and record.declined(now)
        else None,
        Refusal(
            Code.LEVEL_PROPOSES,
            f"[autonomy] triage is {stage} here, so the App only proposes; the maintainer takes {pid} by hand",
            next=Next.MAINTAINER,
        )
        if stage is Autonomy.PROPOSE
        else None,
        Refusal(
            Code.LEVEL_PROPOSES,
            f"[decisions] {zone} is {at}, so the maintainer takes {pid} by hand",
            next=Next.MAINTAINER,
        )
        if at is Level.NEVER or (found.kind is ProposalKind.CLUSTER and at is Level.ASK)
        else None,
    )
    assert now is not None
    decided = at in DECIDED_AT[now.kind]
    target = now.items[0]  # the duplicate closed, or the cluster's root
    named = _advisory(hub.thread(target.number), decided_comment(now, settings, zone)) if decided else None
    if named is not None:
        raise refuse(
            Code.LEVEL_PROPOSES,
            f"{target.shown(home)} names {named}, and a decision on a known vulnerability is asked whatever its "
            f"zone's level (D-104), so the maintainer takes {pid} by hand",
            next=Next.MAINTAINER,
        )
    writer = Writer(hub, settings.repo, dry_run or stage is Autonomy.OBSERVE)
    proposals = [p for p in record.proposals if p.id != pid]
    digests = (record.runs[-1].open_digest or "0" * 8, record.runs[-1].direction) if record.runs else ("0" * 8, None)
    numbers: list[int | None] = []

    def recorded(wrote: str) -> Callable[[], object]:
        """The record's write of the take, right after the write that makes it one, so a later
        failure still finds the take recorded and a reopen reads as undone"""

        def do() -> None:
            number = writer.record(record, proposals)
            event = event_line(Event.TAKEN, now, f"{BY_APP} ({wrote})")
            writer.add_to_run(record, number, [event], settings.now, digests)
            numbers.append(number)

        return do

    if now.kind is ProposalKind.CLUSTER:
        _take_cluster(now, pool, writer, settings, decided, recorded)
    elif now.kind is ProposalKind.HELD_STALE:
        _take_held_stale(now, settings, decided, writer, recorded)
    else:
        _take_duplicate(now, settings, decided, writer, recorded)
    return {
        "proposal": now.record(home, "taken"),
        "record": numbers[0] if numbers else record.number,
        "level": stage.value,
        "zone": {"zone": zone.value, "level": at.value},
        "dry_run": writer.dry,
        "writes": writer.lines,
    }


def _take_cluster(
    p: Proposal,
    pool: Pool,
    writer: Writer,
    settings: Settings,
    decided: bool,
    recorded: Callable[[str], Callable[[], object]],
) -> None:
    """The links, then the record, then the root's comment; at notify in `implementation` the
    decided comment and the `decided` label on the root too"""
    root, members = p.items[0], p.items[1:]
    home = pool.home
    linking = [m for m in members if root not in pool.items[m].blockers]
    text = (
        f"Pool review {p.id}: {', '.join(m.shown(home) for m in members)} wait on this issue as their root cause, "
        f"each now blocked by it.\n\nCase: {quoted(p.evidence['case'])}\n"
    )
    wrote = f"linked {', '.join(m.shown(home) for m in linking)} to {root.shown(home)}"
    steps: list[tuple[str | None, Callable[[], object]]] = [
        *(
            (f"link: {m.shown(home)} --blocked-by {root.shown(home)}", lambda m=m: writer.hub.link(m, root))
            for m in linking
        ),
        (None, recorded(wrote + (", decided at notify" if decided else ""))),
        (f"comment: {root.shown(home)}: {text.splitlines()[0]}", lambda: writer.hub.comment(root.number, text)),
    ]
    if decided:
        steps += _decided_steps(p, settings, Zone.IMPLEMENTATION, root, writer)
    writer.steps(steps)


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


DECIDED_AT = {  # the levels at which a take posts the decided comment (D-184; spec 145, cluster; S-165-10)
    ProposalKind.DUPLICATE: frozenset({Level.NOTIFY, Level.ASK}),
    ProposalKind.CLUSTER: frozenset({Level.NOTIFY}),
    ProposalKind.HELD_STALE: frozenset({Level.NOTIFY, Level.ASK}),
}


def decided_comment(p: Proposal, settings: Settings, zone: Zone) -> str:
    """D-184: the decided comment a duplicate's close carries at notify and at ask, and a
    cluster's links at notify (needs-decision.md, A decided comment)"""
    until = settings.now.astimezone(dt.UTC) + dt.timedelta(hours=int(settings.decisions.veto_hours))
    home = settings.home
    e = p.evidence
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
    return decided_body(str(zone), until, settings.maintainer or None, f"{did} ({p.id})", why, instead)


def _take_duplicate(
    p: Proposal, settings: Settings, decided: bool, writer: Writer, recorded: Callable[[str], Callable[[], object]]
) -> None:
    """S-145-9, D-184: at act the close, then its verdict; at notify and at ask the decided
    comment and the `decided` label too; never a needs-decision question. The close goes first
    and the record right after it, so a failed write later leaves the duplicate closed and the
    take recorded, never a verdict on an open issue"""
    close = p.items[0]
    home = settings.home
    wrote = f"closed {close.shown(home)} as a duplicate of {p.items[1].shown(home)}"
    steps: list[tuple[str | None, Callable[[], object]]] = [
        (f"close: {close.shown(home)} as a duplicate", lambda: writer.hub.close_duplicate(close.number)),
        (None, recorded(wrote + (f", decided at {settings.decisions.level(Zone.TRIAGE_VERDICT)}" if decided else ""))),
        (
            f"comment: {close.shown(home)}: Triage: **duplicate** of {p.items[1].shown(home)}.",
            lambda: writer.hub.comment(close.number, verdict_comment(p, home)),
        ),
    ]
    if decided:
        steps += _decided_steps(p, settings, Zone.TRIAGE_VERDICT, close, writer)
    writer.steps(steps)


def _unheld(pool: Pool, settings: Settings, bot: str, graphql: GraphQL, ref: ItemRef) -> bool:
    """S-165-10: whether a held-stale proposal's issue no longer reads held and stale: the
    maintainer's `+1` (which moves no updatedAt) or accepted work freed it, or it was updated"""
    stale = [h for h in held(pool, settings, bot, graphql, (ref,)) if settings.now - h.updated >= STALE]
    return not stale


def stale_comment(p: Proposal) -> str:
    """S-165-10: the comment a held-stale close carries, naming the proposal"""
    e = p.evidence
    return (
        f"Pool review {p.id}: closed as not planned. This issue is self-found, held until the maintainer accepts "
        f"it (spec 165), and was not updated for {e['days']} days.\n\n"
        "Reopen it to keep it: the pool review then records the close as undone, and the issue stays held until "
        "the maintainer's +1 on its body.\n"
    )


def _take_held_stale(
    p: Proposal, settings: Settings, decided: bool, writer: Writer, recorded: Callable[[str], Callable[[], object]]
) -> None:
    """S-165-10, D-184: at act the close as not planned, then its comment naming the proposal; at
    notify and at ask the decided comment and the `decided` label too; never a needs-decision
    question. The close goes first and the record right after it, as a duplicate's"""
    close = p.items[0]
    home = settings.home
    wrote = f"closed {close.shown(home)} as not planned"
    steps: list[tuple[str | None, Callable[[], object]]] = [
        (f"close: {close.shown(home)} as not planned", lambda: writer.hub.close_not_planned(close.number)),
        (None, recorded(wrote + (f", decided at {settings.decisions.level(Zone.TRIAGE_VERDICT)}" if decided else ""))),
        (
            f"comment: {close.shown(home)}: Pool review {p.id}: closed as not planned.",
            lambda: writer.hub.comment(close.number, stale_comment(p)),
        ),
    ]
    if decided:
        steps += _decided_steps(p, settings, Zone.TRIAGE_VERDICT, close, writer)
    writer.steps(steps)


def _decided_steps(
    p: Proposal, settings: Settings, zone: Zone, on: ItemRef, writer: Writer
) -> list[tuple[str | None, Callable[[], object]]]:
    """The decided comment on the item and its `decided` label, the label made first if missing"""
    home = settings.home
    steps: list[tuple[str | None, Callable[[], object]]] = [
        (
            f"comment: {on.shown(home)}: decided zone={zone}",
            lambda: writer.hub.comment(on.number, decided_comment(p, settings, zone)),
        )
    ]
    if DECIDED not in Labels.of(writer.hub.repo_labels()):
        steps.append((f"label: create `{DECIDED}`", lambda: writer.hub.create_label(DECIDED, *look(DECIDED))))
    steps.append((f"label: {on.shown(home)} add `{DECIDED}`", lambda: writer.hub.add_label(on.number, DECIDED)))
    return steps


def _advisory(*texts: str) -> str | None:
    """The first CVE or GHSA id the texts name, as `shipmill gh`'s D-104 hold reads them"""
    return next((m.group(0) for m in map(ADVISORY.search, texts) if m is not None), None)


def as_json(operation: str, item: str, outcome: Mapping[str, Any] | ReleaseError) -> str:
    """The one JSON object every pool command's --json prints, in spec 143's envelope"""
    if isinstance(outcome, ReleaseError):
        refused_ = failure(outcome)
        return json.dumps(
            {"ok": False, "operation": operation, "item": item, "refusals": [r.as_dict() for r in refused_.refusals]}
        )
    return json.dumps({"ok": True, "operation": operation, "item": item, "result": dict(outcome)})
