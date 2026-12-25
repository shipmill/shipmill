"""Spec 108: `project check` (S-108-5, S-108-6), the session's own step of a project's start: the
head's check issue, filed through `shipmill gh`'s path and linked as its sub-issue. The head is read
as `state intake --projects` reads it"""

import importlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from shipmill import item_marks, model
from shipmill.agent_marker import marked
from shipmill.errors import ReleaseError
from shipmill.model import HEAD_HOLDER, Holder, ItemRef, Kind
from shipmill.operations import Code, refuse
from shipmill.ops.project_moves import CHECK_TITLE, STOP_DUE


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
class Item:
    number: int
    kind: Kind
    open: bool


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


class CheckHub(Protocol):
    def viewer(self) -> str: ...

    def item(self, number: int) -> Item: ...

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
    item: Item,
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
    if not importlib.import_module("shipmill.state.intake").is_check(sub):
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
