"""What the merge gate takes from its GraphQL read of a pull request's or an issue's thread: the comments
and the repo. A shape it can't read stops the gate"""

from collections.abc import Mapping
from typing import Any

from shipmill.domain.gate.merge_verdict import GateError

type Issues = dict[int, dict[str, Any] | None]
"""Issues' threads by number, None for a number that names none"""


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
