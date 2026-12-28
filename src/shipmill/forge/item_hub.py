"""The item hubs of `domain.items.hub` on GitHub, every call through one writer"""

import functools
import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Change, Commented, CommentEdited, Created, ItemClosed, Labelled
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.items.item import Closed
from shipmill.domain.items.item_text import timestamp
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName, Labels
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.reference import ItemRef
from shipmill.forge.write_answers import comment_edited, commented, created, item_closed, write_answer
from shipmill.forge.writer import Writer

VIEWER = ("api", "graphql", "-f", "query={viewer{login}}", "--jq", ".data.viewer.login")
COMMENTS = (
    '.[] | [(.user.login // "ghost"), (.author_association // "NONE"), (.body // ""), .created_at, '
    '((.id // "") | tostring), (.updated_at // "")] | @json'
)


class Sender(Protocol):
    """What the hub calls gh through: `forge.writer.Writer`, or a release command's writer in its job"""

    @property
    def repo(self) -> str: ...

    @property
    def app(self) -> bool: ...

    def read(self, *args: str) -> str: ...

    def sent(self, body: str) -> str: ...

    def write(self, ref: ItemRef | None, args: Sequence[str], stdin: str | None = None) -> str: ...


class ItemHub[W: Sender = Writer]:
    """Reads an item and writes on it as the identity the writer chose"""

    def __init__(self, writer: W) -> None:
        self._writer = writer
        self.viewer = functools.cache(self._viewer)

    @property
    def repo(self) -> str:
        return self._writer.repo

    def _viewer(self) -> str:
        """The login the writer writes as: the App's bot, or the host's"""
        login = self._writer.read(*VIEWER).strip()
        if not login:
            raise ShipmillError("gh api graphql named no viewer, so shipmill's own comments can't be told")
        return login

    def bot(self) -> str | None:
        """The App's bot login, by which the item cache's rows were read; None where no App writes"""
        return self.viewer() if self._writer.app else None

    def thread(self, number: int) -> Thread:
        return read_thread(self._writer.read, ItemRef(self.repo, number), self.viewer())

    def vet(self, body: str) -> None:
        self._writer.sent(body)

    def comment(self, ref: ItemRef, body: str) -> Commented:
        sent = self._writer.sent(body)
        route = f"repos/{ref.repo}/issues/{ref.number}/comments"
        return self._answered(ref, [route], {"body": sent}, functools.partial(commented, ref, sent))

    def edit_comment(self, ref: ItemRef, comment: int, body: str) -> CommentEdited:
        sent = self._writer.sent(body)
        route = f"repos/{ref.repo}/issues/comments/{comment}"
        return self._answered(ref, ["-X", "PATCH", route], {"body": sent}, functools.partial(comment_edited, ref, sent))

    def add_label(self, thread: Thread, label: str) -> Labelled:
        self._label(thread, "--add-label", label)
        return Labelled(thread.ref, (LabelName(label),), ())

    def remove_label(self, thread: Thread, label: str) -> Labelled:
        self._label(thread, "--remove-label", label)
        return Labelled(thread.ref, (), (LabelName(label),))

    def _label(self, thread: Thread, flag: str, label: str) -> None:
        group = "pr" if thread.kind is Kind.PULL else "issue"
        self._writer.write(thread.ref, [group, "edit", str(thread.ref.number), "-R", thread.ref.repo, flag, label])

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> Created:
        sent = self._writer.sent(body)
        route = f"repos/{self.repo}/issues"
        given = {"title": title, "body": sent, "labels": list(labels)}
        out = self._writer.write(None, _api([route]), json.dumps(given))
        answer = _change(None, lambda: write_answer(out, f"gh api {route}"))
        number = answer.get("number")
        if type(number) is not int:
            raise Unsettled(None, f"gh api {route} filed an issue and named no number", landed=True)
        ref = ItemRef(self.repo, number)
        return _change(ref, lambda: created(ref, title, sent, answer, f"gh api {route}"))

    def close_issue(self, ref: ItemRef, reason: Closed) -> ItemClosed:
        route = f"repos/{ref.repo}/issues/{ref.number}"
        fields = {"state": "closed", "state_reason": reason.value.lower()}
        return self._answered(ref, ["-X", "PATCH", route], fields, functools.partial(item_closed, ref))

    def _answered[C: Change](
        self, ref: ItemRef, words: list[str], fields: object, change: Callable[[Mapping[str, Any], str], C]
    ) -> C:
        """The change a `gh api` write on ref made, from GitHub's answer"""
        out = self._writer.write(ref, _api(words), json.dumps(fields))
        what = f"gh api {words[-1]}"
        return _change(ref, lambda: change(write_answer(out, what), what))


def read_thread(read: Callable[..., str], ref: ItemRef, viewer: str) -> Thread:
    """The item and every comment on it, by two reads of gh; viewer is the login the writer writes as"""
    route = f"repos/{ref.repo}/issues/{ref.number}"
    try:
        item = json.loads(read("api", route))
        pages = read("api", "--paginate", f"{route}/comments", "--jq", COMMENTS)
        rows = [json.loads(line) for line in pages.splitlines() if line.strip()]
    except json.JSONDecodeError:
        raise ShipmillError(f"gh api {route} answered no JSON, so {ref} can't be read") from None
    if not isinstance(item, dict) or item.get("state") not in ("open", "closed"):
        raise ShipmillError(f"gh api {route} answered no issue's state, so {ref} can't be read")
    kind = Kind.PULL if "pull_request" in item else Kind.ISSUE
    page = f"https://github.com/{ref.repo}/{'pull' if kind is Kind.PULL else 'issues'}/{ref.number}"
    return Thread(
        ref,
        kind,
        item["state"] == "open",
        str(item.get("title") or ""),
        Labels.of(str(label["name"]) for label in item.get("labels") or []),
        Post(
            _author(str((item.get("user") or {}).get("login") or "ghost"), item.get("author_association")),
            timestamp(str(item["created_at"])),
            str(item.get("body") or ""),
            url=page,
        ),
        tuple(_post(row, page) for row in rows),
        viewer,
    )


def _api(words: list[str]) -> list[str]:
    """A `gh api` write whose fields come on stdin, so no text passes through a file or a word"""
    return ["api", *words, "--input", "-"]


def _change[T](ref: ItemRef | None, read: Callable[[], T]) -> T:
    """What read makes of the answer to a write that went through"""
    try:
        return read()
    except ShipmillError as error:
        raise Unsettled(ref, f"the write on {ref or 'a new item'} went through, but {error}", landed=True) from error


def _author(login: str, association: object) -> Author:
    return Author(login, Association(str(association or "NONE")), login.endswith("[bot]"))


def _post(row: list[Any], page: str) -> Post:
    login, association, body, at, given, updated = (str(cell) for cell in row)
    return Post(
        _author(login, association),
        timestamp(at),
        body,
        int(given) if given else None,
        timestamp(updated) if updated not in ("", at) else None,
        f"{page}#issuecomment-{given}" if given else page,
    )
