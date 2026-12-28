"""GitHub's JSON answer to a write, read as the change it made (S-158-32): what the item cache follows"""

import datetime as dt
import json
from collections.abc import Mapping
from typing import Any

from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Commented, CommentEdited, Created, ItemClosed
from shipmill.domain.items.item import Closed
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.reference import ItemRef

REASONS = {"completed": Closed.COMPLETED, "not_planned": Closed.NOT_PLANNED, "duplicate": Closed.DUPLICATE}


def write_answer(out: str, what: str) -> dict[str, Any]:
    """Spec 158 section 11: GitHub's JSON answer to a `gh api` write, an object"""
    try:
        found = json.loads(out)
    except json.JSONDecodeError:
        raise ShipmillError(f"{what} answered no JSON, so the write's facts can't be read") from None
    if not isinstance(found, dict):
        raise ShipmillError(f"{what} answered {out.strip()[:80]!r}, no object")
    return found


def answer_time(answer: Mapping[str, Any], name: str, what: str) -> dt.datetime:
    """A time GitHub's answer gives, in UTC; exit 2 on one it doesn't"""
    value = answer.get(name)
    if not isinstance(value, str):
        raise ShipmillError(f"{what} answered no {name}")
    try:
        return dt.datetime.fromisoformat(value).astimezone(dt.UTC)
    except ValueError:
        raise ShipmillError(f"{what} answered {name} {value!r}, no time") from None


def answer_author(answer: Mapping[str, Any], what: str) -> Author:
    """Who GitHub's answer says wrote it: REST's `user.login` (a Bot's with `[bot]`), its
    `author_association`, and whether its `user.type` is Bot"""
    user = answer.get("user") or {}
    try:
        return Author(
            str(user.get("login") or "ghost"),
            Association(str(answer.get("author_association") or "NONE")),
            user.get("type") == "Bot",
        )
    except ValueError:
        raise ShipmillError(f"{what} answered an author GitHub doesn't give: {user!r}") from None


def commented(ref: ItemRef, sent: str, answer: Mapping[str, Any], what: str) -> Commented:
    """S-158-32: the comment a write posted, from GitHub's answer (its id, author, body as stored,
    created_at and html_url); the text sent where the answer holds no body"""
    found = answer.get("id")
    if type(found) is not int:
        raise ShipmillError(f"{what} answered no comment id")
    body = answer.get("body")
    url = answer.get("html_url")
    if not isinstance(url, str) or not url:
        raise ShipmillError(f"{what} answered no comment URL")
    return Commented(
        ref,
        found,
        answer_author(answer, what),
        body if isinstance(body, str) else sent,
        answer_time(answer, "created_at", what),
        url,
    )


def comment_edited(ref: ItemRef, sent: str, answer: Mapping[str, Any], what: str) -> CommentEdited:
    """S-158-32: a comment a write rewrote, from GitHub's answer (its id, body, updated_at, html_url)"""
    found = answer.get("id")
    if type(found) is not int:
        raise ShipmillError(f"{what} answered no comment id")
    body = answer.get("body")
    url = answer.get("html_url")
    if not isinstance(url, str) or not url:
        raise ShipmillError(f"{what} answered no comment URL")
    edited = answer_time(answer, "updated_at", what)
    return CommentEdited(ref, found, body if isinstance(body, str) else sent, edited, url)


def item_closed(ref: ItemRef, answer: Mapping[str, Any], what: str) -> ItemClosed:
    """S-158-32: a close a write made, from GitHub's answer to the PATCH (`closed_at`,
    `closed_by.login`, `state_reason`)"""
    if answer.get("state") != "closed":
        raise ShipmillError(f"{what} answered state {answer.get('state')!r}, not closed")
    at = answer_time(answer, "closed_at", what) if answer.get("closed_at") else None
    by = (answer.get("closed_by") or {}).get("login")
    reason = answer.get("state_reason")
    closed = REASONS.get(str(reason)) if reason else None
    return ItemClosed(ref, at, str(by) if by else None, closed)


def created(ref: ItemRef, title: str, sent: str, answer: Mapping[str, Any], what: str) -> Created:
    """S-158-32: an issue a write filed, from GitHub's answer (its body as stored, labels,
    assignees, author, created_at, updated_at and html_url)"""
    url = answer.get("html_url")
    if not isinstance(url, str) or not url:
        raise ShipmillError(f"{what} answered no issue URL")
    body = answer.get("body")
    labels = Labels.of(str(label["name"]) for label in answer.get("labels") or [] if isinstance(label, dict))
    people = tuple(str(a["login"]) for a in answer.get("assignees") or [] if isinstance(a, dict) and a.get("login"))
    return Created(
        ref,
        Kind.PULL if "pull_request" in answer else Kind.ISSUE,
        str(answer.get("title") or title),
        url,
        body if isinstance(body, str) else sent,
        labels,
        answer_author(answer, what) if answer.get("user") else None,
        answer_time(answer, "created_at", what) if answer.get("created_at") else None,
        answer_time(answer, "updated_at", what) if answer.get("updated_at") else None,
        people,
    )
