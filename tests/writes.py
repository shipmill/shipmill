"""Spec 158 section 11: the changes a fake hub's writes name, as GitHub's answer would give them"""

import datetime as dt
import json
import re
from pathlib import Path

from shipmill.domain import author as domain_author
from shipmill.domain import reference
from shipmill.domain.items import change, kind, label

AT = dt.datetime(2026, 12, 20, 12, 0, tzinfo=dt.UTC)
APP = domain_author.Author("shipmill-demo[bot]", domain_author.Association.NONE, True)
_URL = re.compile(
    r"https://github\.com/(?P<repo>[^/]+/[^/]+)/(?:issues|pull)/(?P<number>\d+)(?:#issuecomment-(?P<id>\d+))?"
)


def posted(url: str, body: str, author: domain_author.Author = APP, at: dt.datetime = AT) -> change.Commented:
    """The comment a write posted at url, with body"""
    found = _URL.fullmatch(url)
    assert found is not None, url
    ref = reference.ItemRef(found["repo"], int(found["number"]))
    return change.Commented(ref, int(found["id"] or 1), author, body, at, url)


def edited(url: str, body: str, at: dt.datetime = AT) -> change.CommentEdited:
    found = _URL.fullmatch(url)
    assert found is not None and found["id"] is not None, url
    return change.CommentEdited(reference.ItemRef(found["repo"], int(found["number"])), int(found["id"]), body, at, url)


def labelled(repo: str, number: int, add: str | None = None, remove: str | None = None) -> change.Labelled:
    return change.Labelled(
        reference.ItemRef(repo, number),
        () if add is None else (label.LabelName(add),),
        () if remove is None else (label.LabelName(remove),),
    )


def filed(url: str, title: str, labels: tuple[str, ...] = ()) -> change.Created:
    found = _URL.fullmatch(url)
    assert found is not None, url
    ref = reference.ItemRef(found["repo"], int(found["number"]))
    return change.Created(ref, kind.Kind.ISSUE, title, url, labels=label.Labels.of(labels))


def comment_answer(
    repo: str, number: int, body: str, login: str = APP.login, id: int = 1, at: str = "", url: str = ""
) -> str:
    """GitHub's JSON answer to a comment's create through `gh api`, as a fake gh prints it; url
    in place of the comment's own when given"""
    return json.dumps(
        {
            "id": id,
            "user": {"login": login, "type": "Bot" if login.endswith("[bot]") else "User"},
            "author_association": "NONE",
            "body": body,
            "created_at": at or change.github_time(AT),
            "html_url": url or f"https://github.com/{repo}/issues/{number}#issuecomment-{id}",
        }
    )


def body_of(args: list[str]) -> str:
    """The body a `gh api` write's args carry, inline (`-f body=`) or in a file (`-F body=@path`)"""
    for flag, value in zip(args, args[1:], strict=False):
        if flag in ("-f", "-F") and value.startswith("body="):
            text = value.removeprefix("body=")
            return Path(text[1:]).read_text(encoding="utf-8") if flag == "-F" and text.startswith("@") else text
    raise AssertionError(f"no body in {args}")


def edited_answer(repo: str, number: int, body: str, id: int, at: str = "") -> str:
    """GitHub's JSON answer to a comment's edit through `gh api -X PATCH`, as a fake gh prints it"""
    return json.dumps(
        {
            "id": id,
            "body": body,
            "updated_at": at or change.github_time(AT),
            "html_url": f"https://github.com/{repo}/issues/{number}#issuecomment-{id}",
        }
    )


COMMENT = ["api", "comments"]  # a comment's create through gh api, as step names it


def step(call: list[str]) -> list[str]:
    """A gh call's first two words, a comment's create through gh api named COMMENT"""
    if (
        call[0] == "api"
        and len(call) > 1
        and call[1].endswith("/comments")
        and any(a.startswith("body=") for a in call)
    ):
        return COMMENT
    return call[:2]


def writes(calls: list[list[str]]) -> list[list[str]]:
    """The steps of the calls that write an issue: a comment's create, an `issue|pr` command"""
    return [step(c) for c in calls if step(c) == COMMENT or c[0] in ("issue", "pr")]
