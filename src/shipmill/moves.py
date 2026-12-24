"""Spec 108: the lifecycle moves a person makes that answer no item, one command each, entity
then verb: a project head's add, focus, unfocus, and resume, and hold's `held` label beside spec
107's comment.

Each is the maintainer's: the App's relay naming them comes first, in spec 107's form, then the
label, both through `shipmill gh`'s path; a label the repository lacks is created before either
(#1828). The head is read as `intake_state.py --projects` reads
it, so a move its reader wouldn't count, or that would read otherwise than meant, is refused
before any write."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from shipmill import answer, cli_command, item_marks, model, question_family
from shipmill.agent_marker import marked
from shipmill.domain.items import item_text
from shipmill.errors import ReleaseError
from shipmill.label_registry import FOCUS as FOCUS_LABEL
from shipmill.label_registry import HELD as HELD_LABEL
from shipmill.label_registry import OPPORTUNITY as OPPORTUNITY_LABEL
from shipmill.label_registry import PLANNED as PLANNED_LABEL
from shipmill.label_registry import PROJECT as PROJECT_LABEL
from shipmill.label_registry import look
from shipmill.model import HEAD_HOLDER, Holder, ItemRef, Kind
from shipmill.operations import Code, Done, Next, refuse

CHECK_TITLE = "Check: "  # a check issue's title (spec 042, 106)
STOP_DUE = "PROJECT_STOP_DUE"


class Verb(StrEnum):
    ADD = "add"
    FOCUS = "focus"
    UNFOCUS = "unfocus"
    HOLD = "hold"
    RESUME = "resume"


# The relay's line for each move (spec 108's table), and its label step: (add, remove)
LINES: dict[Verb, str] = {
    Verb.ADD: "project",
    Verb.FOCUS: "focus",
    Verb.UNFOCUS: "unfocus",
    Verb.HOLD: "hold",
    Verb.RESUME: "resume",
}
LABELS: dict[Verb, tuple[str | None, str | None]] = {
    Verb.ADD: (PROJECT_LABEL, None),
    Verb.FOCUS: (FOCUS_LABEL, None),
    Verb.UNFOCUS: (None, FOCUS_LABEL),
    Verb.HOLD: (HELD_LABEL, None),
    Verb.RESUME: (None, HELD_LABEL),
}
# Each label a move adds, as it creates it in a repository that lacks it (#1828): (color, description)
LOOKS: dict[str, tuple[str, str]] = {
    name: look(name) for name in (PROJECT_LABEL, FOCUS_LABEL, HELD_LABEL, PLANNED_LABEL)
}  # spec 128: the registry's


class StepFailed(Exception):
    """A step after the first write failed: the CLI exits with gh's code, saying which step and
    the URL of what it wrote (S-108-12)"""

    def __init__(
        self,
        message: str,
        code: int,
        written: str | None = None,
        *,
        touched: tuple[ItemRef, ...] = (),
        wrote: tuple[model.Change, ...] = (),
    ) -> None:
        super().__init__(message)
        self.code = code
        self.written = written  # the relay's URL, when the failed step came after it
        self.touched = touched  # the items written on before it, which the adapter settles (#2934)
        self.wrote = wrote  # spec 158 section 11: the writes made before it, which the adapter applies


@dataclass(frozen=True, slots=True)
class Head:
    """One head as `intake_state.py --projects --json` reads it"""

    number: int
    state: str
    check: int | None
    holder: Holder  # S-152-5: the line's word through model.HEAD_HOLDER, a JSON null as `none`


@dataclass(frozen=True, slots=True)
class Projects:
    """The checkout's heads, and the product's slots under `[agents] projects` (None without it)"""

    heads: dict[int, Head]
    limit: int | None = None
    active: int = 0
    room: int | None = None


def read_projects(out: str) -> Projects:
    """`intake_state.py --projects --json`'s lines: the first line's `projects` slots, and a
    `kind: project` row per head; refused when a line isn't JSON or a row lacks its fields"""
    heads: dict[int, Head] = {}
    slots: dict[str, int] | None = None
    for text in out.splitlines():
        if not text.strip():
            continue
        try:
            line = json.loads(text)
        except json.JSONDecodeError:
            raise ReleaseError(f"intake_state.py --projects printed a line that isn't JSON: {text[:200]!r}") from None
        if not isinstance(line, dict):
            raise ReleaseError(f"intake_state.py --projects printed a line that isn't an object: {text[:200]!r}")
        if "projects" in line and slots is None:
            slots = line["projects"]
        if line.get("kind") != "project":
            continue
        try:
            number, state, check = int(line["number"]), str(line["state"]), line["check"]
            holder = HEAD_HOLDER["none" if line["holder"] is None else line["holder"]]  # S-152-6
        except KeyError, TypeError, ValueError:
            raise ReleaseError(
                f"intake_state.py --projects printed a head without its fields: {text[:200]!r}"
            ) from None
        heads[number] = Head(number, state, None if check is None else int(check), holder)
    if slots is None:
        return Projects(heads)
    try:
        return Projects(heads, int(slots["limit"]), int(slots["active"]), int(slots["room"]))
    except KeyError, TypeError, ValueError:
        raise ReleaseError(f"intake_state.py --projects printed slots without limit, active, room: {slots}") from None


@dataclass(frozen=True, slots=True)
class Request:
    verb: Verb
    number: int
    by: str
    note: str | None = None
    relayed_by: str = answer.AGENT
    dry_run: bool = False


@dataclass(frozen=True, slots=True)
class Step:
    """What a move writes: the relay's body (without the agent marker), whether needs-decision
    comes off (hold answering an idle question, spec 107), and the label it moves"""

    body: str
    unlabel: bool
    add: str | None
    remove: str | None
    close: bool = False  # a decline closes the opportunity as not planned


class Hub(answer.Hub, Protocol):
    def label(self, item: answer.Item, add: str | None, remove: str | None) -> model.Labelled:
        """Add or remove one label through shipmill gh: the label change; StepFailed with gh's code
        when it fails"""
        ...

    def projects(self, bot_login: str) -> Projects:
        """The heads as `intake_state.py --projects --json` reads them"""
        ...

    def close(self, item: answer.Item) -> model.ItemClosed:
        """Close the issue as not planned through shipmill gh: the close; StepFailed with gh's code"""
        ...

    def repo_labels(self) -> frozenset[str]:
        """The names of the repository's labels"""
        ...

    def create_label(self, name: str, color: str, description: str) -> None:
        """Create the label through shipmill gh, one a concurrent run created meanwhile counting
        as made; ReleaseError when it fails, before any other write"""
        ...


def _maintainer(by: str, maintainers: frozenset[str]) -> None:
    if by.lower() not in maintainers:
        names = ", ".join(sorted(maintainers)) or "nobody"
        raise refuse(
            Code.NOT_MAINTAINER,
            f"--by {by} is not the maintainer (`{cli_command()} roles` gives {names}), and no reader counts a relay "
            "naming anyone else (D-68)",
            next=Next.MAINTAINER,
        )


def _relay(item: answer.Item, request: Request, keys: dict[str, object], move: str | None = None) -> str:
    """The move's relay (spec 160 section 2): its marker naming the maintainer, with the answer's
    keys for an opportunity's accept or decline; a project move's word is prose no reader reads"""
    prose = [] if move is None else [f"Move: {move}"]
    if request.note is not None:
        prose.append(f"Note: {answer._line('note', request.note)}")
    return answer.relay_body(item.repo, {"by": request.by, **keys}, prose, request.relayed_by)


def _read_back(
    item: answer.Item, body: str, line: str | None, bot_login: str, maintainers: frozenset[str], by: str
) -> None:
    """Refuse a relay the head's reader wouldn't read as the move's: its marker naming by, and an
    answer's line read by intake as line (a project move's relay carries none)"""
    posted = answer.Comment(bot_login, "NONE", marked(body), answer._after(item))
    relay = question_family.relay(posted.body, item.repo)
    if relay is None or relay.by != by or relay.line != line:
        raise refuse(Code.NOT_READ_BACK, f"#{item.number}'s relay doesn't parse back as the move; nothing was written")
    if line is None:
        return
    intake = answer._intake()
    read = intake.relayed_answer(answer.posted_node(posted), bot_login, answer.MARKER, maintainers, item.repo)
    if read is None or item_text.first_line(read) != line:
        raise refuse(
            Code.NOT_READ_BACK, f"#{item.number}'s reader doesn't read `{line}` as the move; nothing was written"
        )


def compose(
    item: answer.Item,
    request: Request,
    bot_login: str,
    maintainers: frozenset[str],
    projects: Callable[[], Projects],
    is_open: Callable[[int], bool],
) -> Step:
    """The move's writes, refused (ReleaseError) for one its reader wouldn't count; is_open
    reads whether an issue is open (the head's check issue, which intake names closed too)"""
    verb = request.verb
    _maintainer(request.by, maintainers)
    where = f"project {verb}"
    if item.kind is Kind.PULL:
        raise refuse(Code.NOT_THIS_KIND, f"#{item.number} is a pull request; {where} moves an issue")
    if not item.open:
        raise refuse(Code.ITEM_CLOSED, f"#{item.number} is closed, so {where} moves nothing")
    # hold is spec 107's answer too, so it answers a head's idle question; the others refuse one
    if verb is not Verb.HOLD and answer.DECISION_LABEL in item.labels and answer.open_question(item, bot_login):
        raise refuse(
            Code.OPEN_QUESTION,
            f"#{item.number} has an open needs-decision question, which a relay here would answer: answer it with "
            f"`{cli_command()} decision answer {item.number}` first",
            f"{cli_command()} decision answer {item.number} <option> --by {request.by}",
            rule="S-108-3",
        )
    if verb is Verb.ADD:
        if answer.PLAN_LABEL in item.labels:
            raise refuse(
                Code.NOT_THIS_KIND, f"#{item.number} is a goal's plan (`{answer.PLAN_LABEL}`), which is no project head"
            )
        if item.title.startswith(CHECK_TITLE):
            raise refuse(
                Code.NOT_THIS_KIND, f"#{item.number} is a check issue (its title starts `{CHECK_TITLE}`), not a head"
            )
        if PROJECT_LABEL in item.labels:
            raise refuse(Code.NOT_THIS_KIND, f"#{item.number} is labelled `{PROJECT_LABEL}` already")
    else:
        found = projects()
        head = found.heads.get(item.number)
        if head is None:
            raise refuse(
                Code.NOT_THIS_KIND, f"#{item.number} is no project head as `intake_state.py --projects` reads one"
            )
        if head.state == STOP_DUE:
            raise refuse(
                Code.MOVE_CONFLICT, f"project #{item.number} has a stop pending, which a newer relay would lift"
            )
        _labels(item, verb)
        if verb is Verb.RESUME:
            if head.check is None or not is_open(head.check):
                raise refuse(
                    Code.MOVE_CONFLICT,
                    f"project #{item.number} has no open check issue, so it would not read active: file it with "
                    f"`{cli_command()} project check {item.number}` first",
                )
            if found.room == 0:
                raise refuse(
                    Code.MOVE_CONFLICT,
                    f"no slot is free under [agents] projects ({found.active} of {found.limit} active), so "
                    f"#{item.number} starts in its turn",
                )
    add, remove = LABELS[verb]
    if verb is Verb.HOLD:  # spec 107's comment, which takes needs-decision off an idle question it answers
        held = answer.Request(
            answer.Kind.PROJECT,
            request.number,
            verb.value,
            request.by,
            note=request.note,
            relayed_by=request.relayed_by,
        )
        composed = answer.compose(item, held, bot_login, maintainers, lambda: frozenset())
        return Step(composed.body, composed.unlabel, add, remove)
    body = _relay(item, request, {}, LINES[verb])
    _read_back(item, body, None, bot_login, maintainers, request.by)
    return Step(body, False, add, remove)


def _labels(item: answer.Item, verb: Verb) -> None:
    if verb is Verb.FOCUS and FOCUS_LABEL in item.labels:
        raise refuse(Code.MOVE_CONFLICT, f"project #{item.number} is in focus already")
    if verb is Verb.UNFOCUS and FOCUS_LABEL not in item.labels:
        raise refuse(
            Code.MOVE_CONFLICT, f"project #{item.number} isn't labelled `{FOCUS_LABEL}`, so it has no focus to take off"
        )
    if verb is Verb.HOLD and HELD_LABEL in item.labels:
        raise refuse(Code.MOVE_CONFLICT, f"project #{item.number} is labelled `{HELD_LABEL}` already")
    if verb is Verb.RESUME and HELD_LABEL not in item.labels:
        raise refuse(
            Code.MOVE_CONFLICT, f"project #{item.number} isn't labelled `{HELD_LABEL}`, so there is no hold to lift"
        )


def _next_step(step: Step) -> str:
    if step.close:
        return "close: as not planned"
    if step.add is not None:
        return f"label: add `{step.add}`"
    if step.remove is not None:
        return f"label: remove `{step.remove}`"
    return "nothing more"


def run(request: Request, hub: Hub, maintainers: frozenset[str], say: Callable[[str], None]) -> Done:
    """Read the item, compose the move, post the relay, then move its label; print the URL"""
    bot_login = hub.viewer()
    item = hub.item(request.number)
    step = compose(
        item, request, bot_login, maintainers, lambda: hub.projects(bot_login), lambda number: hub.item(number).open
    )
    return write(step, item, hub, request.dry_run, say)


def write(step: Step, item: answer.Item, hub: Hub, dry_run: bool, say: Callable[[str], None]) -> Done:
    """Create the label the move adds when the repository lacks it (#1828), then post the relay,
    then take needs-decision off when it answered a question, then the label or the close; with
    dry_run print each step and write nothing"""
    names = model.Labels.of(hub.repo_labels()) if step.add is not None else model.Labels()
    missing = step.add if step.add is not None and step.add not in names else None  # GitHub ignores case
    if dry_run:
        lines = [f"label: create `{missing}`"] if missing is not None else []
        lines.append(step.body)
        if step.unlabel:
            lines.append(f"{answer.DECISION_LABEL}: comes off")
        lines.append(_next_step(step))
        for line in lines:
            say(line)
        return Done(None, True, step.unlabel, tuple(lines), touched=())
    if missing is not None:  # before the relay, so a label it can't make writes nothing
        hub.create_label(missing, *LOOKS[missing])
    posted = hub.comment(item, step.body)
    url = posted.url
    touched = (ItemRef(hub.repo, item.number),)
    wrote: list[model.Change] = [posted]
    try:
        if step.unlabel:
            wrote.append(hub.unlabel(item))
        if step.close:
            wrote.append(hub.close(item))
        elif step.add is not None or step.remove is not None:
            wrote.append(hub.label(item, step.add, step.remove))
    except StepFailed as exc:
        raise StepFailed(
            f"the relay is posted at {url}, but {_next_step(step)} failed: {exc}",
            exc.code,
            url,
            touched=touched,
            wrote=tuple(wrote),
        ) from None
    except ReleaseError as exc:
        raise StepFailed(
            f"the relay is posted at {url}, but the next step failed: {exc}",
            2,
            url,
            touched=touched,
            wrote=tuple(wrote),
        ) from None
    say(url)
    return Done(url, False, step.unlabel, touched=touched, wrote=tuple(wrote))


# -- `project check` (S-108-5, S-108-6): the session's own step of a start, no relay


@dataclass(frozen=True, slots=True)
class CheckRequest:
    number: int
    title: str
    check: str  # the text of --check-file
    cleanup: str | None = None  # the text of --cleanup-file
    dry_run: bool = False


@dataclass(frozen=True, slots=True)
class CheckIssue:
    title: str
    body: str


class CheckHub(answer.Hub, Protocol):
    def projects(self, bot_login: str) -> Projects: ...

    def create(self, title: str, body: str) -> str:
        """Open an issue through shipmill gh; its URL"""
        ...

    def link_child(self, head: int, child: int) -> None:
        """Link child as head's sub-issue, as `shipmill link #head --child #child` does;
        StepFailed with its code when it fails"""
        ...


def _text(name: str, value: str) -> str:
    text = value.strip()
    if not text:
        raise refuse(Code.BAD_ARGUMENTS, f"project check's {name} is empty; a check issue needs its {name}")
    return text


def compose_check(
    item: answer.Item,
    request: CheckRequest,
    bot_login: str,
    projects: Callable[[], Projects],
    is_open: Callable[[int], bool],
) -> CheckIssue:
    """The check issue to file, refused (ReleaseError) for one the head's reader wouldn't count"""
    title = _text("--title", request.title)
    if "\n" in title or "\r" in title:
        raise refuse(Code.BAD_ARGUMENTS, "project check's --title holds several lines; a title is one line")
    check = _text("--check-file", request.check)
    if item.kind is Kind.PULL or not item.open:
        raise refuse(
            Code.NOT_THIS_KIND,
            f"#{item.number} is {'a pull request' if item.kind is Kind.PULL else 'closed'}, so it gets no check issue",
        )
    head = projects().heads.get(item.number)
    if head is None:
        raise refuse(Code.NOT_THIS_KIND, f"#{item.number} is no project head as `intake_state.py --projects` reads one")
    if head.state == STOP_DUE:
        raise refuse(Code.MOVE_CONFLICT, f"project #{item.number} has a stop pending, so it gets no check issue")
    if head.check is not None and is_open(head.check):
        raise refuse(Code.MOVE_CONFLICT, f"project #{item.number} has an open check issue already, #{head.check}")
    body = f"{item_marks.pair(item_marks.HOME, check=True)}\n\n## Check\n\n{check}\n"  # spec 160: its pair
    if request.cleanup is not None:
        body += f"\n## Cleanup\n\n{_text('--cleanup-file', request.cleanup)}\n"
    found = CheckIssue(f"{CHECK_TITLE}{title}", body)
    sub = {"title": found.title, "body": marked(found.body)}  # as shipmill gh files it
    if not answer._intake().is_check(sub):
        raise refuse(
            Code.NOT_READ_BACK, f"intake_state.py doesn't read `{found.title}` as a check issue; nothing was written"
        )
    return found


def run_check(request: CheckRequest, hub: CheckHub, say: Callable[[str], None]) -> int:
    """Read the head, file its check issue, then link it as the head's sub-issue; print its URL"""
    bot_login = hub.viewer()
    item = hub.item(request.number)
    found = compose_check(
        item, request, bot_login, lambda: hub.projects(bot_login), lambda number: hub.item(number).open
    )
    if request.dry_run:
        say(f"issue: {found.title}")
        say(found.body.rstrip("\n"))
        say(f"link: #{request.number} --child the new issue")
        return 0
    url = hub.create(found.title, found.body)
    number = url.rstrip("/").rsplit("/", 1)[-1]
    if not number.isdigit():
        raise StepFailed(f"gh issue create printed {url!r}, no issue URL, so the check issue can't be linked", 1)
    try:
        hub.link_child(request.number, int(number))
    except StepFailed as exc:
        raise StepFailed(
            f"the check issue is open at {url}, but linking it to #{request.number} failed: {exc}", exc.code
        ) from None
    say(url)
    return 0


# -- opportunity moves (S-108-7 to S-108-9): the maintainer's accept and decline (D-115), on
# OPPORTUNITY_LABEL and PLANNED_LABEL, imported above


@dataclass(frozen=True, slots=True)
class OpportunityRequest:
    verb: str  # accept or decline
    number: int
    by: str
    goal: str | None = None
    reason: str | None = None
    note: str | None = None
    relayed_by: str = answer.AGENT
    dry_run: bool = False


def compose_opportunity(
    item: answer.Item,
    request: OpportunityRequest,
    bot_login: str,
    maintainers: frozenset[str],
    open_goals: Callable[[], frozenset[str]],
) -> Step:
    """The opportunity move's writes, refused (ReleaseError) for one its reader wouldn't count"""
    _maintainer(request.by, maintainers)
    where = f"opportunity {request.verb}"
    if OPPORTUNITY_LABEL not in item.labels:
        raise refuse(
            Code.NOT_THIS_KIND, f"#{item.number} isn't labelled `{OPPORTUNITY_LABEL}`, so {where} moves nothing"
        )
    if item.kind is Kind.PULL or not item.open:
        what = "a pull request" if item.kind is Kind.PULL else "closed"
        raise refuse(Code.NOT_THIS_KIND, f"#{item.number} is {what}, so {where} moves nothing")
    planned = PLANNED_LABEL in item.labels
    accepted = answer.Request(
        answer.Kind.OPPORTUNITY,
        item.number,
        "accept",
        request.by,
        goal=request.goal,
        note=request.note,
        relayed_by=request.relayed_by,
    )
    if request.verb == "accept" and planned:  # spec 107's: the goal of an opportunity accepted already
        composed = answer.compose(item, accepted, bot_login, maintainers, open_goals)
        return Step(composed.body, composed.unlabel, None, None)
    if answer.DECISION_LABEL in item.labels and answer.open_question(item, bot_login):
        raise refuse(
            Code.OPEN_QUESTION,
            f"#{item.number} has an open needs-decision question, which a relay here would answer: answer it with "
            f"`{cli_command()} decision answer {item.number}` first",
            f"{cli_command()} decision answer {item.number} <option> --by {request.by}",
            rule="S-108-8",
        )
    relay = Request(Verb.ADD, item.number, request.by, request.note, request.relayed_by)
    intake = answer._intake()
    if request.verb == "accept":
        line = answer.opportunity_line(item, accepted, open_goals)
        keys = answer.relay_keys(answer.Kind.OPPORTUNITY, "accept", accepted, line)
        body = _relay(item, relay, {k: v for k, v in keys.items() if k != "by"})
        _read_back(item, body, line, bot_login, maintainers, request.by)
        posted = answer.Comment(bot_login, "NONE", marked(body), answer._after(item))
        expected = intake.NEW_GOAL if line == "accept new goal" else line.removeprefix("accept ")
        if intake.accept_goal(item.node([posted]), answer.MARKER, bot_login, maintainers) != expected:
            raise refuse(
                Code.NOT_READ_BACK,
                f"opportunity #{item.number}'s reader names no goal from `{line}`; nothing was written",
            )
        return Step(body, False, PLANNED_LABEL, None)
    if planned:
        raise refuse(
            Code.MOVE_CONFLICT,
            f"opportunity #{item.number} is accepted (`{PLANNED_LABEL}`): stop its project instead, with "
            f"`{cli_command()} project stop`",
        )
    if request.reason is None:
        raise refuse(
            Code.BAD_ARGUMENTS, "opportunity decline needs --reason, which intake keeps as why it was declined"
        )
    reason = answer._line("reason", request.reason)
    line = f"decline: {reason}"
    body = _relay(item, relay, {"answer": "decline", "reason": reason})
    _read_back(item, body, line, bot_login, maintainers, request.by)
    when = answer._after(item)
    posted = answer.Comment(bot_login, "NONE", marked(body), when)
    closed = {**item.node([posted]), "closedAt": when}
    if intake.decline_reason(closed, answer.MARKER, bot_login) != reason:
        raise refuse(
            Code.NOT_READ_BACK,
            f"opportunity #{item.number}'s reader doesn't read `{reason}` as its reason: it takes the oldest comment "
            "of the hour before the close, so a newer one there would be read instead; nothing was written",
        )
    return Step(body, False, None, None, close=True)


def run_opportunity(
    request: OpportunityRequest,
    hub: Hub,
    maintainers: frozenset[str],
    open_goals: Callable[[], frozenset[str]],
    say: Callable[[str], None],
) -> Done:
    """Read the opportunity, compose the move, post the relay, then add `planned` or close it"""
    bot_login = hub.viewer()
    item = hub.item(request.number)
    step = compose_opportunity(item, request, bot_login, maintainers, open_goals)
    return write(step, item, hub, request.dry_run, say)
