"""Spec 012: the AGENT_AS_PERSON check. With [agents] app_id set, agents write as the App, so
an issue, pull request, or issue comment of the last 7 days that carries an agent's marker but
a person (a `User`, not a `Bot`) wrote went out under that person's login. One GraphQL search
reads them all (`forge.agent_as_person`); only URLs are shown, never titles or bodies (untrusted text).

Spec 051 (S-051-14): assisted mode writes as a person through the repo's App, and GitHub
records that App in the record's `performed_via_github_app`. GraphQL's Issue, PullRequest,
and IssueComment don't expose it, so each record the search would flag is read once more over
REST, and one whose `performed_via_github_app.id` is the repo's `[agents] app_id` is skipped.
A record that can't be read that way stays flagged, as does one another App or no App made.

#1870 (D-129): the Claude Code line is every Claude Code user's default attribution, so a
record whose only marker is that line counts only when its author is the host's own gh login,
read once with `gh api user`; when that read fails every such record stays flagged (D-62). The
stronger markers flag a record by any person, and the summary names each record's author

The answers' reading, which no process runs. `status` and `doctor` print it."""

import datetime as dt
from dataclasses import dataclass
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import PERSON, STANDS_IN_REF
from shipmill.domain.marks import agent_marker, verdicts
from shipmill.domain.marks.codec import claimed, opening_lines
from shipmill.domain.marks.question_family import is_question
from shipmill.domain.reference import ItemRef

NAME = "AGENT_AS_PERSON"
WINDOW = dt.timedelta(days=7)
SHOWN = 3  # URLs named; the count says how many more
GENERATED = "Generated with [Claude Code]"  # anywhere in the body


@dataclass(frozen=True, slots=True)
class Record:
    """A flagged item: its URL and its author's login"""

    url: str
    author: str

    @property
    def item(self) -> ItemRef | None:
        """The issue or pull request it is, or is a comment of (#4016)"""
        found = STANDS_IN_REF.search(self.url)
        return None if found is None else ItemRef(f"{found['owner']}/{found['name']}", int(found["num"]))

    def shown(self) -> str:
        """CLI output, never a GitHub comment, so the login's @ mentions no one (D-61)"""
        return f"{self.url} (by @{self.author})"


@dataclass(frozen=True, slots=True)
class Flagged:
    """The flagged items, newest first"""

    records: tuple[Record, ...]

    @property
    def urls(self) -> tuple[str, ...]:
        return tuple(r.url for r in self.records)

    def summary(self) -> str:
        """The count and up to SHOWN URLs, each with its author (#1870)"""
        shown = ", ".join(r.shown() for r in self.records[:SHOWN])
        more = f" and {len(self.records) - SHOWN} more" if len(self.records) > SHOWN else ""
        count = f"{len(self.records)} item(s) of the last 7 days"
        return f"{count} carry an agent's marker but a person wrote them: {shown}{more}"

    @staticmethod
    def fix(command: str) -> str:
        return f"post the agents' GitHub writes through `{command} gh ...` so they run as the App"

    def detail(self, command: str) -> str:
        """doctor's one line: the summary and the fix"""
        return f"{self.summary()}; fix: {self.fix(command)}"


@dataclass(frozen=True, slots=True)
class Candidate:
    """A marked record a User wrote in the window: flagged unless REST shows the repo's App made it"""

    when: dt.datetime
    url: str
    path: str  # the record's REST path, which carries performed_via_github_app
    author: str  # the User's login
    generic: bool  # its only marker is the Claude Code line: counted only on the host's own login


def strong(body: str) -> bool:
    """A marker that flags a record by any person: a needs-decision question, the agent marker
    on any line (spec 050), or a verdict pair opening it, signed or not (spec 160, #3041)"""
    return is_question(body) or agent_marker.carries(body) or verdict_opened(body)


def verdict_opened(body: str) -> bool:
    """#3041 (F-2 of #3038's review): a body that a triage verdict pair opens, as the codec's
    opening pairs place them, whether the agent marker signs it or not, as the `Triage:` first
    line used to flag it"""
    lines = body.splitlines()
    return any(claimed(lines[n - 1]) == verdicts.KIND for n in opening_lines(body))


def marked(body: str) -> bool:
    """An agent's marker: a strong one, or the Claude Code line anywhere"""
    return GENERATED in body or strong(body)


def counted(candidate: Candidate, host: str | None) -> bool:
    """A strong marker counts on anyone; the Claude Code line alone only on the host's own
    login, or on everyone's when that login couldn't be read"""
    return not candidate.generic or host is None or candidate.author.casefold() == host.casefold()


def refuse(what: object) -> ShipmillError:
    """Names the answer's shape and URL or errors, never a body or title (untrusted text)"""
    if isinstance(what, dict) and what.get("errors"):
        shown = f"errors {str(what['errors'])[:300]}"
    elif isinstance(what, dict):
        url = what.get("url")
        shown = f"an object with keys {sorted(map(str, what))}" + (f" at {url}" if isinstance(url, str) else "")
    else:
        shown = type(what).__name__
    return ShipmillError(f"gh api graphql printed {shown} for the {NAME} check")


def get(holder: Any, key: str) -> Any:
    return holder.get(key) if isinstance(holder, dict) else None


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _node(node: Any, since: dt.datetime, key: str, path: str) -> Candidate | None:
    """The node as a candidate when it is marked, a User's, and in the window, else None; key
    names its REST id (number or databaseId), appended to path"""
    if not isinstance(node, dict) or not {"url", "createdAt", "body", "author", key} <= node.keys():
        raise refuse(node)
    url, created, body, author, ident = node["url"], node["createdAt"], node["body"], node["author"], node[key]
    if not isinstance(url, str) or not isinstance(created, str) or not isinstance(body, str) or not _count(ident):
        raise refuse(node)
    if author is not None and not (isinstance(author, dict) and isinstance(author.get("__typename"), str)):
        raise refuse(node)
    try:
        when = dt.datetime.fromisoformat(created)
    except ValueError:
        raise refuse(node) from None
    if when.tzinfo is None:
        raise refuse(node)
    person = author is not None and author["__typename"] == "User"  # a deleted account (None) is no one's
    if author is None or not person or when < since or not marked(body):
        return None
    login = author.get("login")
    if not isinstance(login, str) or not PERSON.fullmatch(login):
        raise refuse(node)
    return Candidate(when, url, f"{path}/{ident}", login, not strong(body))


def candidates(found: Any, since: dt.datetime, repo: str) -> tuple[Candidate, ...]:
    """The search's answer: the issues, pull requests, and comments created since `since`,
    with a marker and a User author"""
    if not isinstance(found, dict) or found.get("errors"):
        raise refuse(found)
    nodes = get(get(get(found, "data"), "search"), "nodes")
    if not isinstance(nodes, list):
        raise refuse(found)
    hits: list[Candidate] = []
    for node in nodes:
        comments = get(get(node, "comments"), "nodes")
        if not isinstance(comments, list):
            raise refuse(node)
        if (hit := _node(node, since, "number", f"repos/{repo}/issues")) is not None:
            hits.append(hit)
        for each in comments:
            if (hit := _node(each, since, "databaseId", f"repos/{repo}/issues/comments")) is not None:
                hits.append(hit)
    return tuple(hits)
