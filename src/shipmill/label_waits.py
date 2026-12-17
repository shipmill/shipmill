"""Spec 126's labels on waits, as doctor reads them in one GraphQL query: the open issues
labelled `text-wait`, each with the items its records of a wait name (S-160-23: the `item
depends=` pair of shipmill's own body, the App's waits-on comments, as triage's item_depends reads
them) and the items its blocked-by relations record (S-126-15), and the open issues and pull
requests labelled `blocked`, the deprecated reading (S-126-16).

github.py reads this module, so it imports neither github.py nor the walk.
"""

import json
from dataclasses import dataclass
from typing import Any

from shipmill.errors import ReleaseError
from shipmill.label_registry import BLOCKED as BLOCKED  # W14, deprecated as a reading (D-63, spec 126)
from shipmill.label_registry import TEXT_WAIT as TEXT_WAIT  # an open issue with a record of a wait no relation holds
from shipmill.model import ItemRef
from shipmill.state import triage

ANY_APP = triage.ANY_APP  # an App whose login the reader doesn't know: a Bot's texts alone count (D-62)
READ = 100  # items read of each kind, one page; past it doctor names the count it didn't read
RELATIONS = 100  # an issue's blocked-by relations read

QUERY = (
    "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { nameWithOwner"
    f' waits: issues(states: OPEN, labels: ["{TEXT_WAIT}"], first: {READ})'
    f" {{ totalCount nodes {{ {triage.PULL_DEPENDS}"
    f" blockedBy(first: {RELATIONS}) {{ nodes {{ number repository {{ nameWithOwner }} }} }} }} }}"
    f' blockedIssues: issues(states: OPEN, labels: ["{BLOCKED}"], first: {READ}) {{ totalCount nodes {{ number }} }}'
    f' blockedPulls: pullRequests(states: OPEN, labels: ["{BLOCKED}"], first: {READ})'
    " { totalCount nodes { number } } } }"
)


@dataclass(frozen=True, slots=True)
class TextWait:
    """An open issue labelled text-wait: its number, the items its records of a wait name, and the
    items (owner/name casefolded, number) its blocked-by relations record"""

    number: int
    named: tuple[ItemRef, ...]
    recorded: frozenset[tuple[str, int]]


@dataclass(frozen=True, slots=True)
class LabelWaits:
    """The repo (owner/name), its open issues labelled text-wait, and its open issues and pull
    requests labelled blocked, each list with the count GitHub has of it"""

    repo: str
    waits: tuple[TextWait, ...] = ()
    waits_total: int = 0
    blocked_issues: tuple[int, ...] = ()
    blocked_pulls: tuple[int, ...] = ()
    blocked_total: int = 0


def refused(what: str, found: object) -> ReleaseError:
    return ReleaseError(f"the labelled waits can't be read: {what}, got {json.dumps(found)[:200]}")


def _count(value: object, least: int) -> int | None:
    """value as a count of at least least; None for anything else, a bool included"""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= least else None


def _connection(repo: dict[str, Any], key: str) -> tuple[list[Any], int]:
    found = repo.get(key)
    nodes = found.get("nodes") if isinstance(found, dict) else None
    total = _count(found.get("totalCount"), 0) if isinstance(found, dict) else None
    if not isinstance(nodes, list) or total is None or total < len(nodes):
        raise refused(f"{key} must hold nodes and a totalCount of at least as many", found)
    return nodes, total


def _number(node: object) -> int:
    number = _count(node.get("number"), 1) if isinstance(node, dict) else None
    if number is None:
        raise refused("an item needs a number", node)
    return number


def _owned(holder: object) -> str:
    named = holder.get("nameWithOwner") if isinstance(holder, dict) else None
    if not isinstance(named, str) or named.count("/") != 1:
        raise refused("a repository needs its nameWithOwner", holder)
    return named


def _wait(node: object, repo: str, bot_login: str | None) -> TextWait:
    number = _number(node)
    body = node.get("body") if isinstance(node, dict) else None
    comments = node.get("comments") if isinstance(node, dict) else None
    related = node.get("blockedBy") if isinstance(node, dict) else None
    nodes = related.get("nodes") if isinstance(related, dict) else None
    if not isinstance(node, dict) or not isinstance(body, str) or not isinstance(comments, dict):
        raise refused("a text-wait issue needs its body and its comments", node)
    if not isinstance(nodes, list):
        raise refused("a text-wait issue needs its blockedBy nodes", node)
    recorded = frozenset(
        (_owned(n.get("repository") if isinstance(n, dict) else None).casefold(), _number(n)) for n in nodes
    )
    owner, _, name = repo.partition("/")
    named = tuple(ItemRef(f"{o}/{n}", k) for o, n, k in triage.item_depends(node, (owner, name), bot_login))
    return TextWait(number, named, recorded)


def complete(answer: object, graphql: triage.ThreadRead) -> None:
    """#2960: each text-wait issue of QUERY's answer with its older comments paged back
    (triage.complete_thread), its readings comment and waits-on comments among them; an answer of
    another shape is left to parse to refuse"""
    data = answer.get("data") if isinstance(answer, dict) else None
    repo = data.get("repository") if isinstance(data, dict) else None
    waits = repo.get("waits") if isinstance(repo, dict) else None
    nodes = waits.get("nodes") if isinstance(waits, dict) else None
    if not isinstance(repo, dict) or not isinstance(nodes, list):
        return
    owner, _, name = _owned(repo).partition("/")
    for node in nodes:
        if isinstance(node, dict):
            triage.complete_thread(node, (owner, name), graphql)


def parse(answer: object, bot_login: str | None = None) -> LabelWaits:
    """QUERY's answer; any other shape is refused. Each text-wait issue's records are read as
    triage's item_depends reads them with bot_login (D-62): `triage.ANY_APP` where the App is set
    and its login unknown, so a person's pasted pair or waits-on comment names nothing"""
    data = answer.get("data") if isinstance(answer, dict) else None
    repo = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repo, dict):
        raise refused("the answer holds no repository", answer)
    waits, waits_total = _connection(repo, "waits")
    issues, issues_total = _connection(repo, "blockedIssues")
    pulls, pulls_total = _connection(repo, "blockedPulls")
    owned = _owned(repo)
    return LabelWaits(
        owned,
        tuple(_wait(n, owned, bot_login) for n in waits),
        waits_total,
        tuple(_number(n) for n in issues),
        tuple(_number(n) for n in pulls),
        issues_total + pulls_total,
    )
