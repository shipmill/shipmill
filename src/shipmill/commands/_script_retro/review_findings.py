"""What reviews raised on a closed pull request (spec 077), as the weekly retro's `findings` lists it:
a --bot login's review record, a trusted person's review that requested changes or inline review
comment, and, for a pull request closed unmerged, the newest trusted comment at its close. Anyone
else's is left out whole (D-16, as D-223 refines it), and so is a text carrying the agent marker
where a person's is read (D-62)"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol

from shipmill.domain import grammar
from shipmill.domain.marks import codec
from shipmill.domain.marks.agent_marker import carries, unsigned
from shipmill.domain.measures.measured import Node, timestamp, trusted_by
from shipmill.domain.measures.review_tally import record_of
from shipmill.domain.measures.thread_answers import from_bot, trusted

TEXT_LIMIT = 600
"""A finding's text is cut past this many characters"""


class Kind(StrEnum):
    """What raised a finding"""

    RECORD = "record"
    REVIEW = "review"
    COMMENT = "comment"
    REFUSAL = "refusal"


@dataclass(frozen=True, slots=True)
class Finding:
    """One thing a review raised: its F-n id, its kind, its author as REST spells the login, the head it
    was raised on (None when GitHub no longer holds that commit), a comment's path and line, the rule
    ids it cites, its text, and when"""

    id: str
    kind: Kind
    author: str
    head: str | None
    path: str | None
    line: int | None
    cites: tuple[str, ...]
    text: str
    at: str


class Items(Protocol):
    """What a pull request's findings are read from, as GraphQL nodes (`forge.finding_reads.PullItems`):
    its reviews, its review comments in the order REST lists them, and its conversation"""

    @property
    def reviews(self) -> Sequence[Node]: ...

    @property
    def comments(self) -> Sequence[Node]: ...

    @property
    def talk(self) -> Sequence[Node]: ...


@dataclass(frozen=True, slots=True)
class ClosedPull:
    """A closed pull request with what its reviews raised, oldest first"""

    number: int
    title: str
    url: str
    merged: bool
    closed_at: str
    head: str
    items: tuple[Finding, ...]


def persons(node: Node, bots: frozenset[str]) -> bool:
    """A GraphQL review or comment written by a trusted person who is no --bot login, without the agent
    marker (D-62)"""
    return (
        bool((node.get("author") or {}).get("login"))
        and not from_bot(node, bots)
        and not carries(str(node.get("body") or ""))
        and trusted_by(node.get("authorAssociation"), node.get("author"))
    )


def rest_login(author: Node) -> str:
    """A GraphQL author's login as REST spells it, an App's with its "[bot]" suffix"""
    login = str(author["login"])
    return login + "[bot]" if author.get("__typename") == "Bot" else login


def cleaned(body: str | None) -> str:
    """A body without shipmill's marker lines, stripped"""
    return "\n".join(line for line in (body or "").splitlines() if not codec.marker_line(line)).strip()


def cut(text: str) -> str:
    return text if len(text) <= TEXT_LIMIT else text[:TEXT_LIMIT] + "…"


def cited(text: str) -> tuple[str, ...]:
    """The I-n, N-n, Q-n, and D-n ids a text cites, in the order they first appear"""
    return tuple(dict.fromkeys(grammar.CITED.findall(text)))


def oid(commit: Node | None) -> str | None:
    """A review's or review comment's commit; GraphQL gives None for one force-pushed away and no
    longer held"""
    return None if commit is None else str(commit["oid"])


def raised(kind: Kind, node: Node, head: str | None, at: str, path: str | None = None, line: object = None) -> Finding:
    """A finding, its id left to `listed`"""
    text = cleaned(node.get("body"))
    login = rest_login(node["author"])
    number = None if line is None else int(str(line))
    return Finding("", kind, login, head, path, number, cited(text), cut(text), at)


def pull_findings(pull: Node, items: Items, bots: frozenset[str]) -> list[Finding]:
    """A closed pull request's items, oldest first"""
    found: list[Finding] = []
    for review in items.reviews:
        if review.get("state") == "PENDING":  # the reader's own unsubmitted review
            continue
        head, at = oid(review.get("commit")), str(review["submittedAt"])
        body = str(review.get("body") or "")
        if from_bot(review, bots) and record_of(body) is not None:
            # its report, past the record's pairs, whose visible lines say the verdict already
            report = {**review, "body": unsigned(codec.past_opening(body))}
            found.append(raised(Kind.RECORD, report, head, at))
        elif review["state"] == "CHANGES_REQUESTED" and persons(review, bots):
            found.append(raised(Kind.REVIEW, review, head, at))
    for comment in items.comments:
        if comment.get("state") != "PENDING" and persons(comment, bots):
            line = comment.get("originalLine")
            line = comment.get("line") if line is None else line
            head = oid(comment.get("originalCommit"))
            found.append(raised(Kind.COMMENT, comment, head, str(comment["createdAt"]), str(comment["path"]), line))
    if pull["mergedAt"] is None:
        closed = timestamp(pull["closedAt"])
        before = [
            c
            for c in items.talk
            if timestamp(c["createdAt"]) <= closed and (c.get("author") or {}).get("login") and trusted(c, bots)
        ]
        if before:
            last = max(before, key=lambda c: timestamp(c["createdAt"]))
            found.append(raised(Kind.REFUSAL, last, str(pull["headRefOid"]), str(last["createdAt"])))
    return sorted(found, key=lambda f: timestamp(f.at))


def listed(pulls: Sequence[Node], items: Mapping[int, Items], bots: frozenset[str]) -> tuple[ClosedPull, ...]:
    """Each pull request in the order given with its findings, numbered F-1 on across them; one with no
    finding is left out"""
    found: list[ClosedPull] = []
    counter = 0
    for pull in pulls:
        numbered = []
        for item in pull_findings(pull, items[int(pull["number"])], bots):
            counter += 1
            numbered.append(replace(item, id=f"F-{counter}"))
        if numbered:
            number, title, url = int(pull["number"]), str(pull["title"]), str(pull["url"])
            merged, closed_at, head = pull["mergedAt"] is not None, str(pull["closedAt"]), str(pull["headRefOid"])
            found.append(ClosedPull(number, title, url, merged, closed_at, head, tuple(numbered)))
    return tuple(found)
