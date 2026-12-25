"""An item's status comment written: `shipmill progress`, `shipmill gh ... --status` and the gate's
report of a session the usage limit ended"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.items.command_marks import STATUS_LINE
from shipmill.domain.items.graph import ItemGraph
from shipmill.domain.items.hub import Comments, Threads
from shipmill.domain.items.status_comment import own_status, status_text, with_holds
from shipmill.domain.marks.agent_marker import BODY_LIMIT, marked
from shipmill.domain.marks.hand import OPERATION_WRITES, held
from shipmill.domain.marks.mention import bare_mention
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Recorded, Writes
from shipmill.ops.refusal import Code, Refusal, collect

NAME = "progress"


class ProgressHub(Threads, Comments, Protocol):
    """What a status comment is read and written through"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Progress:
    """The text of an item's status comment. `holds` reads the item's graph live, for the list of what
    still holds it after the text"""

    number: int
    text: str
    holds: Callable[[], ItemGraph] | None = None
    dry_run: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class StatusRecorded(Recorded):
    """The status comment as written; `created` is false when it was edited"""

    created: bool


def progress(hub: ProgressHub, given: Progress, now: dt.datetime) -> Effect[StatusRecorded]:
    """The writer's one status comment on the item created, or edited when it has one, which is how a
    second run finds the first's"""
    text = given.text
    collect(*broken(text, now))
    if given.holds is not None:
        text = with_holds(text, given.holds())
        collect(*broken(text, now))
    body = status_text(text, now)
    hub.vet(body)
    thread = hub.thread(given.number)
    mine = own_status(thread)
    if given.dry_run:
        shown = StatusRecorded(
            NAME, item=thread.ref, comment=None, dry_run=True, lines=(marked(body),), created=mine is None
        )
        return Effect(shown, NOTHING)
    with Writes() as writes:
        if mine is None or mine.id is None:
            url = writes.made(hub.comment(thread.ref, body)).url
        else:
            url = writes.made(hub.edit_comment(thread.ref, mine.id, body)).url
    return Effect(StatusRecorded(NAME, item=thread.ref, comment=url, created=mine is None), writes.done)


def broken(text: str, now: dt.datetime) -> list[Refusal]:
    """Every rule the text breaks"""
    if not text.strip():
        return [Refusal(Code.BAD_ARGUMENTS, "the text is empty; give the progress to write", rule="S-147-2")]
    found = []
    if any(line.strip() == STATUS_LINE for line in text.splitlines()):
        said = f"the text has a line `{STATUS_LINE}`, which shipmill puts first itself; give the text alone"
        found.append(Refusal(Code.MARKER_IN_TEXT, said))
    login = bare_mention(text)
    if login is not None:
        said = f"the text mentions @{login} bare, which emails them for progress that doesn't wait on them"
        found.append(Refusal(Code.MENTION, said, f"write the login in a code span: `@{login}`"))
    size = len(marked(status_text(text, now)))
    if size > BODY_LIMIT:
        said = f"the comment would be {size:,} characters, over GitHub's limit of {BODY_LIMIT:,}"
        found.append(Refusal(Code.TOO_LONG, said, "shorten the text"))
    return [*found, *pairs_in(text, composed=("status",))]


def pairs_in(text: str, composed: tuple[str, ...] = ()) -> list[Refusal]:
    """The refusals of a text holding a marker pair an operation alone writes, or a malformed one"""
    cli, found = cli_command(), []
    hand, malformed = held(text, composed)
    if hand:
        named = "; ".join(f"line {line}, `{kind}`, by `{cli} {OPERATION_WRITES[kind]}`" for line, kind in hand)
        said = f"the text holds a pair its own command alone writes, after checking what it records ({named})"
        fix = "run that command, and quote a marker in prose without its `<!--` line"
        found.append(Refusal(Code.WRITER_BY_OPERATION, said, fix))
    if malformed:
        said = f"the text holds a malformed marker: {'; '.join(f'line {line}, {why}' for line, why in malformed)}"
        fix = f"write the pair `{cli} marker render <kind> key=value...` prints"
        found.append(Refusal(Code.MARKER_MALFORMED, said, fix))
    return found
