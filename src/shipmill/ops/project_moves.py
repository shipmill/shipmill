"""The maintainer's moves on a project's head: `project add`, `focus`, `unfocus`, `continue`, `hold`,
`resume` and `stop`, each its relay and then the label it moves"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from shipmill import cli_command
from shipmill.domain.items.intake_shown import Active, HeadShown
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label_registry import FOCUS, GOAL_PLAN, HELD, PROJECT
from shipmill.domain.items.move_hub import MoveReads
from shipmill.domain.items.thread import Thread
from shipmill.ops.effect import Effect, Recorded
from shipmill.ops.moves import Move, MoveHub, make, open_question, standing
from shipmill.ops.refusal import Code, Refusal, collect
from shipmill.ops.relay import Relay, not_maintainer, one_line

CHECK_TITLE = "Check: "  # a check issue's title (spec 042, 106)
STOP_DUE = "PROJECT_STOP_DUE"


class Verb(StrEnum):
    ADD = "add"
    FOCUS = "focus"
    UNFOCUS = "unfocus"
    CONTINUE = "continue"
    HOLD = "hold"
    RESUME = "resume"
    STOP = "stop"


ANSWERS = frozenset({Verb.CONTINUE, Verb.HOLD, Verb.STOP})
"""The moves that answer a head's idle question; the others are refused while one is open"""
ADDS = {Verb.ADD: PROJECT, Verb.FOCUS: FOCUS, Verb.HOLD: HELD}
REMOVES = {Verb.UNFOCUS: FOCUS, Verb.RESUME: HELD}
WORDS = {Verb.ADD: "project", Verb.FOCUS: "focus", Verb.UNFOCUS: "unfocus", Verb.RESUME: "resume"}
"""The `Move:` line of a move whose marker holds no answer"""


@dataclass(frozen=True, slots=True)
class Heads:
    """The checkout's heads as intake reads them, and the product's slots, None without a limit"""

    rows: Mapping[int, HeadShown] = field(default_factory=dict)
    slots: Active | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ProjectMove:
    relay: Relay
    verb: Verb
    reason: str | None = None
    note: str | None = None


def move(
    hub: MoveHub, reads: MoveReads, maintainers: frozenset[str], given: ProjectMove, heads: Callable[[str], Heads]
) -> Effect[Recorded]:
    """Make the move. `heads` is asked only for one that a head's state can refuse, and never by a run
    that finds its relay posted: that one makes the steps that are left"""
    relay, verb = given.relay, given.verb
    thread = hub.thread(relay.number)
    reason = {"reason": (given.reason or "").strip()} if verb is Verb.STOP else {}
    made = Move(
        relay=relay,
        keys={"answer": verb.value, **reason} if verb in ANSWERS else {},
        word=WORDS.get(verb),
        note=given.note,
        answers=verb in ANSWERS,
        add=ADDS.get(verb),
        remove=REMOVES.get(verb),
    )
    lines = [
        one_line(relay.command, flag, value, "S-107-3")
        for flag, value in (("reason", given.reason), ("note", given.note), ("relayed-by", relay.relayed_by))
    ]
    broken = [not_maintainer(relay.by, maintainers, "no reader counts a relay naming anyone else"), *lines]
    if verb is Verb.STOP and given.reason is None:
        broken.append(Refusal(Code.BAD_ARGUMENTS, "project stop needs --reason, which its stop record gives"))
    posted = None if any(broken) else standing(thread, made.body(thread.ref.repo))
    if posted is None:
        broken += _wrong_item(thread, given)
        if verb not in ANSWERS:
            broken.append(open_question(thread, relay, maintainers, "S-108-3"))
        if verb not in (Verb.ADD, Verb.CONTINUE, Verb.STOP) and thread.kind is Kind.ISSUE and thread.open:
            broken += _head(hub, thread, verb, heads(thread.viewer))
    elif not thread.open:
        broken += _wrong_item(thread, given)
    collect(*broken)
    return make(hub, reads, maintainers, thread, made, posted)


def _wrong_item(thread: Thread, given: ProjectMove) -> list[Refusal | None]:
    """The refusals of an item the move moves nothing on"""
    name, where = f"#{thread.ref.number}", f"project {given.verb}"
    found: list[Refusal | None] = []
    if thread.kind is Kind.PULL:
        found.append(Refusal(Code.NOT_THIS_KIND, f"{name} is a pull request; {where} moves an issue"))
    if not thread.open:
        found.append(Refusal(Code.ITEM_CLOSED, f"{name} is closed, so {where} moves nothing"))
    said = None
    if given.verb is not Verb.ADD:
        if given.verb in (Verb.CONTINUE, Verb.STOP) and PROJECT not in thread.labels:
            said = f"{name} isn't labelled `{PROJECT}`, so it is no project and no reader counts the answer"
    elif GOAL_PLAN in thread.labels:
        said = f"{name} is a goal's plan (`{GOAL_PLAN}`), which is no project head"
    elif thread.title.startswith(CHECK_TITLE):
        said = f"{name} is a check issue (its title starts `{CHECK_TITLE}`), not a head"
    elif PROJECT in thread.labels:
        said = f"{name} is labelled `{PROJECT}` already"
    return [*found, None if said is None else Refusal(Code.NOT_THIS_KIND, said)]


def _head(hub: MoveHub, thread: Thread, verb: Verb, heads: Heads) -> list[Refusal | None]:
    """The refusals of a move its head's state doesn't take"""
    number = thread.ref.number
    head = heads.rows.get(number)
    if head is None:
        return [Refusal(Code.NOT_THIS_KIND, f"#{number} is no project head as intake reads one")]
    found: list[Refusal | None] = []

    def conflict(said: str, fix: str | None = None) -> None:
        found.append(Refusal(Code.MOVE_CONFLICT, f"project #{number} {said}", fix))

    if head.state == STOP_DUE:
        conflict("has a stop pending, which a newer relay would lift")
    if verb is Verb.FOCUS and FOCUS in thread.labels:
        conflict("is in focus already")
    if verb is Verb.UNFOCUS and FOCUS not in thread.labels:
        conflict(f"isn't labelled `{FOCUS}`, so it has no focus to take off")
    if verb is Verb.HOLD and HELD in thread.labels:
        conflict(f"is labelled `{HELD}` already")
    if verb is Verb.RESUME:
        slots = heads.slots
        if HELD not in thread.labels:
            conflict(f"isn't labelled `{HELD}`, so there is no hold to lift")
        elif head.check is None or not hub.thread(head.check).open:
            conflict(
                "has no open check issue, so it would not read active: file it first",
                f"{cli_command()} project check {number} --title <what will be true> --check-file <file>",
            )
        if slots is not None and slots.room == 0:
            conflict(
                f"finds no slot free under [agents] projects ({slots.active} of {slots.limit} active), so it starts"
                " in its turn"
            )
    return found
