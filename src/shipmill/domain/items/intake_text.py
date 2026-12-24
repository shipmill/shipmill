"""What product intake reads of an issue's node: its labels, its opener, the triage comment, the relays
and readings that count, and who may answer; and `IntakeStopped`, a rule's refusal of input it can't read.

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

import datetime as dt
from collections.abc import Mapping
from typing import Any, NoReturn

from shipmill.domain import author as author_rules
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import GOAL_NAMED, ISSUE_URL
from shipmill.domain.items import item_text, readings
from shipmill.domain.items.state import bound as bound_marker
from shipmill.domain.items.state import read_marks
from shipmill.domain.marks import codec, plan_marks, question_family
from shipmill.domain.marks import verdicts as verdict_marks
from shipmill.domain.marks.codec import Marker


class IntakeStopped(ShipmillError):
    """Input a rule of product intake refuses, or a GitHub answer it can't read: the run stops on it"""

    @property
    def said(self) -> str:
        """What the command writes to stderr for it"""
        return f"error: {self}\n"


def fail(message: str) -> NoReturn:
    """A rule's refusal: IntakeStopped with ``message``, which the command reports"""
    raise IntakeStopped(message)


def labels(issue: dict[str, Any]) -> set[str]:
    if issue["labels"]["pageInfo"]["hasNextPage"]:
        fail(f"bad input: issue #{issue['number']} has more than 100 labels, which intake_state.py does not page")
    return {n["name"] for n in issue["labels"]["nodes"]}


def trusted_triage(issue: dict[str, Any], bot_login: str | None) -> dict[str, Any] | None:
    """The issue's newest triage comment by an OWNER, MEMBER, or COLLABORATOR or the
    --bot-login (D-16), None without one: anyone else's `Triage:` comment is read as absent,
    so a stranger can neither hide a request from intake nor hand one over (#1374)"""
    for comment in reversed(issue["comments"]["nodes"]):
        if verdict_marks.is_verdict(comment["body"]) and item_text.by_trusted(comment, bot_login):
            found: dict[str, Any] = comment
            return found
    return None


def trusted_verdict(issue: dict[str, Any], bot_login: str | None) -> str | None:
    comment = trusted_triage(issue, bot_login)
    return None if comment is None else verdict_marks.word(comment["body"])


def opener(node: dict[str, Any]) -> str | None:
    """The opener's login as --bot-login spells it (a Bot's ending [bot]), None when GitHub returns none"""
    author = node.get("author")
    return item_text.login(author) if author else None


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time; "Z", which fromisoformat rejects before Python 3.11, made an offset"""
    try:
        moment = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        fail(f"gh returned a time that isn't ISO 8601: {text!r}")
    if moment.tzinfo is None:
        fail(f"gh returned a time without a timezone: {text!r}")
    return moment


def issue_repo(issue: dict[str, Any]) -> str | None:
    """The repo an issue's url names, owner/name, against which its relays' `item=#N` reads; None
    for a node read without its url"""
    found = ISSUE_URL.match(str(issue.get("url") or ""))
    return None if found is None else found.group(1)


def relay_of(comment: dict[str, Any], bot_login: str | None, repo: str | None) -> question_family.Relay | None:
    """The relay marker a --bot-login comment opens with (spec 160 section 2), its `item` read as
    an item of repo, the item's; None for any other comment. A relay naming an item read with no
    repo fails, rather than read it in the wrong one"""
    if bot_login is None or item_text.login(comment.get("author")).lower() != bot_login.lower():
        return None
    found = question_family.relay(comment.get("body") or "", repo or question_family.REPO)
    if found is not None and found.item is not None and repo is None:
        fail(f"a relay holds until {found.item.number}, and its item was read without its url, so its repo is unknown")
    return found


def maintainer_relay(
    comment: dict[str, Any], bot_login: str | None, maintainers: frozenset[str], repo: str | None
) -> question_family.Relay | None:
    """D-68, spec 160 section 2 (S-160-31): a --bot-login relay (relay_of) whose `by` is one of
    maintainers and that carries an answer, read from its keys alone; None for any other comment"""
    found = relay_of(comment, bot_login, repo)
    if found is None or found.by.lower() not in maintainers:
        return None
    return found if found.answer is not None or found.option is not None or found.own else None


def filed_item(issue: dict[str, Any]) -> plan_marks.Filed | None:
    """The plan-item pair an issue's body opens with (spec 160), its plan read in the issue's
    repo; None without one"""
    return plan_marks.item(issue.get("body") or "", issue_repo(issue) or plan_marks.REPO)


def goal_ids(text: str) -> set[str]:
    return set(GOAL_NAMED.findall(text))


def by_login(node: dict[str, Any], bot_login: str | None) -> bool:
    """Whether the --bot-login wrote a comment or opened an issue"""
    return bot_login is not None and item_text.login(node.get("author")).lower() == bot_login.lower()


def readings_of(issue: dict[str, Any], bot_login: str | None) -> dict[int, Marker]:
    """Spec 160 section 3: each comment's reading, by its databaseId: the `read` marker of a
    readings comment by the --bot-login (or a trusted author, where shipmill writes as a person)
    bound to the comment's edited time (`model.bound`). Where the App is set (a --bot-login
    `<slug>[bot]`), the App's readings alone count (S-160-6). A comment read without its
    databaseId has none, and answers nothing"""
    nodes = [c for c in (issue.get("comments") or {}).get("nodes") or [] if isinstance(c.get("databaseId"), int)]
    if not nodes:
        return {}
    repo = issue_repo(issue) or plan_marks.REPO
    texts = [readings.text_of(node, node["databaseId"]) for node in nodes]
    app = bot_login if bot_login is not None and bot_login.endswith("[bot]") else None
    facts = readings.facts(texts, repo, app, bot_login)
    marks = read_marks(facts)
    if not marks:
        return {}
    found: dict[int, Marker] = {}
    for text in facts:
        bound = bound_marker(text, marks, readings.person_of(bot_login))
        if bound is not None and text.of.id is not None:
            found[text.of.id] = bound
    return found


def trusted_author(node: dict[str, Any]) -> bool:
    """D-16 as D-223 refines it, for an issue's or a comment's node: its author an OWNER, MEMBER
    or COLLABORATOR, or a person with write access where the association reads NONE or
    CONTRIBUTOR (the --bot-login is each caller's own rule)"""
    return author_rules.trusted(str(node.get("authorAssociation") or "NONE"), item_text.login(node.get("author")))


def answerer(comment: dict[str, Any], bot_login: str | None) -> bool:
    """D-16: an OWNER, MEMBER, or COLLABORATOR other than the --bot-login; a triage comment
    or a shipmill-marked comment is a session's own, never an answer"""
    if bot_login is not None and item_text.login(comment.get("author")).lower() == bot_login.lower():
        return False
    if not trusted_author(comment):
        return False
    body = comment.get("body") or ""
    return own_text(body)


def own_text(body: str) -> bool:
    """Not a session's own text: no triage comment, no needs-decision question, decided comment
    or withdrawn question, no text opening with a plan kind's pair (each opening with its visible
    line since spec 160), no readings comment or reading (a `readings` or `read` pair opening it,
    spec 160 section 3), and no other signed text a pair opens, as the codec reads it (S-160-21)"""
    if verdict_marks.is_verdict(body):
        return False
    if question_family.is_question(body) or question_family.is_decided(body) or question_family.withdrawn(body):
        return False
    if plan_marks.opens(body):
        return False
    return not codec.opening(body, plan_marks.REPO)


def reading_of(comment: dict[str, Any], bound: Mapping[int, Marker]) -> Marker | None:
    """The reading bound to a comment (readings_of), None for none or a comment read without its
    databaseId"""
    found = comment.get("databaseId")
    return bound.get(found) if isinstance(found, int) and not isinstance(found, bool) else None


def is_question(comment: dict[str, Any], bot_login: str | None) -> bool:
    """A needs-decision question by the --bot-login (it carries the needs-decision marker)"""
    by_bot = bot_login is not None and item_text.login(comment.get("author")).lower() == bot_login.lower()
    return by_bot and question_family.is_question(comment.get("body") or "")
