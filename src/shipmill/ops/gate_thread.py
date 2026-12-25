"""What the merge gate takes from its GraphQL read of a pull request's or an issue's thread: the comments,
the repo, and the issues the pull request names. A shape it can't read stops the gate"""

from collections.abc import Mapping
from typing import Any

from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.grammar import BRANCH_ISSUE
from shipmill.domain.items import item_marks, readings
from shipmill.domain.items.closing import title_closes
from shipmill.domain.items.pull_text import part_of
from shipmill.domain.marks.codec import Marker

GRAPHQL_INT = 2**31 - 1  # an issue number past it is no issue, and GraphQL refuses the query

type Issues = dict[int, dict[str, Any] | None]
"""Issues' threads by number, None for a number that names none"""


def body_reading(thread: Mapping[str, Any] | None, bot_login: str | None) -> Marker | None:
    """The reading bound to the body in the pull request's thread, a plain `#N` of it a ref of
    `item_marks.HOME`. None without a thread or a reading"""
    return None if thread is None else readings.node_reading(thread, item_marks.HOME, bot_login)


def comments_of(node: Mapping[str, Any], where: str) -> tuple[list[dict[str, Any]], bool]:
    """A thread's comments, oldest first, and whether they are all of them"""
    comments = node.get("comments")
    nodes = comments.get("nodes") if isinstance(comments, dict) else None
    info = comments.get("pageInfo") if isinstance(comments, dict) else None
    if not isinstance(nodes, list) or not isinstance(info, dict):
        raise GateError(f"the comments of {where} are not {{nodes, pageInfo}}: {comments!r}")
    for comment in nodes:
        if not isinstance(comment, dict) or not all(isinstance(comment.get(k), str) for k in ("body", "createdAt")):
            raise GateError(f"a comment of {where} is not {{body, createdAt}}: {comment!r}")
    return nodes, info.get("hasPreviousPage") is False


def dig_repo(thread: Mapping[str, Any], number: int) -> str:
    """The pull request's repo, owner/name"""
    found = thread.get("repository")
    name = found.get("nameWithOwner") if isinstance(found, dict) else None
    if not isinstance(name, str) or name.count("/") != 1:
        raise GateError(f"the thread of #{number} names no repository: {found!r}")
    return name


def commit_messages(data: Mapping[str, Any], number: int) -> list[tuple[str, str]]:
    """Each of the pull request's commits, its short sha and its whole message, as gh pr view lists them"""
    commits = data.get("commits")
    if not isinstance(commits, list):
        raise GateError(f"gh pr view {number} listed no commits")
    found = []
    for commit in commits:
        if not isinstance(commit, dict) or not isinstance(commit.get("oid"), str):
            raise GateError(f"a commit of #{number} is not {{oid, messageHeadline, messageBody}}: {commit!r}")
        message = f"{commit.get('messageHeadline') or ''}\n{commit.get('messageBody') or ''}"
        found.append((commit["oid"][:7], message))
    return found


def closing_refs(thread: Mapping[str, Any], number: int) -> list[int]:
    """The issues of the pull request's own repo GitHub's closing references link (spec 160 E5): what
    GitHub reads in its body, or a link by hand, never a keyword's text"""
    found = thread.get("closingIssuesReferences")
    nodes = found.get("nodes") if isinstance(found, dict) else None
    if not isinstance(nodes, list):
        raise GateError(f"the thread of #{number} has no closingIssuesReferences nodes: {found!r}")
    own = dig_repo(thread, number).lower()
    named: set[int] = set()
    for node in nodes:
        repository = node.get("repository") if isinstance(node, dict) else None
        name = repository.get("nameWithOwner") if isinstance(repository, dict) else None
        if not isinstance(name, str) or not isinstance(node.get("number"), int):
            raise GateError(f"a closing reference of #{number} names no issue: {node!r}")
        if name.lower() == own:
            named.add(node["number"])
    return sorted(named)


def parts_of(data: Mapping[str, Any], thread: Mapping[str, Any] | None, bot_login: str | None) -> set[int]:
    """The issue the pull request builds part of, as `pull_text.part_of` reads its body"""
    named = part_of(str(data.get("body") or ""), body_reading(thread, bot_login))
    return set() if named is None else {named}


def named_issues(data: Mapping[str, Any], number: int, thread: Mapping[str, Any], bot_login: str | None) -> list[int]:
    """The issues the pull request names (spec 160 E1, E5): those GitHub's closing references link, those
    its title closes as the squash commit it becomes (D-96), and the one it builds part of"""
    refs = {*title_closes(str(data.get("title") or "")), *closing_refs(thread, number)}
    refs |= parts_of(data, thread, bot_login)
    return sorted(n for n in refs if 0 < n <= GRAPHQL_INT and n != number)


def branch_issue(thread: Mapping[str, Any], number: int) -> int | None:
    """The issue the head branch names, `<prefix>/<N>-<slug>` (#1943); None for a thread read without the
    branch's name, a name of another shape, or the pull request's own number"""
    if "headRefName" not in thread:
        return None
    name = thread["headRefName"]
    if not isinstance(name, str):
        raise GateError(f"#{number}'s headRefName is not a branch name: {name!r}")
    found = BRANCH_ISSUE.fullmatch(name)
    issue = int(found[1]) if found is not None else number
    return issue if issue <= GRAPHQL_INT and issue != number else None


def scoped_issues(data: Mapping[str, Any], number: int, thread: Mapping[str, Any], bot_login: str | None) -> list[int]:
    """The issues whose allowed files hold the pull request (spec 085): those it names and the one its head
    branch names, so a body edited to drop its link drops no hold (#1943)"""
    named = named_issues(data, number, thread, bot_login)
    extra = branch_issue(thread, number)
    return named if extra is None or extra in named else sorted({*named, extra})
