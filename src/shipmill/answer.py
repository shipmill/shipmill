"""Spec 107: `shipmill decision answer`, `goal-plan answer`, `project`, and `opportunity accept`
write the maintainer's answer a session heard, in the form the item's reader counts, as
`shipmill gh` writes, and remove `needs-decision` when it is on.

The item picks the reader: an open needs-decision question (triage_state.py, pr_gate.py and the
retro), a plan (`goal-plan`, intake_state.py's plan answer, specs 096 and 098), a project head
(`project`, its stop, spec 106), or an accepted opportunity (`opportunity` and `planned`, its
goal, spec 106). The comment opens with one `relay` marker under its visible line (spec 160
section 2, Relayed answers): `by`, and for a question the comment it answers (`question`, #2625),
the option taken or `own`, and `basis` (#1920); for a plan, a project or an opportunity the
answer's word and the keys beside it, the command's flags as given. Under it stands prose no
reader reads: who relayed it, the option's text or the person's own words, and `Note:`. Before
any write, the comment is read back by the reader that will count it, so a drift fails here."""

import datetime as dt
import importlib
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from types import ModuleType
from typing import Any, Protocol

from shipmill import cli_command, item_rules, marker_text, model, question_family
from shipmill.agent_marker import marked
from shipmill.decision_label import _asked, _settled_by, live_indexes
from shipmill.domain.items import item_text
from shipmill.errors import ReleaseError
from shipmill.label_registry import GOAL_PLAN, NEEDS_DECISION, OPPORTUNITY, PLANNED, PROJECT
from shipmill.model import ItemRef
from shipmill.model import Kind as ItemKind
from shipmill.operations import Code, Done, Next, Refusal, Written, collect, refuse
from shipmill.state import triage

# The labels' names are the registry's (spec 128)
DECISION_LABEL = NEEDS_DECISION
PLAN_LABEL = GOAL_PLAN
PROJECT_LABEL = PROJECT
OPPORTUNITY_LABEL = OPPORTUNITY
ACCEPTED_LABEL = PLANNED
MARKER = "Triage:"  # intake_state.py's default --marker, the prefix of a triage comment
AGENT = "Claude Code"
NEW_GOAL = "new"  # `--goal new`: `accept new goal`
# The plan answer line this command composes, checked before it is relayed (specs 096, 098): its
# own line, never a person's prose, so its check stays here, with its one writer (spec 160 section
# 4); the reader reads the relay's keys alone. An accept is `accept`, `accept W-1, W-3` or
# `accept except W-2`; a hold names one condition, a date, #N, owner/repo#N or release
ACCEPT_INPUT = re.compile(r"^accept(?!\w)", re.IGNORECASE)
EXCEPT_WORD = "except"
ID_SHAPE = re.compile(r"^w-[0-9]+$", re.IGNORECASE)
ID_SEPARATORS = re.compile(r"[\s,]+")
HOLD_INPUT_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
HOLD_ITEM = re.compile(r"^(?:[\w.-]+/[\w.-]+)?#[1-9][0-9]*$")


class Kind(StrEnum):
    QUESTION = "decision"
    PLAN = "goal-plan"
    PROJECT = "project"
    OPPORTUNITY = "opportunity"


class Basis(StrEnum):
    """What the relay marker's `basis` records (D-93): the user answered this item, a round of
    several, or by a standing approval"""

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


def _intake() -> ModuleType:
    """intake_state.py's logic, the package's shipmill.state.intake (S-148-6): imported on first
    use, as the script was loaded, and never from a file"""
    return importlib.import_module("shipmill.state.intake")


@dataclass(frozen=True, slots=True)
class Comment:
    login: str  # as REST spells it, a Bot's with "[bot]"
    association: str
    body: str
    created_at: str  # ISO 8601, as GitHub writes it
    database_id: str = ""  # #2625: REST's id, which a relay's `question` names; "" when unread
    updated_at: str = ""  # REST's updated_at, its edit time a reading binds to (spec 160); "" when unread


@dataclass(frozen=True, slots=True)
class Item:
    number: int
    kind: ItemKind  # S-153-2
    open: bool
    labels: model.Labels
    body: str
    created_at: str
    comments: tuple[Comment, ...]
    title: str = ""  # spec 108: a check issue's title starts `Check: `
    # the item's repo, owner/name, against which a relay's `item=#N` is written and read; a test's
    # item is the question family's placeholder
    repo: str = question_family.REPO
    # #3067: the body's author as REST spells it (a Bot's with "[bot]") and its association, which
    # tell shipmill's own body (D-62); "" when unread, which reads as a person's
    author: str = ""
    association: str = ""

    def triage_comments(self, bot_login: str | None, extra: Iterable[Comment] = ()) -> list[item_rules.Comment]:
        """The comments as triage_state.py reads them, each with the reading bound to it (spec 160
        section 3) where the read gave its id"""
        return item_rules.comment_tuples(self.node(extra), bot_login)

    def node(self, extra: Iterable[Comment] = ()) -> dict[str, Any]:
        """The item as intake_state.py reads an issue from GraphQL"""
        return {
            "number": self.number,
            "url": f"https://github.com/{self.repo}/issues/{self.number}",
            "body": self.body,
            "createdAt": self.created_at,
            "author": {
                "login": self.author.removesuffix("[bot]"),
                "__typename": "Bot" if self.author.endswith("[bot]") else "User",
            },
            "authorAssociation": self.association or "NONE",
            "comments": {
                "nodes": [
                    {
                        "author": {
                            "login": c.login.removesuffix("[bot]"),
                            "__typename": "Bot" if c.login.endswith("[bot]") else "User",
                        },
                        "authorAssociation": c.association,
                        "body": c.body,
                        "createdAt": c.created_at,
                        # spec 160 section 3: the id and edit time a reading binds to, where the read gave them
                        **({"databaseId": int(c.database_id)} if c.database_id.isdigit() else {}),
                        **({"lastEditedAt": c.updated_at} if c.updated_at not in ("", c.created_at) else {}),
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
            raise ReleaseError(f"basis {self.basis!r} is not one of {', '.join(Basis)}")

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
    @property
    def repo(self) -> str:
        """The item's repo, owner/name, that the operations name in `Done.touched`"""
        ...

    def viewer(self) -> str:
        """The login shipmill gh writes as: the App's bot, or the host's"""
        ...

    def item(self, number: int) -> Item: ...

    def comment(self, item: Item, body: str) -> model.Commented:
        """Post body on the item through shipmill gh: the comment, as GitHub's answer gives it
        (spec 158 section 11), its URL among it"""
        ...

    def unlabel(self, item: Item) -> model.Labelled:
        """Remove needs-decision through shipmill gh: the label change"""
        ...


def _line(name: str, value: str) -> str:
    """A one-line value of a flag, stripped; refused when empty or on several lines"""
    text = value.strip()
    if not text:
        raise refuse(Code.BAD_ARGUMENTS, f"answer's --{name} is empty; give the text on one line", rule="S-107-3")
    if "\n" in text or "\r" in text:
        raise refuse(
            Code.BAD_ARGUMENTS,
            f"answer's --{name} holds several lines; a reader reads one, so give it on one line",
            rule="S-107-3",
        )
    return text


def open_asked(item: Item, bot_login: str) -> Comment | None:
    """The item's newest needs-decision question when nothing answers or touches it yet, as
    `shipmill gh`'s label rule reads it (#1312, #1331), each withdrawn question left out as every
    reader leaves it out (`live_indexes`, D-182); None otherwise. The needs-decision label is no
    part of it: the question comment and what follows it are the one source (#2737)"""
    every = item.triage_comments(bot_login)
    kept = live_indexes(every, bot_login)
    comments = [every[i] for i in kept]
    asked = _asked(comments, bot_login)
    if asked is None or _settled_by(comments, bot_login, asked) is not None:
        return None
    return item.comments[kept[asked]]


def open_question(item: Item, bot_login: str) -> str | None:
    """The body of open_asked's question; None without one"""
    asked = open_asked(item, bot_login)
    return None if asked is None else asked.body


def option_line(question: str, number: str) -> str:
    """`<k>. <the option's name as listed>`, for an option the question lists; refused otherwise"""
    rt = triage.retro_module()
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
            Code.NO_SUCH_OPTION,
            f"the question lists no option {number} (its options: {options}); give one it lists or --own",
        )
    return f"{int(number)}. {listed[int(number)]}"


def _refuse_flags(kind: Kind, verb: str, given: dict[str, str]) -> None:
    allowed = _FLAGS[(kind, verb)]
    extra = sorted(set(given) - allowed)
    if extra:
        flags = ", ".join(f"--{name}" for name in extra)
        raise refuse(Code.BAD_ARGUMENTS, f"{verb} on a {kind} takes no {flags}")


def _ids(value: str) -> str:
    """`W-1,W-3` written as the accept writes them, `W-1, W-3`"""
    parts = [part.strip() for part in value.replace(" ", ",").split(",") if part.strip()]
    if not parts:
        raise refuse(Code.BAD_ARGUMENTS, "answer accept's item list is empty; name the plan's Work ids, as W-1,W-3")
    return ", ".join(parts)


def accept_problem(first: str, ids: tuple[str, ...]) -> str | None:
    """The rule an accept line breaks read against the plan's Work ids (any case, ids separated by
    commas, spaces or both, an optional final period); None for a clear accept"""
    rest = ACCEPT_INPUT.sub("", first.strip(), count=1).strip()
    if rest.endswith("."):
        rest = rest[:-1].rstrip()
    if not rest:
        return None
    tokens = [t for t in ID_SEPARATORS.split(rest) if t]
    excepting = bool(tokens) and tokens[0].lower() == EXCEPT_WORD
    named: list[str] = []
    for token in tokens[1:] if excepting else tokens:
        if token.lower() == EXCEPT_WORD:
            return "words past the ids" if excepting else "both a kept and a dropped list"
        if not ID_SHAPE.match(token):
            return "words past the ids"
        ident = "W-" + token[2:]
        if ident not in ids:
            return f"{ident} is not in the plan"
        if ident in named:
            return f"{ident} is named twice"
        named.append(ident)
    if not named:
        return "no item named"
    if not any((i in named) != excepting for i in ids):
        return "drops every item"
    return None


def hold_reads(until: str) -> bool:
    """Whether a hold's --until names one wake condition: a date YYYY-MM-DD, #N, owner/repo#N or
    release, any case, an optional final period"""
    rest = until.strip().removesuffix(".").rstrip()
    if rest.casefold() == "release":
        return True
    if HOLD_INPUT_DATE.match(rest):
        try:
            dt.date.fromisoformat(rest)
        except ValueError:
            return False
        return True
    return HOLD_ITEM.match(rest) is not None


def plan_line(item: Item, verb: str, request: Request, bot_login: str | None = None) -> str:
    """The plan answer's line (specs 096, 098); refused for one intake_state.py wouldn't count"""
    if not item.open:
        raise refuse(Code.ITEM_CLOSED, f"plan #{item.number} is closed, so no answer moves it", rule="S-107-8")
    if verb == "accept":
        if request.only is not None and request.excepted is not None:
            raise refuse(Code.BAD_ARGUMENTS, "goal-plan answer accept takes --only or --except, not both")
        line = "accept"
        if request.only is not None:
            line = f"accept {_ids(request.only)}"
        elif request.excepted is not None:
            line = f"accept except {_ids(request.excepted)}"
        plan = _intake().plan_pair(item.node(), bot_login)  # #3067: in shipmill's own body alone
        if plan is None:
            raise refuse(
                Code.UNCLEAR_ANSWER,
                f"plan #{item.number}'s body opens with no plan pair of shipmill's own (spec 160, D-62), so its"
                " reader reads no plan to accept",
            )
        problem = accept_problem(line, plan.work)
        if problem is not None:
            raise refuse(Code.UNCLEAR_ANSWER, f"`{line}` is an unclear accept of plan #{item.number}: {problem}")
        return line
    if verb == "hold":
        if request.until is None:
            raise refuse(
                Code.BAD_ARGUMENTS,
                "goal-plan answer hold needs --until: a date YYYY-MM-DD, #N, owner/repo#N, or release",
            )
        line = f"hold until {_line('until', request.until)}"
        if not hold_reads(_line("until", request.until)):
            raise refuse(
                Code.UNCLEAR_ANSWER,
                f"--until {request.until!r} is not one wake condition; give a date YYYY-MM-DD, #N, owner/repo#N, "
                "or release (spec 098)",
            )
        return line
    if request.reason is None:
        raise refuse(Code.BAD_ARGUMENTS, f"goal-plan answer {verb} needs --reason")
    reason = _line("reason", request.reason)
    # a send-back is answer=edit, whatever its reason says: the reader reads the relay's keys,
    # never its line (spec 160 section 2, #2982's F-2)
    return f"decline: {reason}" if verb == "decline" else reason


def project_line(item: Item, verb: str, request: Request) -> str:
    if not item.open:
        raise refuse(Code.ITEM_CLOSED, f"project #{item.number} is closed, so no answer moves it", rule="S-107-8")
    if verb != "stop":
        return verb
    if request.reason is None:
        raise refuse(Code.BAD_ARGUMENTS, "project stop needs --reason, which its stop record gives (spec 106)")
    return f"stop: {_line('reason', request.reason)}"


def opportunity_line(item: Item, request: Request, open_goals: Callable[[], frozenset[str]]) -> str:
    if request.goal is None:
        raise refuse(Code.BAD_ARGUMENTS, "opportunity accept needs the goal it serves, G-<n>, or `new` for a new goal")
    goal = _line("goal", request.goal)
    if goal.casefold() == NEW_GOAL:
        return "accept new goal"
    goal = goal.upper()
    if goal not in open_goals():
        raise refuse(
            Code.GOAL_NOT_OPEN,
            f"{goal} is no open goal of kind goal nor standing measure in the direction (a goal of no kind, a met "
            "or dropped goal, or an id it lacks), so the opportunity would read NEEDS_GOAL",
        )
    return f"accept {goal}"


def not_maintainer(by: str, maintainers: frozenset[str], why: str) -> Refusal | None:
    """NOT_MAINTAINER for a --by the maintainer role doesn't resolve (D-68); None otherwise"""
    if by.lower() in maintainers:
        return None
    names = ", ".join(sorted(maintainers)) or "nobody"
    return Refusal(
        Code.NOT_MAINTAINER,
        f"--by {by} is not the maintainer (`{cli_command()} roles` gives {names}), and {why} (D-68)",
        None,
        Next.MAINTAINER,
    )


def legacy_texts(item: Item, bot_login: str) -> list[Comment]:
    """#3054, D-199: the item's comments by ``bot_login`` that are legacy texts (`model.is_legacy`),
    such as a question a shipmill older than the marker grammar still writes, which every reader
    reads as nothing; `decision answer` names them rather than pointing to a note"""
    found: list[Comment] = []
    for c in item.comments:
        if c.login != bot_login:
            continue
        created = dt.datetime.fromisoformat(c.created_at)
        edited = dt.datetime.fromisoformat(c.updated_at) if c.updated_at not in ("", c.created_at) else None
        author = model.Author(c.login, model.Association(c.association), c.login.endswith("[bot]"))
        parsed = marker_text.parse(c.body, author, created, item.repo, app=bot_login)
        marks = [m for m in parsed if isinstance(m, model.Marker)]
        if marker_text.own(c.body, author, bot_login) and model.is_legacy(True, marks, created, edited):
            found.append(c)
    return found


def _entity(item: Item, request: Request, question: str | None, bot_login: str) -> Refusal | None:
    """The refusal for an item that isn't what the command answers: no open question for
    `decision answer`, the entity's label missing for the others; None when it is"""
    if request.kind is Kind.QUESTION:
        if question is not None:
            return None
        said = f"#{item.number} carries no open needs-decision question, so `decision answer` answers nothing"
        old = legacy_texts(item, bot_login)
        if old:
            ids = ", ".join(c.database_id or c.created_at for c in old)
            fix = f'{cli_command()} decision ask {item.number} --to {request.by} --question "<the question>"'
            return Refusal(
                Code.NO_OPEN_QUESTION,
                f"{said} shipmill reads: comment {ids} of shipmill's own is a legacy text, written by a shipmill"
                " older than its marker grammar (0.337.0), which every reader reads as nothing (D-199), so a"
                " question there isn't read; ask it again through this release",
                fix,
                rule="S-107-3",
            )
        if PLAN_LABEL in item.labels:
            fix = f"{cli_command()} goal-plan answer {item.number} {'|'.join(VERBS[Kind.PLAN])} --by {request.by}"
            return Refusal(
                Code.NO_OPEN_QUESTION,
                f"{said}; it is labelled `{PLAN_LABEL}`, so answer its plan with `{fix}`",
                fix,
                rule="S-107-3",
            )
        return Refusal(
            Code.NO_OPEN_QUESTION,
            said,
            f'{cli_command()} decision note {item.number} --by {request.by} --text "<choice>"',
            rule="S-107-3",
        )
    label = LABELS[request.kind]
    if all(name in item.labels for name in label):
        return None
    names = " and ".join(f"`{name}`" for name in sorted(label))
    return Refusal(
        Code.NOT_THIS_KIND,
        f"#{item.number} isn't labelled {names}, so it is no {request.kind} and its reader doesn't count the answer"
        + (
            f"; the `{ACCEPTED_LABEL}` label is the maintainer's accept, which no agent adds, so add it by hand"
            if request.kind is Kind.OPPORTUNITY and OPPORTUNITY_LABEL in item.labels
            else ""
        ),
        None,
        Next.MAINTAINER if request.kind is Kind.OPPORTUNITY and OPPORTUNITY_LABEL in item.labels else Next.YOU,
    )


def _hold_keys(until: str) -> dict[str, object]:
    """A plan hold's one wake condition as the relay's keys (spec 160 section 2): `until=<date>`,
    `item=<ref>` or `release=yes`; the line plan_line checked already reads as exactly one"""
    rest = until.strip().removesuffix(".").rstrip()
    if rest.casefold() == "release":
        return {"release": True}
    if len(rest) == 10 and rest[4] == "-" and rest[7] == "-":
        return {"until": rest}
    return {"item": rest}


def relay_keys(kind: Kind, verb: str, request: Request, line: str) -> dict[str, object]:
    """The relay marker's keys for a plan's, project's or opportunity's answer whose line
    plan_line, project_line or opportunity_line gave (spec 160 section 2, Relayed answers)"""
    keys: dict[str, object] = {"by": request.by}
    if kind is Kind.PLAN:
        word = {"send-back": "edit"}.get(verb, verb)
        keys["answer"] = word
        if verb == "accept":
            if request.only is not None:
                keys["works"] = _ids(request.only).split(", ")
            elif request.excepted is not None:
                keys["except"] = _ids(request.excepted).split(", ")
        elif verb == "hold":
            keys |= _hold_keys(_line("until", request.until or ""))
        else:
            keys["reason"] = _line("reason", request.reason or "")
    elif kind is Kind.PROJECT:
        keys["answer"] = verb
        if verb == "stop":
            keys["reason"] = _line("reason", request.reason or "")
    else:
        keys["answer"] = "accept"
        if line == "accept new goal":
            keys["new_goal"] = True
        else:
            keys["goal"] = line.removeprefix("accept ")
    return keys


def relay_body(repo: str, keys: dict[str, object], prose: list[str], relayed_by: str) -> str:
    """A relay's comment (spec 160 section 2): its marker under its visible line, a blank line,
    then the prose no reader reads, the tool that relayed it first"""
    lines = [question_family.relay_pair(repo, **keys), "", f"Relayed by {_line('relayed-by', relayed_by)}.", *prose]
    return "\n".join(lines)


def compose(
    item: Item,
    request: Request,
    bot_login: str,
    maintainers: frozenset[str],
    open_goals: Callable[[], frozenset[str]],
) -> Composed:
    """The comment that records the answer, read back by its reader; refused (ReleaseError)
    for an answer the reader wouldn't count"""
    asked = open_asked(item, bot_login)  # #2737: with or without the label
    question = None if asked is None else asked.body
    given = request.flags()
    kind = request.kind
    collect(
        not_maintainer(request.by, maintainers, "no reader counts a relay naming anyone else"),
        _entity(item, request, question, bot_login),
    )
    keys: dict[str, object] = {"by": request.by}
    prose: list[str] = []
    if kind is Kind.QUESTION:
        assert question is not None and asked is not None  # _entity refused an item with no open question
        if asked.database_id.isdigit():
            keys["question"] = asked.database_id  # #2625: the question it answers
        if request.own is not None:
            if request.answer is not None:
                raise refuse(Code.BAD_ARGUMENTS, "decision answer takes an option's number or --own, not both")
            extra = sorted(set(given) - {"own"})
            if extra:
                raise refuse(Code.BAD_ARGUMENTS, f"--own takes no {', '.join(f'--{name}' for name in extra)}")
            keys["own"] = True
            prose.append(f"Their own answer: {_line('own', request.own)}")
        else:
            if given:
                raise refuse(
                    Code.BAD_ARGUMENTS, f"an option takes no {', '.join(f'--{name}' for name in sorted(given))}"
                )
            if request.answer is None:
                raise refuse(Code.BAD_ARGUMENTS, "decision answer needs an option's number or --own")
            taken = option_line(question, request.answer)
            keys["option"] = int(request.answer)
            prose.append(f"Option {taken}")
        if request.basis is not None:
            keys["basis"] = request.basis.value
    else:
        verb = request.answer or ""
        if verb not in VERBS[kind]:
            raise refuse(
                Code.BAD_ARGUMENTS, f"`{verb}` doesn't answer a {kind}; its answers are {', '.join(VERBS[kind])}"
            )
        if "own" in given:
            raise refuse(Code.BAD_ARGUMENTS, "--own answers a needs-decision question, with `decision answer`")
        if request.basis is not None:
            raise refuse(Code.BAD_ARGUMENTS, "--basis answers a needs-decision question, with `decision answer`")
        _refuse_flags(kind, verb, given)
        if kind is Kind.PLAN:
            line = plan_line(item, verb, request, bot_login)
        elif kind is Kind.PROJECT:
            line = project_line(item, verb, request)
        else:
            line = opportunity_line(item, request, open_goals)
        keys = relay_keys(kind, verb, request, line)
    if request.note is not None:
        prose.append(f"Note: {_line('note', request.note)}")
    body = relay_body(item.repo, keys, prose, request.relayed_by)
    # the label comes off only after an open question, as shipmill gh's label rule allows (#1312)
    composed = Composed(kind, body, question is not None and DECISION_LABEL in item.labels)
    read_back(item, composed, request, bot_login, maintainers)
    return composed


def read_back(item: Item, composed: Composed, request: Request, bot_login: str, maintainers: frozenset[str]) -> None:
    """Refuse a comment its reader wouldn't read as the answer composed (spec 107): its relay
    marker parsed back, then the reader that counts it"""
    posted = Comment(bot_login, "NONE", marked(composed.body), _after(item))
    relay = question_family.relay(posted.body, item.repo)
    if relay is None or relay.by != request.by:
        raise refuse(Code.NOT_READ_BACK, f"#{item.number}'s relay doesn't parse back; nothing was written")
    if composed.kind is Kind.QUESTION:  # #2737: a relay is read back with or without the label
        every = item.triage_comments(bot_login, [posted])
        comments = [every[i] for i in live_indexes(every, bot_login)]  # D-182: as open_asked reads it
        asked = _asked(comments, bot_login)
        found = item_rules.relayed_after(comments, bot_login, asked) if asked is not None else None
        if found is None or asked is None or found[0] != len(comments) - 1:  # found is None whenever asked is
            raise refuse(
                Code.NOT_READ_BACK,
                f"#{item.number}'s label rule doesn't read the comment as a relay; nothing was written",
            )
        refused = item_rules.relay_refused_to(comments, asked, found[0])
        if refused is not None:
            raise refuse(
                Code.NOT_READ_BACK, f"the relay would read `relay not counted: {refused}` (D-93); nothing was written"
            )
        if relay.basis != (None if request.basis is None else request.basis.value):
            raise refuse(
                Code.NOT_READ_BACK,
                f"#{item.number}'s relay reads basis {relay.basis}, not the one composed (D-93); nothing was written",
            )
        return
    line = relay.line
    if line is None:
        raise refuse(Code.NOT_READ_BACK, f"#{item.number}'s relay carries no answer; nothing was written")
    intake = _intake()
    node = item.node([posted])
    if composed.kind is Kind.PLAN:  # read from the relay's keys (spec 160 section 2), as intake reads it
        found_answer = intake.plan_answer(node, bot_login, MARKER, maintainers)
        kind = {"send-back": "edit"}.get(request.answer or "", request.answer)
        if found_answer is None or found_answer.kind != kind or found_answer.body != line:
            raise refuse(
                Code.NOT_READ_BACK,
                f"plan #{item.number}'s reader doesn't read `{line}` as its answer; nothing was written",
            )
        return
    if composed.kind is Kind.PROJECT and relay.answer == "stop":
        if intake.stop_reason(node, bot_login, MARKER, maintainers) != relay.reason:
            raise refuse(
                Code.NOT_READ_BACK, f"project #{item.number}'s reader doesn't read the stop; nothing was written"
            )
        return
    answered = intake.relayed_answer(posted_node(posted), bot_login, MARKER, maintainers, item.repo)
    if answered is None or item_text.first_line(answered) != line:
        raise refuse(
            Code.NOT_READ_BACK, f"#{item.number}'s reader doesn't read `{line}` as the answer; nothing was written"
        )
    if composed.kind is Kind.OPPORTUNITY:
        expected = intake.NEW_GOAL if relay.new_goal else relay.goal
        if intake.accept_goal(node, MARKER, bot_login, maintainers) != expected:
            raise refuse(
                Code.NOT_READ_BACK,
                f"opportunity #{item.number}'s reader names no goal from `{line}`; nothing was written",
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


def run(
    request: Request,
    hub: Hub,
    maintainers: frozenset[str],
    open_goals: Callable[[], frozenset[str]],
    say: Callable[[str], None],
) -> Done:
    """Read the item, compose the answer, post it and take needs-decision off; print the URL"""
    bot_login = hub.viewer()
    item = hub.item(request.number)
    composed = compose(item, request, bot_login, maintainers, open_goals)
    if request.dry_run:
        stays = "stays: no open question" if DECISION_LABEL in item.labels else "not on the item"
        lines = (composed.body, f"{DECISION_LABEL}: {'comes off' if composed.unlabel else stays}")
        for line in lines:
            say(line)
        return Done(None, True, composed.unlabel, lines, touched=())
    posted = hub.comment(item, composed.body)
    url = posted.url
    wrote: tuple[model.Change, ...] = (posted,)
    if composed.unlabel:
        try:
            wrote = (*wrote, hub.unlabel(item))
        except ReleaseError as exc:
            raise Written(
                f"the answer is posted at {url}, but {DECISION_LABEL} is still on: {exc}",
                url,
                touched=(ItemRef(hub.repo, item.number),),
                wrote=wrote,
            ) from None
    say(url)
    return Done(url, False, composed.unlabel, touched=(ItemRef(hub.repo, item.number),), wrote=wrote)
