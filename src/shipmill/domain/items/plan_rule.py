"""A goal plan's open rule (specs 028, 098 and 106; spec 160 part 3, S-160-25): when a plan waits on
the maintainer's answer, PLAN_OPEN, or is past its answer date, PLAN_OVERDUE, and that date.

Two readers read it with the same functions, so their rows agree by construction:

- product intake's `plan_rows.plan_state` and `plan_rows.dated`, over the plan issue's GitHub node,
  each comment turned into a `Said` by `plan_answers.said_of`;
- `walk.derive`, through the triage rules (`item_rules.TriageRules.triaged`), over the plan's cached
  `item.ItemFacts`, each comment turned into a `Said` by `said_of` here, from its markers and the
  `read` markers bound to it, never its text.

The rule's pieces: the plan's newest revision and the newest answer after it (`answered`), a
re-check after a met hold (`recheck_at`, `rechecked`), a hold until a date met by the clock
(`date_met`), the answer date a trusted reply sets or seven days after the revision
(`answer_day`), and the open or overdue row (`due`). A plan's answer is read from a maintainer's
relay's keys or a trusted person's reading (`relay_answer`, `reading_answer`); intake still reads
nothing else: a person's prose no reading covers answers nothing (spec 160 section 3).

What `open_plan`, derive's half, covers, and what it leaves to a follow-up: see its docstring.
"""

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain import author as author_rules
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import readings
from shipmill.domain.items.item import ItemFacts, Remark, TextFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName
from shipmill.domain.items.state import bound, plan_waits, read_marks
from shipmill.domain.marks import plan_marks, question_family
from shipmill.domain.marks.codec import Marker, Token
from shipmill.domain.reference import ItemRef

ANSWER_DAYS = 7  # a plan's answer is due this many days after its newest revision (re-check, or edit after accept)
OPEN = "PLAN_OPEN"
OVERDUE = "PLAN_OVERDUE"
HOLD_RELEASE = "release"  # a hold's condition when it is the next release
PLAN_ANSWERS = ("accept", "decline", "hold", "edit")  # a relay's or a reading's answer= that answers a plan
PLAN_LABEL = LabelName("goal-plan")


@dataclass(frozen=True)
class Answer:
    """A plan's answer: its kind, accept, decline, hold (spec 098) or edit, and its time, read from
    a relay's keys or a person's reading (spec 160): works and excepted (an accept's), the hold's
    one condition (until, item or release), and reason (a decline's or an edit's) say it, and body
    is its line, for its notes alone; no reader builds one from a person's prose"""

    kind: str
    at: dt.datetime
    body: str
    works: tuple[str, ...] = ()
    excepted: tuple[str, ...] = ()
    until: dt.date | None = None
    item: ItemRef | None = None
    release: bool = False
    reason: str | None = None

    @property
    def conditions(self) -> int:
        """How many of a hold's conditions it names: until, item and release (one is well-formed)"""
        return sum((self.until is not None, self.item is not None, self.release))


def keyed_line(kind: str, works: tuple[str, ...], excepted: tuple[str, ...], hold: str, reason: str | None) -> str:
    """A keyed answer's line, as `shipmill goal-plan answer` spells it (question_family.Relay.line)"""
    match kind:
        case "accept":
            if works:
                return f"accept {', '.join(works)}"
            return f"accept except {', '.join(excepted)}" if excepted else "accept"
        case "decline":
            return f"decline: {reason}" if reason else "decline"
        case "hold":
            return f"hold until {hold}" if hold else "hold"
        case _:
            return reason or kind


def relay_answer(relay: question_family.Relay, at: dt.datetime) -> Answer | None:
    """A relayed plan answer from its relay's keys (spec 160 section 2), never from its line: a
    send-back is answer=edit whatever its reason says (#2982's F-2). None for a relay that
    answers no plan, or that also carries a question's option or a refusal (a needs-decision
    relay's keys, never a plan answer's)"""
    if relay.answer not in PLAN_ANSWERS or relay.option is not None or relay.refused is not None:
        return None
    hold = ""
    if relay.until is not None:
        hold = relay.until.isoformat()
    elif relay.item is not None:
        hold = relay.item.shown(relay.repo)
    elif relay.release:
        hold = HOLD_RELEASE
    line = keyed_line(relay.answer, relay.works, relay.excepted, hold, relay.reason)
    return Answer(
        relay.answer,
        at,
        line,
        relay.works,
        relay.excepted,
        relay.until,
        relay.item,
        relay.release,
        relay.reason,
    )


def _words(reading: Marker, key: str) -> tuple[str, ...]:
    value = reading.values.get(key, ())
    return tuple(str(one) for one in (value if isinstance(value, tuple) else (value,)))


def reading_answer(reading: Marker, at: dt.datetime, repo: str) -> Answer | None:
    """A person's plan answer from its reading's keys (spec 160 section 3), its `item` an item of
    repo; None for a reading with no plan answer (an answer date alone, or nothing a reader acts
    on), and for one bound to a question (`question=`): a plan carries none, so it answers
    another"""
    if "question" in reading.values:
        return None
    kind = reading.values.get("answer")
    word = None if kind is None else str(kind)
    if word not in PLAN_ANSWERS:
        return None
    until, item = reading.values.get("until"), reading.values.get("item")
    hold = ""
    if isinstance(until, dt.date):
        hold = until.isoformat()
    elif isinstance(item, ItemRef):
        hold = item.shown(repo)
    elif reading.values.get("release") is True:
        hold = HOLD_RELEASE
    works, excepted = _words(reading, "works"), _words(reading, "except")
    said = reading_reason(reading)
    return Answer(
        str(word),
        at,
        keyed_line(str(word), works, excepted, hold, said),
        works,
        excepted,
        until if isinstance(until, dt.date) else None,
        item if isinstance(item, ItemRef) else None,
        reading.values.get("release") is True,
        said,
    )


def word(reading: Marker, key: str) -> str | None:
    """A reading's word or text key as written (`answer`, `why`); None without it"""
    found = reading.values.get(key)
    return found.text if isinstance(found, Token) else None


def reading_reason(reading: Marker) -> str | None:
    """The reason a person's reading carries (spec 160 section 3, part 3e's E0): its `why`, the
    reason as the person wrote it, with the non-goal its `reason` names after it where the text
    doesn't name it already; the non-goal alone without a `why`; None with neither"""
    why, reason = word(reading, "why"), reading.values.get("reason")
    goal = None if reason is None else str(reason)
    if not why:
        return goal
    return why if goal is None or goal in why else f"{why} ({goal})"


def reading_day(reading: Marker) -> dt.date | None:
    """The answer date a person's reading sets (spec 160 section 3's `answer_by`); None for none"""
    found = reading.values.get("answer_by")
    return found if isinstance(found, dt.date) else None


@dataclass(frozen=True, slots=True)
class Said:
    """One comment of a plan issue as the plan rule reads it, whichever reader read it: its time;
    the revision the --bot-login's plan-revised pair names; whether it is the --bot-login's
    plan-recheck; the plan answer it gives; the answer date a trusted person's reply sets; and
    whether it is a trusted person's reply the reader can't read (derive's, with no reading bound
    to it: what it answers is unknown until it is read)"""

    at: dt.datetime
    revised: int | None = None
    recheck: bool = False
    answer: Answer | None = None
    answer_by: dt.date | None = None
    unread: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.at, dt.datetime) or self.at.tzinfo is None:
            raise ShipmillError(f"a plan comment's time carries its offset, got {self.at!r}")
        if self.revised is not None and (isinstance(self.revised, bool) or not isinstance(self.revised, int)):
            raise ShipmillError(f"a plan revision is a number, got {self.revised!r}")
        if self.revised is not None and (self.answer is not None or self.unread):
            raise ShipmillError("a plan's revision answers nothing")
        if self.unread and (self.answer is not None or self.answer_by is not None):
            raise ShipmillError("an unread reply says no answer and no answer date")


@dataclass(frozen=True, slots=True)
class Answered:
    """A plan's newest revision and the newest answer after it (None while there is none), and
    whether a reply after the revision, newer than that answer, can't be read"""

    since: dt.datetime
    answer: Answer | None
    unknown: bool


def answered(created: dt.datetime, said: Sequence[Said]) -> Answered:
    """The newest revision, the plan's opening or the newest --bot-login plan-revised comment whose
    rev is higher than the revision before it, and the newest answer newer than it: an answer
    before a revision counts for nothing"""
    since, rev = created, 0
    found: Answer | None = None
    unread: dt.datetime | None = None
    for one in sorted(said, key=lambda s: s.at):
        if one.revised is not None:
            if one.revised > rev and one.at >= since:
                rev, since, found, unread = one.revised, one.at, None, None
            continue
        if one.at <= since:
            continue
        if one.unread:
            unread = one.at
        elif one.answer is not None and (found is None or one.at >= found.at):
            found = one.answer
    return Answered(since, found, unread is not None and (found is None or unread >= found.at))


def recheck_at(said: Sequence[Said], met: dt.datetime) -> dt.datetime | None:
    """The time of the --bot-login's newest plan-recheck comment after the hold was met (spec
    098), from which a re-checked plan's answer date counts (spec 106); None without one"""
    times = [one.at for one in said if one.recheck and one.at > met]
    return max(times) if times else None


def rechecked(said: Sequence[Said], held: dt.datetime, met: dt.datetime) -> bool:
    """A --bot-login plan-recheck comment newer than the hold's met time and than the hold itself"""
    return any(one.recheck and one.at > met and one.at > held for one in said)


def date_met(day: dt.date, now: dt.datetime) -> dt.datetime | None:
    """When a hold until a date is met: that date's midnight in UTC once now reaches it; None before"""
    midnight = dt.datetime(day.year, day.month, day.day, tzinfo=dt.UTC)
    return midnight if now >= midnight else None


def answer_day(said: Sequence[Said], since: dt.datetime) -> dt.date:
    """S-106-7: a plan's answer date, ANSWER_DAYS days after since (its newest revision, or its
    re-check), unless a trusted person's reply newer than since sets another; the newest such
    reply counts"""
    found: tuple[dt.datetime, dt.date] | None = None
    for one in said:
        if one.at > since and one.answer_by is not None and (found is None or one.at >= found[0]):
            found = (one.at, one.answer_by)
    return found[1] if found is not None else (since + dt.timedelta(days=ANSWER_DAYS)).date()


def due(said: Sequence[Said], since: dt.datetime, now: dt.datetime) -> tuple[str, dt.date]:
    """S-106-7, S-106-8: an open plan's row, PLAN_OPEN, or PLAN_OVERDUE once its answer date has
    ended in UTC, and that date"""
    day = answer_day(said, since)
    return (OVERDUE if now.astimezone(dt.UTC).date() > day else OPEN), day


# -- derive's half: a plan's row from its cached facts ------------------------------------------


def _same(login: str, other: str | None) -> bool:
    return other is not None and login.lower() == other.lower()


def _head(text: Remark | TextFacts) -> Marker | None:
    """The marker of the pair that opens a text of shipmill's own (its spot's head); None for none"""
    return next((m for m in text.marks if m.spot is not None and m.spot.head), None)


def said_of(facts: ItemFacts, bot_login: str | None, maintainers: frozenset[str]) -> tuple[Said, ...]:
    """Each comment of a plan issue's facts as the plan rule reads it, as plan_answers.said_of reads the
    same comments' text: the --bot-login's plan-revised and plan-recheck pairs; its relay naming
    one of maintainers, by its keys; a trusted person's reply (an OWNER, MEMBER or COLLABORATOR
    other than the --bot-login, without the agent marker) by the reading bound to it, its answer
    and its answer date, or unread with none. Where the App is set (a --bot-login `<slug>[bot]`),
    the App's readings alone count (S-160-6)"""
    texts = [t for t in (readings.remark_text(r, bot_login) for r in facts.comments) if t is not None]
    marks = read_marks(texts)
    reading_by_id = {t.of.id: bound(t, marks, readings.person_of(bot_login)) for t in texts}
    found: list[Said] = []
    for remark in facts.comments:
        bot = _same(remark.author.login, bot_login)
        head = _head(remark) if bot else None
        if head is not None and head.kind == plan_marks.REVISED:
            rev = head.values.get("rev")
            if isinstance(rev, bool) or not isinstance(rev, int):
                raise ShipmillError(f"{facts.ref}: a plan-revised marker names a revision, got {rev!r}")
            found.append(Said(remark.at, revised=rev))
            continue
        if head is not None and head.kind == question_family.RELAY_KIND:
            relay = question_family.of_relay(head)
            answer = relay_answer(relay, remark.at) if relay.by.lower() in maintainers else None
            found.append(Said(remark.at, answer=answer))
            continue
        person = (
            not bot
            and not remark.agent
            and author_rules.trusted(remark.author.association, remark.author.login, remark.author.bot)
        )
        if not person:
            found.append(Said(remark.at, recheck=head is not None and head.kind == plan_marks.RECHECK))
            continue
        reading = None if remark.id is None else reading_by_id.get(remark.id)
        if reading is None:
            found.append(Said(remark.at, unread=True))
            continue
        answer = reading_answer(reading, remark.at, facts.ref.repo)
        found.append(Said(remark.at, answer=answer, answer_by=reading_day(reading)))
    return tuple(found)


@dataclass(frozen=True, slots=True)
class Open:
    """An open plan's row, PLAN_OPEN or PLAN_OVERDUE, and its answer date"""

    state: str
    day: dt.date

    @property
    def note(self) -> str:
        """Its note, as the walk words a plan's PLAN_OPEN reason after the row's name"""
        return plan_waits(self.day.isoformat())


def plan_of(facts: ItemFacts) -> plan_marks.Plan | None:
    """The plan of the plan pair that opens an issue's body of shipmill's own; None for none"""
    body = facts.body
    head = None if body is None or not body.own else _head(body)
    return None if head is None or head.kind != plan_marks.PLAN else plan_marks.of_plan(head)


def _planned(facts: ItemFacts) -> bool:
    """An open goal-plan issue whose body opens with the plan pair, as plan_answers.is_plan reads one"""
    return facts.open and facts.kind is Kind.ISSUE and PLAN_LABEL in facts.labels and plan_of(facts) is not None


def is_plan(facts: ItemFacts, bot_login: str | None, trusted_only: bool) -> bool:
    """An open goal-plan issue whose body opens with the plan pair, trusted as the watch trusts a
    PLAN_OPEN plan (D-16): the --bot-login opened it, or, with trusted_only off, an OWNER, MEMBER
    or COLLABORATOR"""
    author = facts.author
    if author is None or not _planned(facts):
        return False
    if _same(author.login, bot_login):
        return True
    return not trusted_only and author_rules.trusted(author.association, author.login, author.bot)


def replaced(facts: ItemFacts, others: Iterable[ItemFacts]) -> bool:
    """S-106-10: a newer open plan of the same goal and repo is among others, so this one reads
    PLAN_REPLACED, as intake reads a goal's open plans together (by createdAt, then number)"""
    plan, body = plan_of(facts), facts.body
    if plan is None or body is None:
        return False
    for other in others:
        found = plan_of(other)
        if (
            other.ref != facts.ref
            and other.ref.repo.casefold() == facts.ref.repo.casefold()
            and found is not None
            and found.goal == plan.goal
            and other.body is not None
            and _planned(other)
            and (other.body.at, other.number) > (body.at, facts.number)
        ):
            return True
    return False


def _answered_since(
    answer: Answer, said: Sequence[Said], since: dt.datetime, edited: dt.datetime | None, now: dt.datetime
) -> dt.datetime | None:
    """When an answered plan's answer date counts from, for an answer that leaves it open (see
    open_plan); None for one whose row open_plan doesn't give"""
    if answer.kind == "hold":
        if answer.conditions != 1:
            return since  # intake's `hold not read`: open, dated from its revision
        if answer.until is None:
            return None  # held until an item or a release: the follow-up
        met = date_met(answer.until, now)
        if met is None or not rechecked(said, answer.at, met):
            return None  # PLAN_HELD, PLAN_HOLD_MET
        return recheck_at(said, met) or since
    if answer.kind == "accept" and edited is not None and edited > answer.at:
        return max(since, edited)  # intake's `edited after accept`
    return None


def open_plan(
    facts: ItemFacts,
    known: Mapping[ItemRef, ItemFacts],
    *,
    bot_login: str | None,
    maintainers: frozenset[str],
    trusted_only: bool,
    now: dt.datetime,
) -> Open | None:
    """S-160-25: an open plan's PLAN_OPEN or PLAN_OVERDUE row and its answer date from its facts
    and the clock alone, as plan_rows.plan_state and plan_rows.dated read the same plan. It covers a
    trusted plan (is_plan) that:

    - has no answer since its newest revision, dated from that revision;
    - was held until a date that has come, and the --bot-login re-checked it after, dated from
      the re-check;
    - was held by a keyed answer naming no single condition (intake's `hold not read`), dated
      from its revision;
    - was accepted and its body edited after the accept, dated from the newer of the revision
      and the edit.

    Every other plan gives None, and the triage read's own reading stands, as before:

    - a plan with a trusted person's reply after its revision that no reading covers yet: what it
      answers is unknown until it is read (part 3e);
    - a held plan: a hold until a date not yet met, or met and not re-checked (PLAN_HELD,
      PLAN_HOLD_MET), and any hold until an item or a release, whose close and the release tags
      derive's context doesn't hold: the follow-up;
    - a plan whose goal the direction dropped, which needs the direction's goals in derive's
      context: the follow-up;
    - a plan answered (declined, sent back, an unclear accept, asked or not), accepted, filed or
      done, which intake's filing read tells from the plan's items;
    - a plan a newer open plan of its goal among known replaces (S-106-10)."""
    body = facts.body
    if body is None or not is_plan(facts, bot_login, trusted_only) or replaced(facts, known.values()):
        return None
    said = said_of(facts, bot_login, maintainers)
    read = answered(body.at, said)
    if read.unknown:
        return None
    since = read.since if read.answer is None else _answered_since(read.answer, said, read.since, body.edited, now)
    if since is None:
        return None
    state, day = due(said, since, now)
    return Open(state, day)
