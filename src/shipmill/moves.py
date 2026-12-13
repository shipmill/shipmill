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

from shipmill import answer, cli_command
from shipmill.agent_marker import marked
from shipmill.errors import ReleaseError
from shipmill.label_registry import FOCUS as FOCUS_LABEL
from shipmill.label_registry import HELD as HELD_LABEL
from shipmill.label_registry import OPPORTUNITY as OPPORTUNITY_LABEL
from shipmill.label_registry import PLANNED as PLANNED_LABEL
from shipmill.label_registry import PROJECT as PROJECT_LABEL
from shipmill.label_registry import look
from shipmill.operations import Code, Done, Refused, failed, joined, refuse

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

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class Head:
    """One head as `intake_state.py --projects --json` reads it"""

    number: int
    state: str
    check: int | None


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
        except KeyError, TypeError, ValueError:
            raise ReleaseError(
                f"intake_state.py --projects printed a head without its fields: {text[:200]!r}"
            ) from None
        heads[number] = Head(number, state, None if check is None else int(check))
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
    def label(self, item: answer.Item, add: str | None, remove: str | None) -> None:
        """Add or remove one label through shipmill gh; StepFailed with gh's code when it fails"""
        ...

    def projects(self, bot_login: str) -> Projects:
        """The heads as `intake_state.py --projects --json` reads them"""
        ...

    def close(self, item: answer.Item) -> None:
        """Close the issue as not planned through shipmill gh; StepFailed with gh's code"""
        ...

    def repo_labels(self) -> frozenset[str]:
        """The names of the repository's labels"""
        ...

    def create_label(self, name: str, color: str, description: str) -> None:
        """Create the label through shipmill gh, one a concurrent run created meanwhile counting
        as made; ReleaseError when it fails, before any other write"""
        ...


def _who(request: Request | OpportunityRequest, maintainers: frozenset[str]) -> Refused | None:
    """The rules a move's request fails whatever its item: the maintainer and its flags' lines"""
    return joined(
        answer.maintainer_refusal(request.by, maintainers),
        answer._lines(("note", request.note), ("relayed-by", request.relayed_by)),
    )


def _first[T](who: Refused | None, check: Callable[[], T]) -> T:
    """Spec 143 (S-143-4): run check, then refuse with who, the request's own refusals, beside
    whatever it refused, so every independent rule that failed is named in one refusal; check's
    answer when nothing is refused"""
    try:
        found = check()
    except Refused as exc:
        raise Refused(*(() if who is None else who.refusals), *exc.refusals) from None
    except ReleaseError:
        if who is not None:  # a refusal with no code yet (a resume's): the maintainer's comes first
            raise who from None
        raise
    if who is not None:
        raise who
    return found


def _question_waits(item: answer.Item) -> Refused:
    return refuse(
        Code.QUESTION_WAITS,
        f"#{item.number} has an open needs-decision question, which a relay here would answer: answer it with "
        f"`decision answer {item.number}` first",
        f"{cli_command()} decision answer {item.number} <option> --by <login>",
    )


def _relay(request: Request, line: str) -> str:
    body = f"Decision by `@{request.by}`, relayed by {answer._line('relayed-by', request.relayed_by)}\n\n{line}"
    if request.note is not None:
        body += f"\n\nNote: {answer._line('note', request.note)}"
    return body


def _read_back(item: answer.Item, body: str, line: str, bot_login: str, maintainers: frozenset[str]) -> None:
    """Refuse a relay the head's reader wouldn't read as the move's line"""
    posted = answer.Comment(bot_login, "NONE", marked(body), answer._after(item))
    intake = answer._intake()
    read = intake.relayed_answer(answer.posted_node(posted), bot_login, answer.MARKER, maintainers)
    if read is None or intake.PLANS.first_line(read) != line:
        raise refuse(Code.UNREAD, f"#{item.number}'s reader doesn't read `{line}` as the move; nothing was written")


def _move_checks(
    item: answer.Item,
    verb: Verb,
    bot_login: str,
    projects: Callable[[], Projects],
    is_open: Callable[[int], bool],
) -> None:
    """The item's rules for a move, refused (Refused) at the first that fails"""
    where = f"project {verb}"
    if item.pull:
        raise refuse(Code.WRONG_KIND, f"#{item.number} is a pull request; {where} moves an issue")
    if not item.open:
        raise refuse(Code.ITEM_CLOSED, f"#{item.number} is closed, so {where} moves nothing")
    # hold is spec 107's answer too, so it answers a head's idle question; the others refuse one
    if verb is not Verb.HOLD and answer.DECISION_LABEL in item.labels and answer.open_question(item, bot_login):
        raise _question_waits(item)
    if verb is Verb.ADD:
        if answer.PLAN_LABEL in item.labels:
            raise refuse(
                Code.WRONG_KIND, f"#{item.number} is a goal's plan (`{answer.PLAN_LABEL}`), which is no project head"
            )
        if item.title.startswith(CHECK_TITLE):
            raise refuse(
                Code.WRONG_KIND, f"#{item.number} is a check issue (its title starts `{CHECK_TITLE}`), not a head"
            )
        if PROJECT_LABEL in item.labels:
            raise refuse(Code.LABELLED_ALREADY, f"#{item.number} is labelled `{PROJECT_LABEL}` already")
        return
    found = projects()
    head = found.heads.get(item.number)
    if head is None:
        raise refuse(Code.NOT_A_HEAD, f"#{item.number} is no project head as `intake_state.py --projects` reads one")
    if head.state == STOP_DUE:
        raise refuse(Code.NOT_A_HEAD, f"project #{item.number} has a stop pending, which a newer relay would lift")
    _labels(item, verb)
    if verb is Verb.RESUME:
        if head.check is None or not is_open(head.check):
            raise ReleaseError(
                f"project #{item.number} has no open check issue, so it would not read active: file it with "
                f"`{cli_command()} project check {item.number}` first"
            )
        if found.room == 0:
            raise ReleaseError(
                f"no slot is free under [agents] projects ({found.active} of {found.limit} active), so "
                f"#{item.number} starts in its turn"
            )


def compose(
    item: answer.Item,
    request: Request,
    bot_login: str,
    maintainers: frozenset[str],
    projects: Callable[[], Projects],
    is_open: Callable[[int], bool],
) -> Step:
    """The move's writes, refused (Refused) for one its reader wouldn't count, the maintainer
    named beside the item's rule (S-143-4); is_open reads whether an issue is open (the head's
    check issue, which intake names closed too)"""
    verb = request.verb
    _first(_who(request, maintainers), lambda: _move_checks(item, verb, bot_login, projects, is_open))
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
    line = LINES[verb]
    body = _relay(request, line)
    _read_back(item, body, line, bot_login, maintainers)
    return Step(body, False, add, remove)


def _labels(item: answer.Item, verb: Verb) -> None:
    if verb is Verb.FOCUS and FOCUS_LABEL in item.labels:
        raise refuse(Code.LABELLED_ALREADY, f"project #{item.number} is in focus already")
    if verb is Verb.UNFOCUS and FOCUS_LABEL not in item.labels:
        raise refuse(
            Code.LABELLED_ALREADY,
            f"project #{item.number} isn't labelled `{FOCUS_LABEL}`, so it has no focus to take off",
        )
    if verb is Verb.HOLD and HELD_LABEL in item.labels:
        raise refuse(Code.LABELLED_ALREADY, f"project #{item.number} is labelled `{HELD_LABEL}` already")
    if verb is Verb.RESUME and HELD_LABEL not in item.labels:
        raise refuse(
            Code.LABELLED_ALREADY,
            f"project #{item.number} isn't labelled `{HELD_LABEL}`, so there is no hold to lift",
        )


def _next_step(step: Step) -> str:
    if step.close:
        return "close: as not planned"
    if step.add is not None:
        return f"label: add `{step.add}`"
    if step.remove is not None:
        return f"label: remove `{step.remove}`"
    return "nothing more"


def _reading[T](call: Callable[[], T]) -> T:
    """call's answer, a GitHub read that fails refused as FAILED (S-143-5)"""
    try:
        return call()
    except ReleaseError as exc:
        raise failed(exc) from None


def operate(request: Request, hub: Hub, maintainers: frozenset[str]) -> Done:
    """Spec 143's `project hold` (and spec 108's other moves): read the item, compose the move,
    post the relay, then move its label"""
    bot_login, item = answer.read(hub, request.number)
    step = compose(
        item,
        request,
        bot_login,
        maintainers,
        lambda: _reading(lambda: hub.projects(bot_login)),
        lambda number: _reading(lambda: hub.item(number)).open,
    )
    return apply(step, item, hub, request.dry_run)


def run(request: Request, hub: Hub, maintainers: frozenset[str], say: Callable[[str], None]) -> int:
    """operate's text form: the URL, or each step with --dry-run"""
    for line in operate(request, hub, maintainers).text:
        say(line)
    return 0


def apply(step: Step, item: answer.Item, hub: Hub, dry_run: bool) -> Done:
    """Create the label the move adds when the repository lacks it (#1828), then post the relay,
    then take needs-decision off when it answered a question, then the label or the close; with
    dry_run each step it would take, writing nothing"""
    names = {name.lower() for name in _reading(hub.repo_labels)} if step.add is not None else set()
    missing = step.add if step.add is not None and step.add.lower() not in names else None  # GitHub ignores case
    if dry_run:
        said = [f"label: create `{missing}`"] if missing is not None else []
        said.append(step.body)
        if step.unlabel:
            said.append(f"{answer.DECISION_LABEL}: comes off")
        said.append(_next_step(step))
        return Done(None, True, False, step.body, tuple(said))
    if missing is not None:  # before the relay, so a label it can't make writes nothing
        _reading(lambda: hub.create_label(missing, *LOOKS[missing]))
    url = answer.post(hub, item, step.body)
    try:
        if step.unlabel:
            hub.unlabel(item)
        if step.close:
            hub.close(item)
        elif step.add is not None or step.remove is not None:
            hub.label(item, step.add, step.remove)
    except StepFailed as exc:
        raise StepFailed(f"the relay is posted at {url}, but {_next_step(step)} failed: {exc}", exc.code) from None
    except ReleaseError as exc:
        raise StepFailed(f"the relay is posted at {url}, but the next step failed: {exc}", 2) from None
    return Done(url, False, step.unlabel, step.body, (url,))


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
        raise ReleaseError(f"project check's {name} is empty; a check issue needs its {name}")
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
        raise ReleaseError("project check's --title holds several lines; a title is one line")
    check = _text("--check-file", request.check)
    if item.pull or not item.open:
        raise ReleaseError(
            f"#{item.number} is {'a pull request' if item.pull else 'closed'}, so it gets no check issue"
        )
    head = projects().heads.get(item.number)
    if head is None:
        raise ReleaseError(f"#{item.number} is no project head as `intake_state.py --projects` reads one")
    if head.state == STOP_DUE:
        raise ReleaseError(f"project #{item.number} has a stop pending, so it gets no check issue")
    if head.check is not None and is_open(head.check):
        raise ReleaseError(f"project #{item.number} has an open check issue already, #{head.check}")
    body = f"## Check\n\n{check}\n"
    if request.cleanup is not None:
        body += f"\n## Cleanup\n\n{_text('--cleanup-file', request.cleanup)}\n"
    found = CheckIssue(f"{CHECK_TITLE}{title}", body)
    sub = {"title": found.title, "body": found.body}
    if not answer._intake().is_check(sub):
        raise ReleaseError(f"intake_state.py doesn't read `{found.title}` as a check issue; nothing was written")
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
    """The opportunity move's writes, refused (Refused) for one its reader wouldn't count, the
    maintainer named beside the item's rule (S-143-4)"""
    accepted = answer.Request(
        answer.Kind.OPPORTUNITY,
        item.number,
        "accept",
        request.by,
        goal=request.goal,
        note=request.note,
        relayed_by=request.relayed_by,
    )
    line = _first(_who(request, maintainers), lambda: _opportunity_line(item, request, accepted, bot_login, open_goals))
    if request.verb == "accept" and PLANNED_LABEL in item.labels:  # spec 107's: the goal of one accepted already
        composed = answer.compose(item, accepted, bot_login, maintainers, open_goals)
        return Step(composed.body, composed.unlabel, None, None)
    relay = Request(Verb.ADD, item.number, request.by, request.note, request.relayed_by)
    intake = answer._intake()
    body = _relay(relay, line)
    _read_back(item, body, line, bot_login, maintainers)
    if request.verb == "accept":
        posted = answer.Comment(bot_login, "NONE", marked(body), answer._after(item))
        expected = intake.NEW_GOAL if line == "accept new goal" else line.removeprefix("accept ")
        if intake.accept_goal(item.node([posted]), answer.MARKER, bot_login, maintainers) != expected:
            raise refuse(
                Code.UNREAD, f"opportunity #{item.number}'s reader names no goal from `{line}`; nothing was written"
            )
        return Step(body, False, PLANNED_LABEL, None)
    reason = line.removeprefix("decline: ")
    when = answer._after(item)
    posted = answer.Comment(bot_login, "NONE", marked(body), when)
    closed = {**item.node([posted]), "closedAt": when}
    if intake.decline_reason(closed, answer.MARKER, bot_login) != reason:
        raise refuse(
            Code.UNREAD,
            f"opportunity #{item.number}'s reader doesn't read `{reason}` as its reason: it takes the oldest comment "
            "of the hour before the close, so a newer one there would be read instead; nothing was written",
        )
    return Step(body, False, None, None, close=True)


def _opportunity_line(
    item: answer.Item,
    request: OpportunityRequest,
    accepted: answer.Request,
    bot_login: str,
    open_goals: Callable[[], frozenset[str]],
) -> str:
    """The item's rules for an opportunity move, refused (Refused) at the first that fails; the
    relay's line when none does"""
    where = f"opportunity {request.verb}"
    if OPPORTUNITY_LABEL not in item.labels:
        raise refuse(Code.WRONG_KIND, f"#{item.number} isn't labelled `{OPPORTUNITY_LABEL}`, so {where} moves nothing")
    if item.pull:
        raise refuse(Code.WRONG_KIND, f"#{item.number} is a pull request, so {where} moves nothing")
    if not item.open:
        raise refuse(Code.ITEM_CLOSED, f"#{item.number} is closed, so {where} moves nothing")
    planned = PLANNED_LABEL in item.labels
    if request.verb == "accept":
        if not planned and answer.DECISION_LABEL in item.labels and answer.open_question(item, bot_login):
            raise _question_waits(item)
        return answer.opportunity_line(item, accepted, open_goals)
    if planned:
        raise refuse(
            Code.WRONG_KIND,
            f"opportunity #{item.number} is accepted (`{PLANNED_LABEL}`): stop its project instead, with "
            "`project stop`",
            f'{cli_command()} project stop {item.number} --reason "<reason>" --by <login>',
        )
    if request.reason is None:
        raise refuse(
            Code.MISSING_FLAG,
            "opportunity decline needs --reason, which intake keeps as why it was declined",
            f'{cli_command()} opportunity decline {item.number} --reason "<reason>" --by <login>',
        )
    return f"decline: {answer._line('reason', request.reason)}"


def operate_opportunity(
    request: OpportunityRequest,
    hub: Hub,
    maintainers: frozenset[str],
    open_goals: Callable[[], frozenset[str]],
) -> Done:
    """Spec 143's `opportunity accept` (and spec 108's decline): read the opportunity, compose the
    move, post the relay, then add `planned` or close it"""
    bot_login, item = answer.read(hub, request.number)
    step = compose_opportunity(item, request, bot_login, maintainers, open_goals)
    return apply(step, item, hub, request.dry_run)


def run_opportunity(
    request: OpportunityRequest,
    hub: Hub,
    maintainers: frozenset[str],
    open_goals: Callable[[], frozenset[str]],
    say: Callable[[str], None],
) -> int:
    """operate_opportunity's text form"""
    for line in operate_opportunity(request, hub, maintainers, open_goals).text:
        say(line)
    return 0


# -- after a move (S-108-13): the item's state as `shipmill status --item <n>` reads it


def state_line(out: str) -> str:
    """`status --item`'s explanation as one line: `state: <bucket>`, from its first line
    (`owner/repo#N (<url>): <bucket>`), then its first `why:` reason when it gives one"""
    lines = [line for line in out.splitlines() if line.strip()]
    head = lines[0] if lines else ""
    if "): " not in head:
        raise ReleaseError(f"status --item printed no item line: {out.strip()[:200]!r}")
    bucket = head.rsplit("): ", 1)[1].strip()
    why = next((line.strip().removeprefix("why:").strip() for line in lines[1:] if line.strip().startswith("why:")), "")
    return f"state: {bucket}" + (f"; {why}" if why else "")
