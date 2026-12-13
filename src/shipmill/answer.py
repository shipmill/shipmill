"""Spec 107: `shipmill decision answer`, `goal-plan answer`, `project`, and `opportunity accept`
write the maintainer's answer a session heard, in the form the item's reader counts, as
`shipmill gh` writes, and remove `needs-decision` when it is on.

The item picks the reader: an open needs-decision question (triage_state.py and retro.py's relay
grammar, D-93), a plan (`goal-plan`, intake_state.py's plan answer, specs 096 and 098), a
project head (`project`, its stop, spec 106), or an accepted opportunity (`opportunity` and
`planned`, its goal, spec 106). The comment is always the relay header, a blank line, the bare
answer line, and an optional `Note:` line: the one form every reader reads alike. A question's
answer may add the grammar's `Basis:` line between the answer and `Note:` (#1920), which only
retro.py's `parse_relay` reads, and ends with the hidden `<!-- shipmill:answers <id> -->` line
naming the question comment it answers (#2625), which the merge gate reads to skip a relay
naming another comment. Before any write, the comment is read back by the reader that will
count it, so a drift fails here.

Spec 143: each is a domain operation (`operate`, `operate_veto`), which checks every rule before
any write and returns an `operations.Done`, or raises `operations.Refused` with a `Code` per
rule that failed; `run` and `run_veto` are their text form. `decision veto` writes D-103's
relayed veto on an item whose decided comment no veto answers yet."""

import datetime as dt
import functools
import importlib.util
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from types import ModuleType
from typing import Any, Protocol

from shipmill import cli_command
from shipmill.agent_marker import marked
from shipmill.bundle import skills_dir
from shipmill.decision_label import _asked, _settled_by, _triage, live_indexes
from shipmill.errors import ReleaseError
from shipmill.label_registry import GOAL_PLAN, NEEDS_DECISION, OPPORTUNITY, PLANNED, PROJECT
from shipmill.operations import Code, Done, Next, Refused, failed, joined, refuse

# The labels' names are the registry's (spec 128)
DECISION_LABEL = NEEDS_DECISION
PLAN_LABEL = GOAL_PLAN
PROJECT_LABEL = PROJECT
OPPORTUNITY_LABEL = OPPORTUNITY
ACCEPTED_LABEL = PLANNED
MARKER = "Triage:"  # intake_state.py's default --marker, the prefix of a triage comment
AGENT = "Claude Code"
NEW_GOAL = "new"  # `--goal new`: `accept new goal`
_INTAKE = ("product-intake", "scripts", "intake_state.py")
_INTAKE_NAME = "shipmill_intake_state"
# A send-back is an edit: its text may not start as another answer would read (intake_state.py)
_OTHER_ANSWERS = ("accept", "decline", "hold until", "answer by")
# #2625: a relay's hidden line naming the question comment it answers, retro.py's ANSWERS_MARK
ANSWERS_LINE = "<!-- shipmill:answers {id} -->"


class Kind(StrEnum):
    QUESTION = "decision"
    PLAN = "goal-plan"
    PROJECT = "project"
    OPPORTUNITY = "opportunity"


class Basis(StrEnum):
    """What the relay grammar's `Basis:` line records (D-93): the user answered this item, a
    round of several, or by a standing approval"""

    ITEM = "item"
    ROUND = "round"
    STANDING = "standing"


# The labels an item of each kind carries
LABELS: dict[Kind, frozenset[str]] = {
    Kind.PLAN: frozenset({PLAN_LABEL}),
    Kind.PROJECT: frozenset({PROJECT_LABEL}),
    Kind.OPPORTUNITY: frozenset({OPPORTUNITY_LABEL, ACCEPTED_LABEL}),
}
# Each kind's verbs; a number or --own answers a question
VERBS: dict[Kind, tuple[str, ...]] = {
    Kind.PLAN: ("accept", "decline", "hold", "send-back"),
    Kind.PROJECT: ("continue", "hold", "stop"),
    Kind.OPPORTUNITY: ("accept",),
}
# Which flags each answer takes; any other flag given is refused
_FLAGS: dict[tuple[Kind, str], frozenset[str]] = {
    (Kind.PLAN, "accept"): frozenset({"only", "except"}),
    (Kind.PLAN, "decline"): frozenset({"reason"}),
    (Kind.PLAN, "hold"): frozenset({"until"}),
    (Kind.PLAN, "send-back"): frozenset({"reason"}),
    (Kind.PROJECT, "continue"): frozenset(),
    (Kind.PROJECT, "hold"): frozenset(),
    (Kind.PROJECT, "stop"): frozenset({"reason"}),
    (Kind.OPPORTUNITY, "accept"): frozenset({"goal"}),
}


@functools.cache
def _intake() -> ModuleType:
    """The wheel's intake_state.py, loaded once"""
    script = skills_dir().joinpath(*_INTAKE)
    found = importlib.util.spec_from_file_location(_INTAKE_NAME, script)
    if found is None or found.loader is None:
        raise ReleaseError(f"can't load {script}")
    module = importlib.util.module_from_spec(found)
    sys.modules[_INTAKE_NAME] = module  # its dataclasses look their module up by name
    found.loader.exec_module(module)
    return module


@dataclass(frozen=True, slots=True)
class Comment:
    login: str  # as REST spells it, a Bot's with "[bot]"
    association: str
    body: str
    created_at: str  # ISO 8601, as GitHub writes it
    database_id: str = ""  # #2625: REST's id, which a relay's answers line names; "" when unread


@dataclass(frozen=True, slots=True)
class Item:
    number: int
    pull: bool
    open: bool
    labels: frozenset[str]
    body: str
    created_at: str
    comments: tuple[Comment, ...]
    title: str = ""  # spec 108: a check issue's title starts `Check: `

    def triage_comments(self, extra: Iterable[Comment] = ()) -> list[tuple[str, str, str]]:
        """The comments as triage_state.py reads them: (login, author association, body)"""
        return [(c.login, c.association, c.body) for c in (*self.comments, *extra)]

    def node(self, extra: Iterable[Comment] = ()) -> dict[str, Any]:
        """The item as intake_state.py reads an issue from GraphQL"""
        return {
            "number": self.number,
            "body": self.body,
            "createdAt": self.created_at,
            "comments": {
                "nodes": [
                    {
                        "author": {"login": c.login},
                        "authorAssociation": c.association,
                        "body": c.body,
                        "createdAt": c.created_at,
                    }
                    for c in (*self.comments, *extra)
                ]
            },
        }


@dataclass(frozen=True, slots=True)
class Request:
    kind: Kind  # the entity the command names: decision, goal-plan, project, or opportunity
    number: int
    answer: str | None  # an option's number or a verb; None with --own
    by: str
    own: str | None = None
    only: str | None = None
    excepted: str | None = None
    until: str | None = None
    reason: str | None = None
    goal: str | None = None
    note: str | None = None
    basis: Basis | None = None  # a question's answer only, independent of option or --own
    relayed_by: str = AGENT
    dry_run: bool = False

    def __post_init__(self) -> None:
        if self.basis is not None and not isinstance(self.basis, Basis):
            raise refuse(Code.BAD_ANSWER, f"basis {self.basis!r} is not one of {', '.join(Basis)}")

    def flags(self) -> dict[str, str]:
        """The answer's flags that were given, by name"""
        given = {
            "only": self.only,
            "except": self.excepted,
            "until": self.until,
            "reason": self.reason,
            "goal": self.goal,
            "own": self.own,
        }
        return {name: value for name, value in given.items() if value is not None}


@dataclass(frozen=True, slots=True)
class Composed:
    kind: Kind
    body: str  # the comment, without the agent marker shipmill gh appends
    unlabel: bool  # needs-decision is on and comes off


class Hub(Protocol):
    def viewer(self) -> str:
        """The login shipmill gh writes as: the App's bot, or the host's"""
        ...

    def item(self, number: int) -> Item: ...

    def comment(self, item: Item, body: str) -> str:
        """Post body on the item through shipmill gh; the comment's URL"""
        ...

    def unlabel(self, item: Item) -> None:
        """Remove needs-decision through shipmill gh"""
        ...


def _line(name: str, value: str) -> str:
    """A one-line value of a flag, stripped; refused (BAD_LINE) when empty or on several lines"""
    text = value.strip()
    if not text:
        raise refuse(Code.BAD_LINE, f"answer's --{name} is empty; give the text on one line")
    if "\n" in text or "\r" in text:
        raise refuse(
            Code.BAD_LINE, f"answer's --{name} holds several lines; a reader reads one, so give it on one line"
        )
    return text


def _lines(*named: tuple[str, str | None]) -> Refused | None:
    """The BAD_LINE refusals of the flags given, (name, value), each checked on its own"""
    found: list[Refused | None] = []
    for name, value in named:
        if value is None:
            continue
        try:
            _line(name, value)
        except Refused as exc:
            found.append(exc)
    return joined(*found)


def maintainer_refusal(by: str, maintainers: frozenset[str], what: str = "no reader counts a relay") -> Refused | None:
    """NOT_MAINTAINER when by names no maintainer (D-68): only the maintainer clears it"""
    if by.lower() in maintainers:
        return None
    names = ", ".join(sorted(maintainers)) or "nobody"
    return refuse(
        Code.NOT_MAINTAINER,
        f"--by {by} is not the maintainer (`{cli_command()} roles` gives {names}), and {what} naming anyone else "
        "(D-68)",
        None,
        Next.MAINTAINER,
    )


def open_asked(item: Item, bot_login: str) -> Comment | None:
    """The item's newest needs-decision question when nothing answers or touches it yet, as
    `shipmill gh`'s label rule reads it (#1312, #1331), each withdrawn question left out as every
    reader leaves it out (`live_indexes`, D-182); None otherwise. The needs-decision label is no
    part of it: the question comment and what follows it are the one source (#2737)"""
    kept = live_indexes(item.triage_comments(), bot_login)
    comments = [item.triage_comments()[i] for i in kept]
    asked = _asked(comments, bot_login)
    if asked is None or _settled_by(comments, bot_login, asked) is not None:
        return None
    return item.comments[kept[asked]]


def open_question(item: Item, bot_login: str) -> str | None:
    """The body of open_asked's question; None without one"""
    asked = open_asked(item, bot_login)
    return None if asked is None else asked.body


def answers(body: str) -> bool:
    """#1947: whether body is a relay with an answer line: its first line the `Decision by`
    header and, past it, an answer line as retro.py's parse_relay reads one (D-93)"""
    ts = _triage()
    rt = ts.retro_module()
    if rt.DECISION_BY.match(ts.first_line(body)) is None:
        return False
    return bool(rt.parse_relay(body).answer)


def relay_line(body: str) -> str:
    """The relay's answer line as retro.py's parse_relay reads it, past `own:` ("" with none)"""
    line: str = _triage().retro_module().parse_relay(body).answer
    return line


def vetoes(body: str) -> bool:
    """Spec 143: whether the relay body is a veto relay, its answer line `own: veto` or starting
    with the word veto (D-103), in the relay grammar or out of it"""
    return _triage().VETO.match(relay_line(body)) is not None


def relay_refused(body: str) -> str | None:
    """S-144-5: why retro.py's parse_relay refuses the relay body (D-93), or None"""
    reason: str | None = _triage().retro_module().parse_relay(body).refused
    return reason


def unasked(body: str, comments: list[tuple[str, str, str]], bot_login: Callable[[], str] | None) -> bool:
    """#1947: whether the relay body, which `answers`, would answer nothing on an item whose
    comments are (login, author association, body), oldest first: the item carries no
    needs-decision question by an OWNER, MEMBER, or COLLABORATOR, nor by the App's bot_login when
    one is given, read by triage_state.py's `question`, so pr_gate.py counts it as no answer
    (S-055-5). A veto relay (`own: veto ...`) after a decided marker by such an author answers
    that decision instead (D-103). bot_login is asked only when no person's comment settles it"""
    ts = _triage()
    vetoing = ts.VETO.match(ts.retro_module().parse_relay(body).answer) is not None
    decided = [
        (author, association)
        for author, association, text in comments
        if ts.DECIDED_MARKER.fullmatch(ts.first_line(text)) is not None
    ]

    def settled(login: str | None) -> bool:
        if ts.question(comments, login) is not None:
            return True
        return vetoing and any(ts.trusted(author, association, login) for author, association in decided)

    if settled(None):
        return False
    return bot_login is None or not settled(bot_login())


def option_line(question: str, number: str, item: int | None = None) -> str:
    """`<k>. <the option's name as listed>`, for an option the question lists; refused
    (OPTION_UNLISTED) otherwise. item, the item's number, goes in the refusal's fix"""
    rt = _triage().retro_module()
    listed: dict[int, str] = {}
    for line in question.splitlines():
        found = rt.OPTION.match(line)
        if found is not None:
            text = found.group(2)
            name = text.split(rt.RECOMMENDED, 1)[0] if rt.RECOMMENDED in text else text.split(": ", 1)[0]
            listed[int(found.group(1))] = name.strip()
    if not number.isdigit() or int(number) not in listed:
        options = ", ".join(str(k) for k in sorted(listed)) or "none"
        raise refuse(
            Code.OPTION_UNLISTED,
            f"the question lists no option {number} (its options: {options}); give one it lists or --own",
            f"{cli_command()} decision answer {'<n>' if item is None else item} <option> --by <login>",
        )
    return f"{int(number)}. {listed[int(number)]}"


def _refuse_flags(kind: Kind, verb: str, given: dict[str, str]) -> None:
    allowed = _FLAGS[(kind, verb)]
    extra = sorted(set(given) - allowed)
    if extra:
        flags = ", ".join(f"--{name}" for name in extra)
        raise refuse(Code.BAD_ANSWER, f"{verb} on a {kind} takes no {flags}")


def _ids(value: str) -> str:
    """`W-1,W-3` written as the accept writes them, `W-1, W-3`"""
    parts = [part.strip() for part in value.replace(" ", ",").split(",") if part.strip()]
    if not parts:
        raise refuse(Code.PLAN_UNCLEAR, "answer accept's item list is empty; name the plan's Work ids, as W-1,W-3")
    return ", ".join(parts)


def plan_line(item: Item, verb: str, request: Request) -> str:
    """The plan answer's line (specs 096, 098); refused for one intake_state.py wouldn't count"""
    if not item.open:
        raise refuse(Code.ITEM_CLOSED, f"plan #{item.number} is closed, so no answer moves it")
    intake = _intake()
    if verb == "accept":
        if request.only is not None and request.excepted is not None:
            raise refuse(Code.BAD_ANSWER, "goal-plan answer accept takes --only or --except, not both")
        line = "accept"
        if request.only is not None:
            line = f"accept {_ids(request.only)}"
        elif request.excepted is not None:
            line = f"accept except {_ids(request.excepted)}"
        plan, problems = intake.PLANS.parse(item.body, None)
        if plan is None:
            where, rule = problems[0]
            raise refuse(Code.PLAN_UNCLEAR, f"plan #{item.number}'s body doesn't read as a plan (line {where}: {rule})")
        read = intake.read_accept(line, tuple(i.id for i in plan.items))
        if isinstance(read, str):
            raise refuse(Code.PLAN_UNCLEAR, f"`{line}` is an unclear accept of plan #{item.number}: {read}")
        return line
    if verb == "hold":
        if request.until is None:
            raise refuse(
                Code.MISSING_FLAG,
                "goal-plan answer hold needs --until: a date YYYY-MM-DD, #N, owner/repo#N, or release",
                f"{cli_command()} goal-plan answer {item.number} hold --until <condition> --by <login>",
            )
        line = f"hold until {_line('until', request.until)}"
        stub = intake.Answer("hold", dt.datetime.now(dt.UTC), line)
        if intake.read_hold(stub) is None:
            raise refuse(
                Code.PLAN_UNCLEAR,
                f"--until {request.until!r} is not one wake condition; give a date YYYY-MM-DD, #N, owner/repo#N, "
                "or release (spec 098)",
            )
        return line
    if request.reason is None:
        raise refuse(
            Code.MISSING_FLAG,
            f"goal-plan answer {verb} needs --reason",
            f'{cli_command()} goal-plan answer {item.number} {verb} --reason "<reason>" --by <login>',
        )
    reason = _line("reason", request.reason)
    if verb == "decline":
        return f"decline: {reason}"
    if (
        intake.answer_kind(reason) != "edit"
        or intake.ANSWER_BY.match(reason)
        or reason.casefold().startswith(_OTHER_ANSWERS)
    ):
        raise refuse(
            Code.PLAN_UNCLEAR,
            f"a send-back's --reason may not start with {', '.join(_OTHER_ANSWERS)}: the plan's reader would read "
            "it as that answer, not an edit",
        )
    return reason


def project_line(item: Item, verb: str, request: Request) -> str:
    if not item.open:
        raise refuse(Code.ITEM_CLOSED, f"project #{item.number} is closed, so no answer moves it")
    if verb != "stop":
        return verb
    if request.reason is None:
        raise refuse(
            Code.MISSING_FLAG,
            "project stop needs --reason, which its stop record gives (spec 106)",
            f'{cli_command()} project stop {item.number} --reason "<reason>" --by <login>',
        )
    return f"stop: {_line('reason', request.reason)}"


def opportunity_line(item: Item, request: Request, open_goals: Callable[[], frozenset[str]]) -> str:
    if request.goal is None:
        raise refuse(
            Code.MISSING_FLAG,
            "opportunity accept needs the goal it serves, G-<n>, or `new` for a new goal",
            f"{cli_command()} opportunity accept {item.number} <G-n|new> --by <login>",
        )
    goal = _line("goal", request.goal)
    if goal.casefold() == NEW_GOAL:
        return "accept new goal"
    goal = goal.upper()
    if goal not in open_goals():
        raise refuse(
            Code.GOAL_NOT_OPEN,
            f"{goal} is no open goal of kind goal nor standing measure in the direction (a goal of no kind, a met "
            "or dropped goal, or an id it lacks), so the opportunity would read NEEDS_GOAL",
            f"{cli_command()} opportunity accept {item.number} <G-n|new> --by <login>",
        )
    return f"accept {goal}"


def _question_line(item: Item, request: Request, question: str | None, given: dict[str, str]) -> str:
    """A question's answer line, refused for one its reader wouldn't count"""
    if question is None:
        planned = PLAN_LABEL in item.labels
        fix = (
            f"{cli_command()} goal-plan answer {item.number} {'|'.join(VERBS[Kind.PLAN])} --by {request.by}"
            if planned
            else f'{cli_command()} decision note {item.number} --by <login> --text "<choice>"'
        )
        raise refuse(
            Code.NO_OPEN_QUESTION,
            f"#{item.number} carries no open needs-decision question, so `decision answer` answers nothing"
            + (f"; it is labelled `{PLAN_LABEL}`, so answer its plan with `{fix}`" if planned else ""),
            fix,
        )
    if request.own is not None:
        if request.answer is not None:
            raise refuse(Code.BAD_ANSWER, "decision answer takes an option's number or --own, not both")
        extra = sorted(set(given) - {"own"})
        if extra:
            raise refuse(Code.BAD_ANSWER, f"--own takes no {', '.join(f'--{name}' for name in extra)}")
        return f"own: {_line('own', request.own)}"
    if given:
        raise refuse(Code.BAD_ANSWER, f"an option takes no {', '.join(f'--{name}' for name in sorted(given))}")
    if request.answer is None:
        raise refuse(
            Code.MISSING_FLAG,
            "decision answer needs an option's number or --own",
            f"{cli_command()} decision answer {item.number} <option> --by <login>",
        )
    return option_line(question, request.answer, item.number)


def _entity_line(item: Item, request: Request, given: dict[str, str], open_goals: Callable[[], frozenset[str]]) -> str:
    """A plan's, a project's, or an opportunity's answer line, refused for one its reader
    wouldn't count"""
    kind = request.kind
    label = LABELS[kind]
    if not label <= item.labels:
        names = " and ".join(f"`{name}`" for name in sorted(label))
        unplanned = kind is Kind.OPPORTUNITY and OPPORTUNITY_LABEL in item.labels
        raise refuse(
            Code.WRONG_KIND,
            f"#{item.number} isn't labelled {names}, so it is no {kind} and its reader doesn't count the answer"
            + (
                f"; the `{ACCEPTED_LABEL}` label is the maintainer's accept, which no agent adds, so add it by hand"
                if unplanned
                else ""
            ),
            None,
            Next.MAINTAINER if unplanned else Next.YOU,
        )
    verb = request.answer or ""
    if verb not in VERBS[kind]:
        raise refuse(Code.BAD_ANSWER, f"`{verb}` doesn't answer a {kind}; its answers are {', '.join(VERBS[kind])}")
    if "own" in given:
        raise refuse(Code.BAD_ANSWER, "--own answers a needs-decision question, with `decision answer`")
    if request.basis is not None:
        # intake_state.py's readers take the line after the header and read no `Basis:` line
        raise refuse(Code.BAD_ANSWER, "--basis answers a needs-decision question, with `decision answer`")
    _refuse_flags(kind, verb, given)
    if kind is Kind.PLAN:
        return plan_line(item, verb, request)
    if kind is Kind.PROJECT:
        return project_line(item, verb, request)
    return opportunity_line(item, request, open_goals)


def compose(
    item: Item,
    request: Request,
    bot_login: str,
    maintainers: frozenset[str],
    open_goals: Callable[[], frozenset[str]],
) -> Composed:
    """The comment that records the answer, read back by its reader; refused (Refused) for an
    answer the reader wouldn't count, with every independent rule that failed: the maintainer,
    the --note and --relayed-by lines, and the item's answer line (S-143-4). The read-back
    needs them all to pass, so it runs only then"""
    asked = open_asked(item, bot_login)  # #2737: with or without the label
    question = None if asked is None else asked.body
    given = request.flags()
    kind = request.kind
    line: str | None = None
    answering: Refused | None = None
    try:
        line = (
            _question_line(item, request, question, given)
            if kind is Kind.QUESTION
            else _entity_line(item, request, given, open_goals)
        )
    except Refused as exc:
        answering = exc
    found = joined(
        maintainer_refusal(request.by, maintainers),
        _lines(("note", request.note), ("relayed-by", request.relayed_by)),
        answering,
    )
    if found is not None:
        raise found
    assert line is not None  # every refusal above raised
    body = f"Decision by `@{request.by}`, relayed by {_line('relayed-by', request.relayed_by)}\n\n{line}"
    if request.basis is not None:
        body += f"\n\nBasis: {request.basis.value}"  # the grammar's order: after the answer, before Note:
    if request.note is not None:
        body += f"\n\nNote: {_line('note', request.note)}"
    named = asked.database_id if kind is Kind.QUESTION and asked is not None and asked.database_id.isdigit() else None
    if named is not None:
        # #2625: the hidden line naming the question it answers, so the merge gate skips a relay
        # that names another comment; retro.py's parse_relay leaves it out of the grammar
        body += f"\n\n{ANSWERS_LINE.format(id=named)}"
    # the label comes off only after an open question, as shipmill gh's label rule allows (#1312)
    composed = Composed(kind, body, question is not None and DECISION_LABEL in item.labels)
    read_back(item, composed, line, request, bot_login, maintainers)
    if named is not None and _triage().retro_module().parse_relay(marked(body)).answers != named:
        raise refuse(
            Code.UNREAD, f"#{item.number}'s relay doesn't name its question {named} (#2625); nothing was written"
        )
    return composed


def read_back(
    item: Item, composed: Composed, line: str, request: Request, bot_login: str, maintainers: frozenset[str]
) -> None:
    """Refuse a comment its reader wouldn't read as the answer composed (spec 107)"""
    posted = Comment(bot_login, "NONE", marked(composed.body), _after(item))
    if composed.kind is Kind.QUESTION:  # #2737: a relay is read back with or without the label
        ts = _triage()
        every = item.triage_comments([posted])
        comments = [every[i] for i in live_indexes(every, bot_login)]  # D-182: as open_asked reads it
        asked = _asked(comments, bot_login)
        relay = ts.relayed_after(comments, bot_login, asked) if asked is not None else None
        if relay is None or relay[0] != len(comments) - 1:
            raise refuse(
                Code.UNREAD, f"#{item.number}'s label rule doesn't read the comment as a relay; nothing was written"
            )
        refused = ts.relay_refused_to(comments, asked, relay[0])
        if refused is not None:
            raise refuse(
                Code.UNREAD, f"the relay would read `relay not counted: {refused}` (D-93); nothing was written"
            )
        basis = ts.retro_module().parse_relay(posted.body).basis
        if basis != (None if request.basis is None else request.basis.value):
            raise refuse(
                Code.UNREAD,
                f"#{item.number}'s relay reads `Basis: {basis}`, not the one composed (D-93); nothing was written",
            )
    if composed.kind is Kind.QUESTION:
        return
    intake = _intake()
    node = item.node([posted])
    if composed.kind is Kind.PLAN:
        found = intake.plan_answer(node, bot_login, MARKER, maintainers)
        kind = {"send-back": "edit"}.get(request.answer or "", request.answer)
        if found is None or found.kind != kind or intake.PLANS.first_line(found.body) != line:
            raise refuse(
                Code.UNREAD, f"plan #{item.number}'s reader doesn't read `{line}` as its answer; nothing was written"
            )
        return
    if composed.kind is Kind.PROJECT and line.startswith("stop:"):
        if intake.stop_reason(node, bot_login, MARKER, maintainers) != line.removeprefix("stop:").strip():
            raise refuse(Code.UNREAD, f"project #{item.number}'s reader doesn't read the stop; nothing was written")
        return
    answered = intake.relayed_answer(posted_node(posted), bot_login, MARKER, maintainers)
    if answered is None or intake.PLANS.first_line(answered) != line:
        raise refuse(Code.UNREAD, f"#{item.number}'s reader doesn't read `{line}` as the answer; nothing was written")
    if composed.kind is Kind.OPPORTUNITY:
        expected = intake.NEW_GOAL if line == "accept new goal" else line.removeprefix("accept ")
        if intake.accept_goal(node, MARKER, bot_login, maintainers) != expected:
            raise refuse(
                Code.UNREAD, f"opportunity #{item.number}'s reader names no goal from `{line}`; nothing was written"
            )


def posted_node(comment: Comment) -> dict[str, Any]:
    return {
        "author": {"login": comment.login},
        "authorAssociation": comment.association,
        "body": comment.body,
        "createdAt": comment.created_at,
    }


def _after(item: Item) -> str:
    """A time after every comment of the item and now, as the posted comment's would read"""
    times = [item.created_at, *(c.created_at for c in item.comments)]
    newest = max(dt.datetime.fromisoformat(t.replace("Z", "+00:00")) for t in times)
    now = max(newest + dt.timedelta(seconds=1), dt.datetime.now(dt.UTC))
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def read(hub: Hub, number: int) -> tuple[str, Item]:
    """S-143-5: the App's login and the item, a read that fails refused as FAILED"""
    try:
        return hub.viewer(), hub.item(number)
    except ReleaseError as exc:
        raise failed(exc) from None


def post(hub: Hub, item: Item, body: str) -> str:
    """The comment posted through the hub, its URL; a write that fails refused as FAILED"""
    try:
        return hub.comment(item, body)
    except ReleaseError as exc:
        raise failed(exc) from None


def operate(
    request: Request,
    hub: Hub,
    maintainers: frozenset[str],
    open_goals: Callable[[], frozenset[str]],
) -> Done:
    """Spec 143's `decision answer`, `goal-plan answer`, and `project continue|stop`: read the
    item, compose the answer, post it and take needs-decision off; Refused before any write for a
    rule that failed, and FAILED for a read or a write that did"""
    bot_login, item = read(hub, request.number)
    composed = compose(item, request, bot_login, maintainers, open_goals)
    if request.dry_run:
        stays = "stays: no open question" if DECISION_LABEL in item.labels else "not on the item"
        said = (composed.body, f"{DECISION_LABEL}: {'comes off' if composed.unlabel else stays}")
        return Done(None, True, False, composed.body, said)
    url = post(hub, item, composed.body)
    if composed.unlabel:
        try:
            hub.unlabel(item)
        except ReleaseError as exc:
            raise failed(exc, f"the answer is posted at {url}, but {DECISION_LABEL} is still on: {exc}") from None
    return Done(url, False, composed.unlabel, composed.body, (url,))


def run(
    request: Request,
    hub: Hub,
    maintainers: frozenset[str],
    open_goals: Callable[[], frozenset[str]],
    say: Callable[[str], None],
) -> int:
    """operate's text form: the URL, or the comment and the label step with --dry-run"""
    for line in operate(request, hub, maintainers, open_goals).text:
        say(line)
    return 0


# -- spec 143: `decision veto`, D-103's relayed veto ----------------------------------------------

VETO_LINE = "own: veto"  # the answer line; with --text, `own: veto <text>`


@dataclass(frozen=True, slots=True)
class VetoRequest:
    number: int
    by: str  # the maintainer who vetoed, a login the maintainer role resolves
    text: str | None = None  # what instead, one line
    note: str | None = None
    relayed_by: str = AGENT
    dry_run: bool = False


def _vetoable(item: Item, bot_login: str, maintainers: frozenset[str]) -> Refused | None:
    """NO_DECIDED_COMMENT unless the item carries a decided marker by the App or an OWNER,
    MEMBER, or COLLABORATOR that no veto answers yet, as triage_state.py's unhandled_veto reads
    them (D-103); None when it does"""
    ts = _triage()
    comments = item.triage_comments()
    decided = any(
        ts.DECIDED_MARKER.match(ts.first_line(body)) is not None and ts.trusted(author, association, bot_login)
        for author, association, body in comments
    )
    if decided and ts.unhandled_veto(comments, bot_login, maintainers) is None:
        return None
    if decided:
        return refuse(
            Code.NO_DECIDED_COMMENT,
            f"#{item.number}'s decided comment carries a veto no veto-handled comment answers yet, so a second veto "
            "adds nothing (D-103)",
            None,
            Next.GATE,
        )
    asked = open_asked(item, bot_login)  # #2737: with or without the label
    fix = (
        f'{cli_command()} decision answer {item.number} --own "<words>" --by <login>'
        if asked is not None
        else f'{cli_command()} decision note {item.number} --by <login> --text "<choice>"'
    )
    return refuse(
        Code.NO_DECIDED_COMMENT,
        f"#{item.number} carries no decided comment by the App or an OWNER, MEMBER, or COLLABORATOR for a veto to "
        "answer (D-103)" + ("; its open needs-decision question takes the answer" if asked is not None else ""),
        fix,
    )


def compose_veto(item: Item, request: VetoRequest, bot_login: str, maintainers: frozenset[str]) -> str:
    """The veto relay, read back as D-103's veto by triage_state.py's relayed_veto and
    unhandled_veto; refused with every independent rule that failed"""
    found = joined(
        maintainer_refusal(request.by, maintainers),
        _lines(("text", request.text), ("note", request.note), ("relayed-by", request.relayed_by)),
        _vetoable(item, bot_login, maintainers),
    )
    if found is not None:
        raise found
    line = VETO_LINE if request.text is None else f"{VETO_LINE} {_line('text', request.text)}"
    body = f"Decision by `@{request.by}`, relayed by {_line('relayed-by', request.relayed_by)}\n\n{line}"
    if request.note is not None:
        body += f"\n\nNote: {_line('note', request.note)}"
    ts = _triage()
    comments = item.triage_comments([Comment(bot_login, "NONE", marked(body), _after(item))])
    named = ts.relayed_veto(comments[-1], bot_login, maintainers)
    read_as_veto = named is not None and named.lower() == request.by.lower()
    if not read_as_veto or ts.unhandled_veto(comments, bot_login, maintainers) != len(comments) - 1:
        raise refuse(
            Code.UNREAD, f"#{item.number}'s reader doesn't read the relay as a veto (D-103); nothing was written"
        )
    return body


def operate_veto(request: VetoRequest, hub: Hub, maintainers: frozenset[str]) -> Done:
    """Spec 143's `decision veto`: read the item, compose the veto relay, and post it; it moves no
    label"""
    bot_login, item = read(hub, request.number)
    body = compose_veto(item, request, bot_login, maintainers)
    if request.dry_run:
        return Done(None, True, False, body, (body,))
    url = post(hub, item, body)
    return Done(url, False, False, body, (url,))
