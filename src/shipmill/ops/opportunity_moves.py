"""The maintainer's moves on an opportunity: `opportunity accept` names the goal it serves and labels
it `planned`, `opportunity decline` gives the reason and closes it"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass

from shipmill import cli_command
from shipmill.domain.author import trusted
from shipmill.domain.items import readings
from shipmill.domain.items.intake_answers import REASON_WINDOW, declined_why
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label_registry import OPPORTUNITY, PLANNED
from shipmill.domain.items.move_hub import MoveReads
from shipmill.domain.items.thread import Thread
from shipmill.domain.marks import question_family
from shipmill.ops.effect import Effect, Recorded
from shipmill.ops.moves import Move, MoveHub, make, open_question, standing
from shipmill.ops.refusal import Code, Refusal, collect
from shipmill.ops.relay import Relay, not_maintainer, one_line

NEW_GOAL = "new"
RULE = "S-108-8"


@dataclass(frozen=True, slots=True, kw_only=True)
class Accept:
    """goal is the id of the goal or measure it serves, or `new` for a new goal"""

    relay: Relay
    goal: str
    note: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Decline:
    relay: Relay
    reason: str
    note: str | None = None


def accept(
    hub: MoveHub, reads: MoveReads, maintainers: frozenset[str], given: Accept, goals: Callable[[], frozenset[str]]
) -> Effect[Recorded]:
    """Accept it. goals gives the ids an accept may name, and is asked for an id alone. One that is
    `planned` already is given the goal it serves, which may answer the question that asked for it"""
    relay, goal = given.relay, given.goal.strip()
    thread = hub.thread(relay.number)
    planned = PLANNED in thread.labels
    new = goal.casefold() == NEW_GOAL
    keys: dict[str, object] = {"answer": "accept"} | ({"new_goal": True} if new else {"goal": goal.upper()})
    made = Move(relay=relay, keys=keys, note=given.note, answers=planned, add=PLANNED)
    broken = [
        not_maintainer(relay.by, maintainers, "no reader counts a relay naming anyone else"),
        *_wrong_item(thread, relay),
        *_lines(relay, ("goal", given.goal), ("note", given.note)),
    ]
    if goal and not new and goal.upper() not in goals():
        said = (
            f"{goal.upper()} is no open goal of kind goal nor standing measure in the direction (a goal of no kind, a"
            " met or dropped goal, or an id it lacks), so the opportunity would read NEEDS_GOAL"
        )
        broken.append(Refusal(Code.GOAL_NOT_OPEN, said))
    posted = None if any(broken) else standing(thread, made.body(thread.ref.repo))
    if posted is None and not planned:
        broken.append(open_question(thread, relay, maintainers, RULE))
    collect(*broken)
    return make(hub, reads, maintainers, thread, made, posted)


def decline(
    hub: MoveHub, reads: MoveReads, maintainers: frozenset[str], given: Decline, now: dt.datetime
) -> Effect[Recorded]:
    """Decline it. Intake takes the reason from the oldest comment of the hour before the close, so a
    relay older than that is posted again"""
    relay, reason = given.relay, given.reason.strip()
    thread = hub.thread(relay.number)
    made = Move(relay=relay, keys={"answer": "decline", "reason": reason}, note=given.note, close=True)
    broken = [
        not_maintainer(relay.by, maintainers, "no reader counts a relay naming anyone else"),
        *_lines(relay, ("reason", given.reason), ("note", given.note)),
    ]
    posted = None if any(broken) else standing(thread, made.body(thread.ref.repo))
    if posted is not None and thread.open and posted.at < now - REASON_WINDOW:
        posted = None
    if posted is None or thread.open:
        broken += _wrong_item(thread, relay)
        broken.append(_accepted(thread))
    if posted is None:
        broken += [open_question(thread, relay, maintainers, RULE), _said_before(thread, reason, now)]
    if thread.open:
        broken.append(_handed(reads, thread))
    collect(*broken)
    return make(hub, reads, maintainers, thread, made, posted)


def _lines(relay: Relay, *given: tuple[str, str | None]) -> list[Refusal | None]:
    return [one_line(relay.command, *flag, RULE) for flag in (*given, ("relayed-by", relay.relayed_by))]


def _wrong_item(thread: Thread, relay: Relay) -> list[Refusal | None]:
    """The refusals of an item that is no open opportunity"""
    name, found = f"#{thread.ref.number}", list[Refusal | None]()
    if OPPORTUNITY not in thread.labels:
        said = f"{name} isn't labelled `{OPPORTUNITY}`, so {relay.command} moves nothing"
        found.append(Refusal(Code.NOT_THIS_KIND, said))
    if thread.kind is Kind.PULL:
        found.append(Refusal(Code.NOT_THIS_KIND, f"{name} is a pull request, so {relay.command} moves nothing"))
    if not thread.open:
        found.append(Refusal(Code.ITEM_CLOSED, f"{name} is closed, so {relay.command} moves nothing"))
    return found


def _accepted(thread: Thread) -> Refusal | None:
    if PLANNED not in thread.labels:
        return None
    said = f"opportunity #{thread.ref.number} is accepted (`{PLANNED}`): stop its project instead"
    return Refusal(Code.MOVE_CONFLICT, said, f"{cli_command()} project stop <head> --by <login> --reason <why>")


def _said_before(thread: Thread, reason: str, now: dt.datetime) -> Refusal | None:
    """The refusal of a decline whose reason intake would take from an older comment"""
    remarks, viewer = thread.remarks(thread.viewer), thread.viewer
    read = readings.remark_readings(remarks, viewer)
    for remark in remarks:
        if remark.at < now - REASON_WINDOW:
            continue
        head = remark.opening
        if same_login(remark.author.login, viewer) and head is not None and head.kind == question_family.RELAY_KIND:
            relay = question_family.of_relay(head)
            said = relay.reason if relay.answer == "decline" and relay.reason else relay.line
        elif trusted(remark.author.association, remark.author.login, remark.author.bot):
            said = declined_why(None if remark.id is None else read.get(remark.id))
        else:
            continue
        if said and said != reason:
            why = (
                f"intake would read {said!r} as #{thread.ref.number}'s reason, not this one: it takes the oldest"
                " comment of the hour before the close"
            )
            return Refusal(Code.NOT_READ_BACK, why, "run it again once that comment is an hour old")
        if said:
            return None
    return None


def _handed(reads: MoveReads, thread: Thread) -> Refusal | None:
    """The refusal of a close over a person's step that is still open under it (#1313)"""
    held = reads.person_items(thread.ref)
    if not held:
        return None
    listed = ", ".join(one.shown(thread.ref.repo) for one in held)
    said = f"#{thread.ref.number} has a person's step still open under it, {listed}, which its close would strand"
    return Refusal(Code.MOVE_CONFLICT, said, "close each step first, or move it under an open issue")
