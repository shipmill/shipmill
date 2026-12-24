"""Spec 109: who decided a merged pull request, by spec 049's sources, and whether its merge commit
credits them. `credit.py` reads the same rule for one pull request at its merge; here the App is any
Bot, "[bot]" or --bot account, since a measure knows no App login"""

from collections.abc import Sequence

from shipmill.domain import grammar
from shipmill.domain.author import WRITE
from shipmill.domain.items.label_registry import OPPORTUNITY, PLANNED
from shipmill.domain.marks import agent_marker, question_family
from shipmill.domain.measures.measured import Decision, Node, Thread, bot_author, trusted_by

NO_STATE = frozenset({"COMMENTED", "PENDING"})  # reviews that leave a person's state as it was

AGENT_EMAIL = "[bot]@users.noreply.github.com"  # an App's bot, the co-author spec 051 writes

type Named = tuple[Node, bool]
"""An account a record names, and whether its own rule trusts it"""


def relay(body: str | None) -> Node | None:
    """The person a relay names (D-68): its relay marker's by=, the pair the body opens with (spec
    160 section 2); read for by= alone, so the family's repo reads it"""
    found = question_family.relay(body or "", question_family.REPO)
    return None if found is None else {"__typename": "User", "login": found.by}


def approvals(reviews: Sequence[Node]) -> list[Named]:
    """S-049-3: each person whose latest review that changes state is APPROVED, trusted by its
    author association; an approval whose body carries the agent marker names no one"""
    latest: dict[str, Node] = {}
    for review in reviews:
        if review["author"] is not None and review["state"] not in NO_STATE:
            latest[review["author"]["login"].lower()] = review
    return [
        (r["author"], trusted_by(r["authorAssociation"], r["author"]))
        for r in latest.values()
        if r["state"] == "APPROVED" and not agent_marker.carries(r["body"] or "")
    ]


def answers(comments: Sequence[Node], bots: frozenset[str]) -> list[Named]:
    """S-049-4: a question is a comment carrying the needs-decision marker (question_family), by
    a bot or a trusted person; a reply is a later comment by a person, without the agent marker
    in it, trusted by its author association. A bot's comment that opens with a relay marker
    relays its by='s answer (spec 160 section 2)"""
    found: list[Named] = []
    asked = False
    for comment in comments:
        who = comment["author"]
        if who is None:
            continue
        bot = bot_author(who, bots)
        if question_family.is_question(comment["body"] or ""):
            asked = asked or bot or trusted_by(comment["authorAssociation"], who)
        elif bot:
            relayed = relay(comment["body"])
            if relayed is not None:
                found.append((relayed, True))
        elif asked and not agent_marker.carries(comment["body"] or ""):
            found.append((who, trusted_by(comment["authorAssociation"], who)))
    return found


def relayed_accepter(comments: Sequence[Node], bots: frozenset[str]) -> Node | None:
    """S-108-10, D-115: the person a bot's newest relay of an accept names, its relay marker's by=
    with answer=accept (spec 160 section 2)"""
    for comment in reversed(comments):
        if not bot_author(comment["author"], bots):
            continue
        found = question_family.relay(comment["body"] or "", question_family.REPO)
        if found is not None and found.answer == "accept":
            return {"__typename": "User", "login": found.by}
    return None


def accepter(issue: Thread, bots: frozenset[str]) -> Node | None:
    """S-049-6: for an opportunity labelled planned, who added planned last, or when a bot did,
    the person its relay of the accept names; None for none"""
    if not {OPPORTUNITY, PLANNED} <= issue.labels or not issue.labelers:
        return None
    last = issue.labelers[-1]
    if last is None:
        return None
    return relayed_accepter(issue.comments, bots) if bot_author(last, bots) else last


def deciders(decision: Decision, bots: frozenset[str]) -> list[str]:
    """S-049-7: the logins of the trusted people spec 049's sources name, in its order, each
    once: approvers; answerers on the PR, then on each issue it closes and their parents; those
    issues' authors (when the body carries no agent marker); and their accepters, trusted by a
    write, maintain, or admin permission. Never a bot, a --bot login, or the PR's author"""
    named = approvals(decision.reviews) + answers(decision.comments, bots)
    for issue in decision.issues:
        named += answers(issue.comments, bots)
    named += [
        (i.author, trusted_by(i.association, i.author))
        for i in decision.issues
        if i.author and not agent_marker.carries(i.body or "")
    ]
    for issue in decision.issues:
        who = accepter(issue, bots)
        if who is not None:
            named.append((who, decision.permissions[who["login"].lower()] in WRITE))
    author = (decision.author or {}).get("login", "").lower()
    found: dict[str, str] = {}
    for who, trusted in named:
        key = who["login"].lower()
        if trusted and not bot_author(who, bots) and key != author and key not in found:
            found[key] = who["login"]
    return list(found.values())


def credited(decision: Decision, people: Sequence[str]) -> bool:
    """Every decider's login is among the accounts GitHub credits the merge commit to"""
    merge = decision.merge
    if merge is None:
        return False
    accounts = {n["user"]["login"].lower() for n in merge["authors"]["nodes"] if n["user"] is not None}
    return all(p.lower() in accounts for p in people)


def written_as_decider(decision: Decision, people: Sequence[str]) -> bool:
    """The merge commit's git author resolves to a decider, and a Co-authored-by trailer names
    an App's bot (spec 051)"""
    merge = decision.merge
    user = None if merge is None or merge["author"] is None else merge["author"]["user"]
    if merge is None or user is None or user["login"].lower() not in {p.lower() for p in people}:
        return False
    return any(email.lower().endswith(AGENT_EMAIL) for email in grammar.CO_AUTHOR_EMAIL.findall(merge["message"] or ""))
