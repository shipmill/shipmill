"""What the three pool commands share: the settings they go by, the level the App may write at, the held
pool, and the writes of the record issue (spec 145, S-145-11)"""

import datetime as dt
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from shipmill import cli_command
from shipmill.domain.items import item_rules, pool_held
from shipmill.domain.items.change import Change
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import HOLD
from shipmill.domain.items.label_registry import POOL_REVIEW
from shipmill.domain.items.listing import Listing
from shipmill.domain.items.pool_findings import PoolDirection
from shipmill.domain.items.pool_held import Held
from shipmill.domain.items.pool_hub import PoolHub, PoolReads
from shipmill.domain.items.pool_item import Pool
from shipmill.domain.items.pool_proposal import Proposal
from shipmill.domain.items.pool_record import TITLE, PoolRecord, body, run_comment
from shipmill.domain.marks import agent_marker
from shipmill.domain.reference import ItemRef
from shipmill.ops.done import Done
from shipmill.ops.effect import Partial, Writes
from shipmill.policy import role_table
from shipmill.policy.agents import MAINTAINER
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy, Hold, Stage, StageKind
from shipmill.policy.decide import DecisionPolicy

NO_LINES = "\nNothing proposed, taken, declined, or lapsed."


@dataclass(frozen=True, slots=True, kw_only=True)
class Terms:
    """What a pool command goes by besides GitHub: the policy's levels, `[agents] projects` and
    `self_found_held_since`, every login the maintainer role resolves, the direction and the moment"""

    autonomy: AutonomyPolicy
    decisions: DecisionPolicy
    now: dt.datetime
    slots: int | None = None
    self_found_since: dt.date | None = None
    maintainers: tuple[str, ...] = ()
    direction: PoolDirection | None = None

    @property
    def maintainer(self) -> str | None:
        """The person a decided comment mentions"""
        return self.maintainers[0] if self.maintainers else None

    def _level(self, holds: Iterable[str]) -> Autonomy:
        return self.autonomy.effective(Stage(StageKind.TRIAGE), Hold(tuple(holds)))

    def listed_level(self, listing: Listing) -> Autonomy:
        """The triage stage's effective level: an open shipmill-hold issue turns act into propose"""
        found = listing.items.values()
        return self._level(f"#{i.number} {i.title}" for i in found if i.kind is Kind.ISSUE and HOLD in i.labels)

    def level(self, pool: Pool) -> Autonomy:
        """`listed_level` from the full read"""
        found = (i for i in pool.issues() if i.ref.repo == pool.home and HOLD in i.labels)
        return self._level(f"#{i.ref.number} {i.title}" for i in found)


def held(reads: PoolReads, pool: Pool, terms: Terms, bot: str, only: Iterable[ItemRef] | None = None) -> list[Held]:
    """S-165-9: the home's held issues, their acceptance read for the candidates alone; with `only`, of
    those issues (a take's check)"""
    found = pool_held.candidates(pool, bot, terms.self_found_since, only)
    if not found:
        return []
    roles = role_table.table([(MAINTAINER, terms.maintainers)]) if terms.maintainers else None
    setup = item_rules.Setup(bot_login=bot, roles=roles, self_found_since=terms.self_found_since)
    return pool_held.held(found, reads.self_found(found, bot), pool, setup, reads.work(), terms.now)


def within(writes: Writes, operate: Callable[[], Done]) -> None:
    """Another operation run as a step of this one: what it wrote is this one's too, all of it or a part"""
    try:
        done = operate()
    except Partial as partial:
        for change in partial.done.wrote:
            writes.made(change)
        touched = dict.fromkeys((*writes.done.touched, *partial.done.touched))
        raise Partial(partial, Done(touched=tuple(touched), wrote=writes.done.wrote)) from partial
    for change in done.wrote:
        writes.made(change)


@dataclass(slots=True)
class Steps:
    """A command's writes in order, each with the line that tells it; on a dry run the lines alone"""

    dry: bool
    writes: Writes
    lines: list[str] = field(default_factory=list)

    def take(self, line: str, make: Callable[[], Change]) -> None:
        self.lines.append(line)
        if not self.dry:
            self.writes.made(make())

    def label(self, hub: PoolHub, name: str) -> None:
        """The repo's label made where it is missing"""
        if hub.has_label(name):
            return
        self.lines.append(f"label: create `{name}`")
        if not self.dry:
            hub.ensure_label(name)


def digests(record: PoolRecord) -> tuple[str, str | None]:
    """The digests of the newest run, which a run comment posted beside no run takes"""
    return (record.runs[-1].open_digest or "0" * 8, record.runs[-1].direction) if record.runs else ("0" * 8, None)


@dataclass(frozen=True, slots=True)
class Ledger:
    """The record issue's writes. Each text is vetted by the caller, before its first write"""

    hub: PoolHub
    record: PoolRecord

    def ref(self, number: int) -> ItemRef:
        return ItemRef(self.hub.repo, number)

    def listing(self, proposals: Sequence[Proposal]) -> str:
        """The record's body with these proposals"""
        return body(self.record.number, proposals, cli_command())

    def list(self, steps: Steps, proposals: Sequence[Proposal]) -> int | None:
        """Open the record with these proposals, or rewrite its body; its number, None on a dry run that
        would open it"""
        number = self.record.number
        text = self.listing(proposals)
        if number is not None:
            line = f"body: #{number} lists {len(proposals)} open proposals"
            steps.take(line, lambda: self.hub.rewrite(self.ref(number), text))
            return number
        if steps.dry:
            line = f"open: `{TITLE}`, labelled `{POOL_REVIEW}`, with {len(proposals)} open proposals"
            steps.lines.append(line)
            return None
        steps.label(self.hub, POOL_REVIEW)
        opened = steps.writes.made(self.hub.create_issue(TITLE, text, (POOL_REVIEW,))).ref
        steps.writes.made(self.hub.rewrite(opened, body(opened.number, proposals, cli_command())))
        return opened.number

    def run(self, steps: Steps, number: int | None, text: str) -> None:
        """A run comment on the record, `number` None on a dry run that would open it"""
        line = f"comment: {text.splitlines()[0]}"
        if number is None:
            steps.lines.append(line)
            return
        steps.take(line, lambda: self.hub.comment(self.ref(number), text))

    def told(self, events: Sequence[str], now: dt.datetime) -> str:
        """The run comment the events go in: the newest run's with them under it, or the first run's"""
        if not self.record.runs:
            return run_comment(now, *digests(self.record), len(self.record.proposals), events)
        text = agent_marker.unmarked(self.record.runs[-1].body).rstrip("\n").replace(NO_LINES, "")
        return text + "\n" + "\n".join(events) + "\n"

    def add(self, steps: Steps, number: int | None, events: Sequence[str], now: dt.datetime) -> None:
        """S-145-11: `pool propose` and `pool take` add to the run comment of the run they follow, by
        editing it; with no run yet, they post the first"""
        text = self.told(events, now)
        if not self.record.runs or number is None:
            self.run(steps, number, text)
            return
        last = self.record.runs[-1]
        line = f"edit: run comment {last.id}: {len(events)} lines"
        steps.take(line, lambda: self.hub.edit_comment(self.ref(number), int(last.id), text))
