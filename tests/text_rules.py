"""The rules of a plain text write (`ops.text_write`), met by gh's own words with no GitHub behind them:
what `shipmill gh` checks before any token, and against the text an edit replaces"""

from collections.abc import Mapping, Sequence

from shipmill.domain.items import item_rules
from shipmill.domain.items.answers import open_question
from shipmill.domain.items.origin import GATE_ENV, Origin
from shipmill.domain.items.text_write import TextRecord
from shipmill.domain.reference import ItemRef
from shipmill.forge.gh_text import BodyRead, TextCall, text_call
from shipmill.ops import label_move
from shipmill.ops.text_write import replaced, vetted

REPO = "romamo/demo"


def label_kept(comments: list[item_rules.Comment], bot: str) -> str | None:
    """Why `needs-decision` may not come off an item with these comments; None when it may"""
    turns = item_rules.turns(comments, bot)
    return label_move._removing(turns, open_question(turns, bot), ItemRef.parse(f"{REPO}#7"))


def unread(flag: str, path: str) -> str:
    raise AssertionError(f"{flag} {path} was read")


def checked(
    args: Sequence[str],
    *,
    was: str | None = None,
    read: BodyRead = unread,
    environ: Mapping[str, str] | None = None,
) -> list[str]:
    """gh's words as they'd be sent, every rule of the text passed. `was` is the text an edit replaces"""
    call = text_call(args, REPO, read)
    return list(args) if call is None else said(call, was=was, environ=environ)


def said(call: TextCall, *, was: str | None = None, environ: Mapping[str, str] | None = None) -> list[str]:
    """`checked` for a call already read"""
    gate = (environ or {}).get(GATE_ENV) == "1"
    body = vetted(call.write, Origin.GATE if gate else Origin.STEERED)
    if body is not None and was is not None:
        body = replaced(call.write, TextRecord(was, None, None), body, keep_origin=False)
    return call.words(body)


def edit(body: str, path: str = "issues/comments/9") -> list[str]:
    """An edit through `gh api`"""
    return ["api", "-X", "PATCH", f"repos/{REPO}/{path}", "-f", f"body={body}"]
