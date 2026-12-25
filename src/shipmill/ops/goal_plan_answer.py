"""`goal-plan answer`: the maintainer's answer to a goal's plan, by the keys intake reads"""

import datetime as dt
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import DATE
from shipmill.domain.items import plan_rule
from shipmill.domain.items.label_registry import GOAL_PLAN
from shipmill.domain.items.move_hub import MoveReads
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.reference import ItemRef
from shipmill.ops.effect import Effect, Recorded
from shipmill.ops.moves import Move, MoveHub, make, standing
from shipmill.ops.refusal import Code, Refusal, collect, refuse
from shipmill.ops.relay import Relay, not_maintainer, one_line

RULE = "S-107-5"
RELEASE = plan_rule.HOLD_RELEASE


class Verb(StrEnum):
    ACCEPT = "accept"
    DECLINE = "decline"
    HOLD = "hold"
    SEND_BACK = "send-back"


TAKES = {
    Verb.ACCEPT: ("only", "except"),
    Verb.DECLINE: ("reason",),
    Verb.HOLD: ("until",),
    Verb.SEND_BACK: ("reason",),
}


@dataclass(frozen=True, slots=True, kw_only=True)
class PlanAnswer:
    """The answer as given: an accept keeps `only` or drops `excepted`, Work ids apart by commas"""

    relay: Relay
    verb: Verb
    only: str | None = None
    excepted: str | None = None
    until: str | None = None
    reason: str | None = None
    note: str | None = None

    def flags(self) -> dict[str, str]:
        given = {"only": self.only, "except": self.excepted, "until": self.until, "reason": self.reason}
        return {name: value for name, value in given.items() if value is not None}


def answer(hub: MoveHub, reads: MoveReads, maintainers: frozenset[str], given: PlanAnswer) -> Effect[Recorded]:
    """Record the answer, and take `needs-decision` off when it answers an open question. A decision
    note with the same words answers no plan, so it never stands in for the relay"""
    relay = given.relay
    thread = hub.thread(relay.number)
    keys, unclear = _keys(given, thread)
    collect(
        not_maintainer(relay.by, maintainers, "no reader counts a relay naming anyone else"),
        *_no_plan(thread),
        *_flags(given),
        *unclear,
        *(
            one_line(relay.command, flag, value, RULE)
            for flag, value in (("reason", given.reason), ("note", given.note), ("relayed-by", relay.relayed_by))
        ),
    )
    move = Move(relay=relay, keys=keys, note=given.note, answers=True)
    body = move.body(thread.ref.repo)
    posted = _standing(reads, given, thread, body)
    if posted is None:
        _read_back(given, body, thread, maintainers)
    return make(hub, reads, maintainers, thread, move, posted)


def _standing(reads: MoveReads, given: PlanAnswer, thread: Thread, body: str) -> Post | None:
    """The relay an earlier run posted, unless the plan was edited since: an accept covers the body it
    was given on, so the edited plan is accepted anew"""
    posted = standing(thread, body)
    if posted is None or given.verb is not Verb.ACCEPT:
        return posted
    edited = reads.edited(thread.ref)
    return None if edited is not None and edited > posted.at else posted


def _no_plan(thread: Thread) -> list[Refusal]:
    """The refusals of an item that is no open plan"""
    found, name = [], f"#{thread.ref.number}"
    if GOAL_PLAN not in thread.labels:
        said = f"{name} isn't labelled `{GOAL_PLAN}`, so it is no goal's plan and no reader counts the answer"
        found.append(Refusal(Code.NOT_THIS_KIND, said))
    if not thread.open:
        found.append(Refusal(Code.ITEM_CLOSED, f"plan {name} is closed, so no answer moves it", rule="S-107-8"))
    return found


def _flags(given: PlanAnswer) -> list[Refusal]:
    """The refusals of flags the answer doesn't take, and of one it lacks"""
    takes, flags = TAKES[given.verb], given.flags()
    found = []
    extra = ", ".join(f"--{name}" for name in sorted(set(flags) - set(takes)))
    if extra:
        found.append(f"{given.verb} takes no {extra}")
    if given.only is not None and given.excepted is not None:
        found.append(f"{given.verb} takes --only or --except, not both")
    if given.verb is Verb.HOLD and given.until is None:
        found.append("hold needs --until: a date YYYY-MM-DD, #N, owner/repo#N, or release")
    if "reason" in takes and given.reason is None:
        found.append(f"{given.verb} needs --reason")
    return [Refusal(Code.BAD_ARGUMENTS, f"goal-plan answer {said}") for said in found]


def _keys(given: PlanAnswer, thread: Thread) -> tuple[dict[str, object], list[Refusal]]:
    """The relay's keys beside `by`, and the refusals of an answer its reader would find unclear"""
    match given.verb:
        case Verb.ACCEPT:
            return _accept(given, thread)
        case Verb.HOLD:
            condition = {} if given.until is None else _condition(given.until, thread.ref.repo)
            said = f"--until {given.until!r} is not one wake condition: give YYYY-MM-DD, #N, owner/repo#N, or release"
            unclear = [Refusal(Code.UNCLEAR_ANSWER, said)] if condition is None else []
            return {"answer": "hold", **(condition or {})}, unclear
        case Verb.DECLINE | Verb.SEND_BACK:
            # a send-back is answer=edit, whatever its reason says: a reader reads the keys
            word = "decline" if given.verb is Verb.DECLINE else "edit"
            return {"answer": word, "reason": (given.reason or "").strip()}, []


def _accept(given: PlanAnswer, thread: Thread) -> tuple[dict[str, object], list[Refusal]]:
    plan = plan_rule.plan_of(thread.facts(thread.viewer))
    if plan is None:
        said = f"#{thread.ref.number}'s body opens with no plan of shipmill's own, so there is no plan to accept"
        return {"answer": "accept"}, [Refusal(Code.UNCLEAR_ANSWER, said)]
    name, value = ("works", given.only) if given.only is not None else ("except", given.excepted)
    if value is None:
        return {"answer": "accept"}, []
    ids = value.upper().replace(",", " ").split()
    problem = _unclear(ids, plan.work, drops=name == "except")
    said = f"`accept {'except ' if name == 'except' else ''}{', '.join(ids)}` is unclear: {problem}"
    return {"answer": "accept", name: ids}, [] if problem is None else [Refusal(Code.UNCLEAR_ANSWER, said)]


def _unclear(ids: list[str], work: tuple[str, ...], *, drops: bool) -> str | None:
    """Why a list of Work ids names no part of the plan; None for a clear one"""
    if not ids:
        return "it names no item"
    for one, times in Counter(ids).items():
        if one not in work:
            return f"{one} is not in the plan"
        if times > 1:
            return f"{one} is named twice"
    return "it drops every item" if drops and set(ids) == set(work) else None


def _condition(until: str, repo: str) -> dict[str, object] | None:
    """A hold's one wake condition as the relay's keys; None for a text that is none"""
    text = until.strip()
    if text.casefold() == RELEASE:
        return {"release": True}
    if DATE.fullmatch(text) is not None:
        try:
            return {"until": dt.date.fromisoformat(text).isoformat()}
        except ValueError:
            return None
    try:
        return {"item": ItemRef.parse(text, repo).shown(repo)}
    except ShipmillError:
        return None


def _read_back(given: PlanAnswer, body: str, thread: Thread, maintainers: frozenset[str]) -> None:
    """Refuse a relay the plan's reader wouldn't take as its newest answer"""
    after = thread.as_posted(body)
    said = plan_rule.said_of(after.facts(after.viewer), after.viewer, maintainers)
    found = plan_rule.answered(after.opened.at, said).answer
    kind = "edit" if given.verb is Verb.SEND_BACK else given.verb.value
    if found is None or (found.kind, found.at) != (kind, after.posts[-1].at):
        why = f"plan #{thread.ref.number}'s reader wouldn't take the relay as its answer; nothing was written"
        raise refuse(Code.NOT_READ_BACK, why)
