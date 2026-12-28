"""Spec 158, part 3: every `operations.Done` names the items it wrote on (`touched`), and
`operations.settle` alone drops their rows from the item cache; and `Gh`, the stand-in that the tests
of `shipmill gh`'s own routes run"""

import dataclasses
import datetime as dt
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import operations
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Change
from shipmill.domain.items.source import Known, Unread
from shipmill.domain.reference import ItemRef
from shipmill.store.cache import Cache, NoReads

from . import writes as wt
from .gh_main import main
from .test_app import REPO, FakeSigner
from .test_app_gh import Host, host
from .test_app_token import MintApi
from .test_s166_store import LOCAL

__all__ = ["host"]  # the fixture, shared with test_app_gh

BOT = "shipmill-demo[bot]"
HOST_CONFIG = '[agents]\nprompt = "/t"\nidentity = "host"\n'


def at(minute: int) -> str:
    return f"2026-11-20T10:{minute:02d}:00Z"


@dataclass
class Gh:
    """gh as `shipmill gh` runs it, its output captured: the viewer, open item 7 with these
    labels and body, its comments (login, association, body), the repo's labels, and the URL of
    each write. rows records, at each call, whether the cache in folder still holds item 7's row"""

    labels: tuple[str, ...] = ()
    body: str = ""
    thread: tuple[tuple[str, str, str], ...] = ()
    folder: Path | None = None
    calls: list[list[str]] = field(default_factory=list)
    rows: list[bool] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append(args)
        if self.folder is not None:
            self.rows.append(ItemRef(REPO, 7) in cached(self.folder, [ItemRef(REPO, 7)]))
        if args[:2] == ["api", "graphql"]:
            return 0, f"{BOT}\n"
        if args[:2] == ["api", "--paginate"] and args[2].endswith("/labels"):
            return 0, "project\nfocus\nheld\nplanned\nneeds-decision\ndecided\n"
        if args[:2] == ["api", "--paginate"]:
            jq = args[args.index("--jq") + 1]
            if "html_url" in jq:  # spec 150's rows: login, association, body, url
                return 0, "".join(
                    json.dumps([a, s, b, f"https://x/{i}"]) + "\n" for i, (a, s, b) in enumerate(self.thread)
                )
            rows = (json.dumps([a, s, b, at(i + 1), str(100 + i)]) for i, (a, s, b) in enumerate(self.thread))
            return 0, "".join(f"{row}\n" for row in rows)
        if args[:2] == ["label", "create"]:
            return 0, ""
        if args[0] == "api" and args[1].endswith("/comments"):  # spec 158 section 11: a comment's create
            number = int(args[1].split("/")[-2])
            return 0, wt.comment_answer(REPO, number, wt.body_of(args), BOT)
        if args[0] == "api":
            issue = {
                "state": "open",
                "title": "Head",
                "labels": [{"name": n} for n in self.labels],
                "body": self.body,
                "created_at": at(0),
                "user": {"login": BOT},  # #3067: the App opened it, so a plan's pair counts (D-62)
                "author_association": "NONE",
            }
            return 0, json.dumps(issue)
        if args[:2] == ["issue", "create"]:
            return 0, f"https://github.com/{REPO}/issues/51\n"
        if args[1] == "edit":
            return 0, ""
        return 0, f"https://github.com/{REPO}/issues/7#issuecomment-1\n"

    def writes(self) -> list[int]:
        """The index of each call that writes"""
        return [
            i
            for i, c in enumerate(self.calls)
            if wt.step(c) == wt.COMMENT or c[0] in ("issue", "pr", "label") or "-X" in c
        ]


def cached(folder: Path, refs: Iterable[ItemRef]) -> set[ItemRef]:
    """Which of refs the cache in folder holds a row of"""
    cache = Cache(folder, NoReads(), listed_mounts=LOCAL)
    try:
        return {ref for ref in refs if cache.known(ref) is not None}
    finally:
        cache.close()


def run(root: Path, host: Host, gh: Gh, args: Sequence[str]) -> int:
    return main(
        ["--repo", str(root), *args],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        gh_runner=lambda argv, env: gh(argv, env)[0],
        gh_feed=lambda argv, env, fed: gh(argv, env)[0],
        login=lambda: "amy",
    )


# -- S-158-23: Done.touched is required, and settle is the one path that drops a row --------


@dataclass
class Source:
    """A model.ItemSource that records what it was asked to forget"""

    forgotten: list[tuple[ItemRef, ...]] = field(default_factory=list)
    applied: list[tuple[Change, ...]] = field(default_factory=list)

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        raise AssertionError("settle reads nothing")

    def listed_at(self, repo: str) -> dt.datetime | None:
        raise AssertionError("settle reads nothing")

    def forget(self, refs: Iterable[ItemRef]) -> None:
        self.forgotten.append(tuple(refs))

    def apply(self, changes: Sequence[Change]) -> frozenset[ItemRef]:
        self.applied.append(tuple(changes))
        return frozenset()


# proves: S-158-23
def test_s158_23_done_requires_touched_and_settle_forgets_exactly_those() -> None:
    with pytest.raises(TypeError, match="touched"):
        operations.Done("u", False, False)  # type: ignore[call-arg]
    with pytest.raises(ShipmillError, match="ItemRefs alone"):
        operations.Done("u", False, False, touched=("o/r#7",))  # type: ignore[arg-type]
    with pytest.raises(ShipmillError, match="a dry run writes nothing"):
        operations.Done(None, True, False, touched=(ItemRef("o/r", 7),))
    source = Source()
    done = operations.Done("u", False, False, touched=(ItemRef("o/r", 7), ItemRef("o/r", 8)))
    assert operations.settle(done, source) is done
    assert operations.settle(dataclasses.replace(done, touched=()), source).touched == ()
    assert source.forgotten == [(ItemRef("o/r", 7), ItemRef("o/r", 8))]
    assert "touched" not in done.as_dict()
