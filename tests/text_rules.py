"""The rules of a plain text write (`ops.text_write`), met by gh's own words with no GitHub behind them:
what `shipmill gh` checks before any token, and against the text an edit replaces"""

from collections.abc import Mapping, Sequence

from shipmill.app_gh import ComposedPairs
from shipmill.cli import _text_rules
from shipmill.domain.items import item_rules
from shipmill.domain.items.answers import open_question
from shipmill.domain.items.text_write import TextRecord
from shipmill.domain.reference import ItemRef
from shipmill.forge.gh_text import BodyRead, TextCall, text_call
from shipmill.ops import label_move
from shipmill.ops.text_write import Rules, replaced, vetted

REPO = "romamo/demo"


def label_kept(comments: list[item_rules.Comment], bot: str) -> str | None:
    """Why `needs-decision` may not come off an item with these comments; None when it may"""
    turns = item_rules.turns(comments, bot)
    return label_move._removing(turns, open_question(turns, bot), ItemRef.parse(f"{REPO}#7"))


def unread(flag: str, path: str) -> str:
    raise AssertionError(f"{flag} {path} was read")


def checked(
    args: Sequence[str],
    *routes: ComposedPairs,
    was: str | None = None,
    record: bool = False,
    hand: bool = True,
    read: BodyRead = unread,
    environ: Mapping[str, str] | None = None,
) -> list[str]:
    """gh's words as they'd be sent, every rule of the text passed. `was` is the text an edit replaces,
    `routes` the kinds of the operation that writes, `record` whether it writes a record of its own"""
    call = text_call(args, REPO, read)
    if call is None:
        return list(args)
    return said(call, *routes, was=was, record=record, hand=hand, environ=environ)


def said(
    call: TextCall,
    *routes: ComposedPairs,
    was: str | None = None,
    record: bool = False,
    hand: bool = True,
    environ: Mapping[str, str] | None = None,
) -> list[str]:
    """`checked` for a call already read"""
    allowed = rules(*routes, record=record, hand=hand, environ=environ)
    body = vetted(call.write, allowed)
    if body is not None and was is not None:
        body = replaced(call.write, TextRecord(was, None, None), body, allowed, keep_origin=False)
    return call.words(body)


def rules(
    *routes: ComposedPairs, record: bool = False, hand: bool = True, environ: Mapping[str, str] | None = None
) -> Rules:
    kinds = {kind for route in routes for kind in route.kinds}
    return _text_rules(environ or {}, kinds, record=record, hand=hand and not kinds and not record)


def edit(body: str, path: str = "issues/comments/9") -> list[str]:
    """An edit through `gh api`"""
    return ["api", "-X", "PATCH", f"repos/{REPO}/{path}", "-f", f"body={body}"]
