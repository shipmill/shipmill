"""Spec 143: `shipmill decision veto` relays the maintainer's veto of a decision taken at
`notify` (D-103), as `shipmill gh` writes. The comment opens with its `relay` marker, `by` the
maintainer (in a code span in its visible line, D-61), `own=yes veto=yes` (spec 160 section 2),
then prose no reader reads: who relayed it, what they want instead, and an optional `Note:`. It
goes on an item carrying a
decided marker by the App or a trusted author that no unanswered veto already stops, and is read
back by the item rules' `vetoed`, the reader pr_gate.py shares, before any write"""

from collections.abc import Callable
from dataclasses import dataclass

from shipmill import cli_command, item_rules
from shipmill.agent_marker import marked
from shipmill.answer import AGENT, Comment, Hub, Item, _after, _line, not_maintainer, relay_body
from shipmill.decision_label import _triage
from shipmill.model import ItemRef
from shipmill.operations import Code, Done, Refusal, collect, refuse
from shipmill.question_family import is_decided


@dataclass(frozen=True, slots=True)
class VetoRequest:
    number: int
    by: str  # the maintainer who vetoed, a login the maintainer role resolves
    text: str | None = None  # what they want instead, one line
    note: str | None = None
    relayed_by: str = AGENT
    dry_run: bool = False


def _no_decision(item: Item, bot_login: str, maintainers: frozenset[str]) -> Refusal | None:
    """NO_DECIDED_COMMENT when the item has no trusted decided marker, or one an unanswered veto
    already stops; None when a veto would count"""
    ts = _triage()
    comments = item.triage_comments(bot_login)
    decided = any(is_decided(c.body) and ts.trusted(c.login, c.association, bot_login) for c in comments)
    if not decided:
        return Refusal(
            Code.NO_DECIDED_COMMENT,
            f"#{item.number} carries no decided comment by the App or a trusted author, so there is no decision "
            "taken at notify for a veto to stop; a choice with no question is a decision note",
            f'{cli_command()} decision note {item.number} --by <login> --text "<choice>"',
        )
    if item_rules.unhandled_veto(comments, bot_login, maintainers) is not None:
        return Refusal(
            Code.NO_DECIDED_COMMENT,
            f"#{item.number}'s decision is vetoed already and the veto isn't handled yet, so a second veto stops "
            "nothing",
            None,
        )
    return None


def compose(item: Item, request: VetoRequest, bot_login: str, maintainers: frozenset[str]) -> str:
    """The veto relay, read back by the item rules' `vetoed`; refused for a `--by` that isn't
    the maintainer and an item with no decision to veto (together, S-143-4), a bad line, or a
    relay its reader wouldn't read as this maintainer's veto"""
    collect(
        not_maintainer(request.by, maintainers, "no reader counts a veto naming anyone else"),
        _no_decision(item, bot_login, maintainers),
    )
    prose = [] if request.text is None else [f"Instead: {_line('text', request.text)}"]
    if request.note is not None:
        prose.append(f"Note: {_line('note', request.note)}")
    body = relay_body(item.repo, {"by": request.by, "own": True, "veto": True}, prose, request.relayed_by)
    posted = Comment(bot_login, "NONE", marked(body), _after(item))
    comments = item.triage_comments(bot_login, [posted])
    lowered = frozenset(m.lower() for m in maintainers)
    if item_rules.unhandled_veto(comments, bot_login, lowered) != len(comments) - 1 or (
        str(item_rules.vetoed(comments, bot_login, lowered) or "").lower() != request.by.lower()
    ):
        raise refuse(
            Code.NOT_READ_BACK,
            f"#{item.number}'s reader doesn't read the relay as `@{request.by}`'s veto (D-103); nothing was written",
            rule="D-103",
        )
    return body


def run(request: VetoRequest, hub: Hub, maintainers: frozenset[str], say: Callable[[str], None]) -> Done:
    """Read the item, compose the veto, and post it; print its URL, or the comment with --dry-run"""
    bot_login = hub.viewer()
    item = hub.item(request.number)
    body = compose(item, request, bot_login, maintainers)
    if request.dry_run:
        say(body)
        return Done(None, True, False, (body,), touched=())
    posted = hub.comment(item, body)
    say(posted.url)
    return Done(posted.url, False, False, touched=(ItemRef(hub.repo, item.number),), wrote=(posted,))
