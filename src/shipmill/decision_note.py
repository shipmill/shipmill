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
from shipmill.answer import AGENT, Comment, Hub, Item, _after, open_asked
from shipmill.decision_label import _triage
from shipmill.errors import ReleaseError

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
    """A flag's value on one line, stripped; refused when empty or on several lines"""
    text = value.strip()
    if not text:
        raise ReleaseError(f"decision note's --{name} is empty; give the text on one line")
    if "\n" in text or "\r" in text:
        raise ReleaseError(f"decision note's --{name} holds several lines; its reader reads one, so give it on one")
    return text


def compose(item: Item, request: NoteRequest, bot_login: str, maintainers: frozenset[str]) -> str:
    """The note's comment, read back by triage_state.py's reader; refused (ReleaseError) for a
    `--by` that isn't the maintainer, a bad line, an item with an open question, or a comment
    its reader wouldn't read as composed"""
    if request.by.lower() not in maintainers:
        names = ", ".join(sorted(maintainers)) or "nobody"
        raise ReleaseError(
            f"--by {request.by} is not the maintainer (`{cli_command()} roles` gives {names}), and a decision note "
            "never records a choice anyone but the maintainer made (D-68, D-181)"
        )
    if open_asked(item, bot_login) is not None:
        raise ReleaseError(
            f"#{item.number} carries an open needs-decision question, so the maintainer's choice answers it: "
            f"relay it with `{cli_command()} decision answer {item.number} <option> --by {request.by}` "
            "(or `--own <text>`)"
        )
    choice = _one_line("text", request.text)
    until = None if request.until is None else _one_line("until", request.until)
    agent = _one_line("relayed-by", request.relayed_by)
    body = f"{MARKER}\nDecided by `@{request.by}`, recorded by {agent}\n\nChoice: {choice}"
    if until is not None:
        body += f"\nUntil: {until}"
    posted = Comment(bot_login, "NONE", marked(body), _after(item))
    read = _triage().decided_note(item.node([posted]), bot_login)
    if read is None or (read["by"], read["choice"], read["until"]) != (request.by, choice, until):
        raise ReleaseError(f"#{item.number}'s reader doesn't read the note as composed (D-181); nothing was written")
    return body


def run(request: NoteRequest, hub: Hub, maintainers: frozenset[str], say: Callable[[str], None]) -> int:
    """Read the item, compose the note, and post it; print its URL, or the comment with --dry-run"""
    bot_login = hub.viewer()
    item = hub.item(request.number)
    body = compose(item, request, bot_login, maintainers)
    if request.dry_run:
        say(body)
        return 0
    say(hub.comment(item, body))
    return 0
