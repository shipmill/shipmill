"""A project's check issue filed and made its head's sub-issue: `shipmill project check`"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_marks
from shipmill.domain.items.intake_shown import HeadShown
from shipmill.domain.items.item_rules import CHECK_TITLE
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.link import LinkKind
from shipmill.domain.items.relations import CheckHub, Linkable
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Writes
from shipmill.ops.project_moves import STOP_DUE
from shipmill.ops.refusal import Code, Refusal, collect, refuse
from shipmill.ops.result import Result

NAME = "project check"

type Heads = Callable[[], Mapping[int, HeadShown]]
"""The repo's project heads by number, as `state intake --projects` reads them"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Check:
    """What the command asks: the head, what will be true, and the check a person runs"""

    number: int
    title: str
    check: str
    cleanup: str | None = None
    dry_run: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class Checked(Result):
    """The head and its new check issue; `issue` and `url` are None on a dry run, which gives the lines it
    would write. `already` is true when an earlier run had filed the issue, so this one linked it alone"""

    item: ItemRef
    issue: ItemRef | None
    url: str | None
    dry_run: bool = False
    already: bool = False
    lines: tuple[str, ...] = ()


def project_check(hub: CheckHub, given: Check, heads: Heads) -> Effect[Checked]:
    """The issue, then the link. An issue that an earlier run filed and couldn't link is linked, and no
    second one filed"""
    collect(*_broken(given))
    head = hub.item(ItemRef(hub.repo, given.number))
    _refuse_head(hub, head, heads)
    title, body = f"{CHECK_TITLE}{given.title.strip()}", _body(given)
    hub.vet(body)
    if given.dry_run:
        lines = (f"issue: {title}", marked(body), f"link: {head.ref} --child the new issue")
        return Effect(Checked(NAME, item=head.ref, issue=None, url=None, dry_run=True, lines=lines), NOTHING)
    found = hub.unlinked(title, marked(body))
    with Writes() as writes:
        filed = found or writes.made(hub.create_issue(title, body)).ref
        try:
            writes.made(hub.relate(head, hub.item(filed), LinkKind.CHILD))
        except ShipmillError as error:
            said = f"{filed} is open, but it could not be made a sub-issue of {head.ref}: {error}"
            raise refuse(Code.FAILED, said, f"{cli_command()} link {head.ref} --child {filed}") from error
    url = f"https://github.com/{filed.repo}/issues/{filed.number}"
    return Effect(Checked(NAME, item=head.ref, issue=filed, url=url, already=found is not None), writes.done)


def _bad(message: str) -> Refusal:
    return Refusal(Code.BAD_ARGUMENTS, message, rule="S-108-6")


def _broken(given: Check) -> list[Refusal]:
    """The rules the arguments alone break"""
    title = given.title.strip()
    texts = {"--title": title, "--check-file": given.check, "--cleanup-file": given.cleanup}
    found = [
        _bad(f"{flag} is empty: a check issue needs it")
        for flag, text in texts.items()
        if text is not None and not text.strip()
    ]
    if "\n" in title or "\r" in title:
        found.append(_bad("--title holds several lines: a title is one line"))
    return found


def _refuse_head(hub: CheckHub, item: Linkable, heads: Heads) -> None:
    if item.kind is Kind.PULL or not item.open:
        what = "a pull request" if item.kind is Kind.PULL else "closed"
        raise refuse(Code.NOT_THIS_KIND, f"{item.ref} is {what}, so it gets no check issue", rule="S-108-6")
    head = heads().get(item.ref.number)
    if head is None:
        said = f"{item.ref} is no project head: `{cli_command()} state intake --projects` lists them"
        raise refuse(Code.NOT_THIS_KIND, said, rule="S-108-6")
    if head.state == STOP_DUE:
        raise refuse(Code.MOVE_CONFLICT, f"{item.ref} has a stop pending, so it gets no check issue", rule="S-108-6")
    if head.check is not None and hub.item(ItemRef(item.ref.repo, head.check)).open:
        said = f"{item.ref} has an open check issue already, #{head.check}"
        raise refuse(Code.MOVE_CONFLICT, said, rule="S-108-6")


def _body(given: Check) -> str:
    body = f"{item_marks.pair(item_marks.HOME, check=True)}\n\n## Check\n\n{given.check.strip()}\n"
    return body if given.cleanup is None else f"{body}\n## Cleanup\n\n{given.cleanup.strip()}\n"
