"""Spec 144: `shipmill decision note` records a maintainer's choice made in a session on an item
with no needs-decision question, as `shipmill gh` writes, in the form triage and intake read.

The comment opens with its `decision-note` marker under its visible line (spec 160 section 2,
Decision notes): `by`, the maintainer, named in a code span in the visible line (D-61), `choice`,
the `--text`, and `until`, the `--until`, the condition under which the choice may be looked at
again, each as given. Under it, who recorded it, prose no reader reads. triage_state.py's
`decision_note` is its one reader (D-181): the comment is read back by it before any write, so a
drift fails here. `compose` is pure, so a later operations layer can call it as it is (#2727)."""

from collections.abc import Callable
from dataclasses import dataclass

from shipmill import cli_command, question_family
from shipmill.agent_marker import marked
from shipmill.answer import AGENT, Comment, Hub, Item, _after, not_maintainer, open_asked
from shipmill.decision_label import _triage
from shipmill.model import ItemRef
from shipmill.operations import Code, Done, Refusal, collect, refuse
from shipmill.ops.relay import noted_already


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
        raise refuse(
            Code.BAD_ARGUMENTS, f"decision note's --{name} is empty; give the text on one line", rule="S-144-2"
        )
    if "\n" in text or "\r" in text:
        raise refuse(
            Code.BAD_ARGUMENTS,
            f"decision note's --{name} holds several lines; its reader reads one, so give it on one",
            rule="S-144-2",
        )
    return text


def compose(item: Item, request: NoteRequest, bot_login: str, maintainers: frozenset[str]) -> str:
    """The note's comment, read back by triage_state.py's reader; refused (ReleaseError) for a
    `--by` that isn't the maintainer, a bad line, an item with an open question, or a comment
    its reader wouldn't read as composed; the first two independent refusals together (S-143-4)"""
    asked = (
        Refusal(
            Code.OPEN_QUESTION,
            f"#{item.number} carries an open needs-decision question, so the maintainer's choice answers it: "
            f"relay it with `{cli_command()} decision answer {item.number} <option> --by {request.by}` "
            "(or `--own <text>`)",
            f"{cli_command()} decision answer {item.number} <option> --by {request.by}",
        )
        if open_asked(item, bot_login) is not None
        else None
    )
    collect(
        not_maintainer(request.by, maintainers, "a decision note never records a choice anyone else made (D-181)"),
        asked,
    )
    choice = _one_line("text", request.text)
    until = None if request.until is None else _one_line("until", request.until)
    agent = _one_line("relayed-by", request.relayed_by)
    keys: dict[str, object] = {"by": request.by, "choice": choice}
    if until is not None:
        keys["until"] = until
    body = f"{question_family.pair(question_family.NOTE_KIND, **keys)}\n\nRecorded by {agent}."
    posted = Comment(bot_login, "NONE", marked(body), _after(item))
    read = _triage().decided_note(item.node([posted]), bot_login)
    if read is None or (read["by"], read["choice"], read["until"]) != (request.by, choice, until):
        raise refuse(
            Code.NOT_READ_BACK,
            f"#{item.number}'s reader doesn't read the note as composed (D-181); nothing was written",
            rule="D-181",
        )
    return body


def run(request: NoteRequest, hub: Hub, maintainers: frozenset[str], say: Callable[[str], None]) -> Done:
    """Read the item, compose the note, and post it; print its URL, or the comment with --dry-run"""
    bot_login = hub.viewer()
    item = hub.item(request.number)
    body = compose(item, request, bot_login, maintainers)
    texts = [(c.login, c.body) for c in item.comments]
    # #3226: two sessions recording one decision leave one record
    at = noted_already(texts, bot_login, item.repo, request.by, request.text.strip(), request.until)
    if at is not None:
        comment = item.comments[at]
        url = f"https://github.com/{hub.repo}/issues/{item.number}#issuecomment-{comment.database_id}"
        say(f"already recorded: {url}")
        return Done(url, request.dry_run, False, touched=())
    if request.dry_run:
        say(body)
        return Done(None, True, False, (body,), touched=())
    posted = hub.comment(item, body)
    say(posted.url)
    return Done(posted.url, False, False, touched=(ItemRef(hub.repo, item.number),), wrote=(posted,))
