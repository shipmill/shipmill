"""Spec 147: `shipmill progress` writes an item's one status comment (spec 090) as an operation
of spec 143's shape: every rule checked before any write, a `Done` or a `Refused` with coded
refusals, and `--json` printing its one object.

The write itself goes through `shipmill gh issue comment <n> --status`, the route spec 090 built:
its `status_write` checks the text (`status_refusals`), finds the writer's status comment, and
creates or edits it, so the operation and the adapter check every rule once, in one place. A
dry run checks the same rules and the leak check, reads the item's comments, and prints the body
it would write."""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from shipmill.app_gh import own_status, status_body, status_refusals
from shipmill.model import Commented, CommentEdited, ItemRef
from shipmill.operations import Done, Refusal, collect


@dataclass(frozen=True, slots=True)
class ProgressRequest:
    number: int
    text: str
    dry_run: bool = False


def with_holds(request: ProgressRequest, holds: str) -> ProgressRequest:
    """Spec 161 section 10 (D-217): `--holds` appends the still-open list read live at the write
    (`present.holds_text`) to the agent's text, after a blank line; with none open, the text as
    given"""
    return request if not holds else replace(request, text=f"{request.text.rstrip()}\n\n{holds}")


class ProgressHub(Protocol):
    @property
    def repo(self) -> str:
        """The item's repo, owner/name, that the operation names in `Done.touched`"""
        ...

    def write(self, number: int, text: str) -> Commented | CommentEdited:
        """Write the item's status comment through `shipmill gh ... --status`, whose create or
        edit runs `gh api`: the comment created, or the edit, as GitHub's answer gives it (spec 158
        section 11), its URL among it"""
        ...

    def viewer(self) -> str:
        """The login shipmill gh writes as"""
        ...

    def vet(self, number: int, body: str) -> list[Refusal]:
        """The leak check `shipmill gh` would run on body, as LEAK (D-94)"""
        ...

    def comments(self, number: int) -> Sequence[tuple[int, str, str]]:
        """The item's comments, oldest first, as (id, author's login, body)"""
        ...


def run(
    request: ProgressRequest,
    hub: ProgressHub,
    say: Callable[[str], None],
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> Done:
    """Write the status comment and print its URL; with --dry-run, print the body it would
    write. A refusal raises `Refused` before any write"""
    if request.dry_run:
        collect(*status_refusals(f"shipmill progress {request.number}", request.text))
        body = status_body(request.text, now())
        collect(*hub.vet(request.number, body))
        login = hub.viewer()
        logins = {login, login if login.endswith("[bot]") else f"{login}[bot]"}  # GraphQL's viewer or REST's login
        comments = hub.comments(request.number)
        created = all(own_status(comments, one) is None for one in logins)
        say(body)
        return Done(None, True, False, (body,), (("created", created),), touched=())
    wrote = hub.write(request.number, request.text)
    say(wrote.url)
    created = isinstance(wrote, Commented)
    return Done(
        wrote.url,
        False,
        False,
        extra=(("created", created),),
        touched=(ItemRef(hub.repo, request.number),),
        wrote=(wrote,),
    )
