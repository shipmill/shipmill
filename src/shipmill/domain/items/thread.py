"""An item with its comments' texts, as an operation reads it before a write"""

import datetime as dt
from dataclasses import dataclass, replace

from shipmill.domain.author import Association, Author
from shipmill.domain.items.issue_origin import body_marks
from shipmill.domain.items.item import ItemFacts, Remark, TextFacts
from shipmill.domain.items.item_text import own_text, same_login, text_asks, text_marks
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.codec import CommentRef
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True)
class Post:
    """One comment with its text"""

    author: Author
    at: dt.datetime
    body: str
    id: int | None = None
    edited: dt.datetime | None = None
    url: str | None = None


@dataclass(frozen=True, slots=True)
class Thread:
    """An issue or a pull request and every comment on it, oldest first. `viewer` is the login the
    writer writes as, which tells shipmill's own texts from a person's"""

    ref: ItemRef
    kind: Kind
    open: bool
    title: str
    labels: Labels
    opened: Post
    posts: tuple[Post, ...]
    viewer: str

    def remarks(self, app: str | None = None) -> tuple[Remark, ...]:
        """The comments as facts, in the same places as `posts`. With `app`, a login, a text by
        anyone else holds no marker (D-62)"""
        owner, name = self.ref.repo.split("/")
        found = []
        for post in self.posts:
            marks, malformed = text_marks(post.body, post.author, post.at, (owner, name), app)
            own = own_text(post.body, post.author, app)
            writer = app or (self.viewer if same_login(post.author.login, self.viewer) else None)
            asks = text_asks(post.body, post.author, writer, marks)
            found.append(Remark(post.author, post.at, own, post.id, post.edited, marks, malformed, asks))
        return tuple(found)

    def facts(self, app: str | None = None) -> ItemFacts:
        """The item as a rule over facts reads it: its body and its comments, as `remarks` gives them"""
        opened, (owner, name) = self.opened, self.ref.repo.split("/")
        own, marks, malformed = body_marks(opened.body, opened.author, self.labels, opened.at, (owner, name), app)
        body = TextFacts(CommentRef(None), opened.author, opened.at, opened.edited, own, marks, malformed)
        said = self.remarks(app)
        return ItemFacts(
            self.ref, self.kind, self.open, labels=self.labels, author=opened.author, comments=said, body=body
        )

    def with_post(self, post: Post) -> Thread:
        """The thread once `post` is its newest comment"""
        return replace(self, posts=(*self.posts, post))

    def as_posted(self, body: str) -> Thread:
        """The thread as its readers find it once shipmill's writer has posted `body`"""
        writer = Author(self.viewer, Association.NONE, self.viewer.endswith("[bot]"))
        return self.with_post(Post(writer, self.after(), marked(body)))

    def after(self) -> dt.datetime:
        """A time after every comment, when the next one is posted at the earliest"""
        return max(post.at for post in (self.opened, *self.posts)) + dt.timedelta(seconds=1)
