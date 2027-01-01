"""#3430: what an issue depends on beyond its relations is one rule, whether it is read from the
issue's text (`item_text.item_depends`, over the typed `said_depends`) or from its facts
(`item_text.depends_facts`, which the triage rows read through `item_rules.recorded_facts`): the
same body pair, the same trust of a waits-on comment (`records_wait`, D-16, D-62) and the same
newest-pair-per-item rule (`held_items`), so the two forms read the same for every issue (D-245)"""

import itertools
from typing import Any

import pytest

from shipmill.domain.author import Association, Author
from shipmill.domain.items import item_rules, item_text
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts

from . import items, threads
from .test_s160_issue_depends import BOT, REPO, comment, issue

PAIR = ("o", "r")


def node(body: str, *, by: str = "amy", bot: bool = False, comments: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    """An open issue as the triage read gives it, with what issue_facts reads beyond item_depends"""
    return issue(body, by=by, bot=bot, comments=comments) | {
        "title": "Needs the parser",
        "labels": {"nodes": []},
        "timelineItems": {"nodes": []},
    }


def wait(item: str, *, by: str, bot: bool, association: str = "NONE", turn: bool = False) -> dict[str, Any]:
    """A signed waits-on comment on item by ``by``"""
    text = threads.waits_on(item, None if turn else "it needs it", turn=turn, repo=REPO)
    return comment(text, by=by, bot=bot) | {"authorAssociation": association}


WAITS = {
    "the App's": wait("o/r#12", by="shipmill-o", bot=True),
    "another Bot's": wait("o/r#13", by="other", bot=True),
    "an owner's": wait("x/y#4", by="amy", bot=False, association="OWNER"),
    "a member's": wait("o/r#14", by="ben", bot=False, association="MEMBER"),
    "an outsider's": wait("o/r#15", by="eve", bot=False),
    "the App's turn": wait("o/r#12", by="shipmill-o", bot=True, turn=True),
    "the person login's": wait("o/r#16", by="max", bot=False),
}
BODIES = {
    "a person's": ("Needs the parser.", "amy", False),
    "a person's pasted pair": (items.body("Copied.", depends=("#20",)), "amy", False),
    "the App's pair": (items.body("Builds it.", depends=("#21", "x/y#3", "#7")), "shipmill-o", True),
}
LOGINS = (None, BOT, "max")  # no login, the App's, a person's own account (D-62: no App)


def cases() -> list[tuple[str, str, tuple[str, ...], str | None]]:
    found = []
    for body, login in itertools.product(BODIES, LOGINS):
        for size in (1, 2, 3):
            for names in itertools.combinations(WAITS, size):
                found.append((f"{body} body, {', '.join(names)}, {login}", body, names, login))
    return found


@pytest.mark.parametrize(("case", "body", "names", "login"), cases(), ids=[c[0] for c in cases()])
def test_3430_the_facts_and_the_text_read_one_depends_rule(
    case: str, body: str, names: tuple[str, ...], login: str | None
) -> None:
    text, by, bot = BODIES[body]
    read = node(text, by=by, bot=bot, comments=tuple(WAITS[n] for n in names))
    facts = item_facts.issue_facts(read, PAIR, bot_login=login)
    said = [ItemRef(f"{o}/{n}", k) for o, n, k in item_text.item_depends(read, PAIR, login)]
    assert item_text.depends_facts(facts, login) == said, case
    assert item_rules.recorded_facts(facts, login) == said, case


def test_3430_forge_imports_the_one_depends_rule() -> None:
    """forge's import names the one rule item_text declares (S-169-14)"""
    assert item_facts.depends_facts is item_text.depends_facts
    assert item_facts.records_wait is item_text.records_wait


def author(login: str, association: str = "NONE", bot: bool = False) -> Author:
    return Author(login, Association(association), bot)


@pytest.mark.parametrize(
    ("who", "own", "login", "counts"),
    [
        (author(BOT, bot=True), True, BOT, True),  # the App
        (author(BOT, bot=True), False, BOT, False),  # not shipmill's own: no wait, whoever wrote it
        (author("amy", "OWNER"), True, BOT, True),  # D-16: a trusted author
        (author("eve"), True, BOT, False),  # an outsider
        (author("other[bot]", bot=True), True, BOT, False),  # a login is given: it alone is the App
        (author("other[bot]", bot=True), True, None, True),  # no login: a Bot, as no person writes as one
        (author("eve"), True, None, False),
        (None, True, None, False),  # read without its author: ghost's, with no association
        (author("other[bot]", bot=True), True, item_text.ANY_APP, True),  # ANY_APP: a Bot's alone
        (author("amy", "OWNER"), True, item_text.ANY_APP, False),
    ],
)
def test_3430_records_wait_is_whose_waits_on_comment_counts(
    who: Author | None, own: bool, login: str | None, counts: bool
) -> None:
    assert item_text.records_wait(who, own, login) is counts
