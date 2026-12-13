"""Spec 144: `shipmill decision note` records a maintainer's choice made in a session on an item
with no needs-decision question, as `shipmill gh` writes, in the form triage and intake read.

The comment's first line is its own marker, not the relay header, so no relay hold applies to
it, then a `Decided by` line naming the maintainer in a code span (D-61), the `Choice:` line,
and an optional `Until:` line, the condition under which the choice may be looked at again.
triage_state.py's `decision_note` is its one reader (D-181): the comment is read back by it
before any write, so a drift fails here. `compose` is pure, so a later operations layer can
call it as it is (#2727)."""

from collections.abc import Callable
from dataclasses import dataclass

from shipmill import cli_command
from shipmill.agent_marker import marked
from shipmill.answer import AGENT, Comment, Hub, Item, _after, maintainer_refusal, open_asked, post, read
from shipmill.decision_label import _triage
from shipmill.operations import Code, Done, Refused, joined, refuse

MARKER = "<!-- shipmill:decision-note -->"  # triage_state.py's DECISION_NOTE_MARKER


@dataclass(frozen=True, slots=True)
class NoteRequest:
    number: int
    by: str  # the maintainer who chose, a login the maintainer role resolves
    text: str  # the choice, one line
    until: str | None = None  # the condition for looking at it again, one line
    relayed_by: str = AGENT
    dry_run: bool = False


def _one_line(name: str, value: str) -> str:
    """A flag's value on one line, stripped; refused (BAD_LINE) when empty or on several lines"""
    text = value.strip()
    if not text:
        raise refuse(Code.BAD_LINE, f"decision note's --{name} is empty; give the text on one line")
    if "\n" in text or "\r" in text:
        raise refuse(
            Code.BAD_LINE, f"decision note's --{name} holds several lines; its reader reads one, so give it on one"
        )
    return text


def _checked(name: str, value: str | None) -> Refused | None:
    if value is None:
        return None
    try:
        _one_line(name, value)
    except Refused as exc:
        return exc
    return None


def compose(item: Item, request: NoteRequest, bot_login: str, maintainers: frozenset[str]) -> str:
    """The note's comment, read back by triage_state.py's reader; refused (Refused) with every
    independent rule that failed: a `--by` that isn't the maintainer, a bad line, an item with
    an open question; then UNREAD for a comment its reader wouldn't read as composed"""
    asked = open_asked(item, bot_login) is not None
    found = joined(
        maintainer_refusal(request.by, maintainers, "a decision note never records a choice"),
        _checked("text", request.text),
        _checked("until", request.until),
        _checked("relayed-by", request.relayed_by),
        refuse(
            Code.OPEN_QUESTION,
            f"#{item.number} carries an open needs-decision question, so the maintainer's choice answers it: "
            f"relay it with `decision answer {item.number}` (or `--own <text>`)",
            f"{cli_command()} decision answer {item.number} <option> --by <login>",
        )
        if asked
        else None,
    )
    if found is not None:
        raise found
    choice = _one_line("text", request.text)
    until = None if request.until is None else _one_line("until", request.until)
    agent = _one_line("relayed-by", request.relayed_by)
    body = f"{MARKER}\nDecided by `@{request.by}`, recorded by {agent}\n\nChoice: {choice}"
    if until is not None:
        body += f"\nUntil: {until}"
    posted = Comment(bot_login, "NONE", marked(body), _after(item))
    read = _triage().decided_note(item.node([posted]), bot_login)
    if read is None or (read["by"], read["choice"], read["until"]) != (request.by, choice, until):
        raise refuse(
            Code.UNREAD, f"#{item.number}'s reader doesn't read the note as composed (D-181); nothing was written"
        )
    return body


def operate(request: NoteRequest, hub: Hub, maintainers: frozenset[str]) -> Done:
    """Spec 143's `decision note`: read the item, compose the note, and post it; it moves no label"""
    bot_login, item = read(hub, request.number)
    body = compose(item, request, bot_login, maintainers)
    if request.dry_run:
        return Done(None, True, False, body, (body,))
    url = post(hub, item, body)
    return Done(url, False, False, body, (url,))


def run(request: NoteRequest, hub: Hub, maintainers: frozenset[str], say: Callable[[str], None]) -> int:
    """operate's text form: the note's URL, or the comment with --dry-run"""
    for line in operate(request, hub, maintainers).text:
        say(line)
    return 0
