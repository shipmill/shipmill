"""Spec 158 section 11 (D-217), S-158-37: a `shipmill gh` route a session runs by hand names its
changes from its own arguments and gh's output, and the item cache follows them as it follows an
operation's: labels move the row and the kept listing, a close or a merge drops the row and takes
the item out of the listing, a comment drops the row, and a `gh api` write names no change. Each
test runs `main` on a real item cache in the test checkout's state folder; gh is stood in for"""

import datetime as dt
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill.domain.items import change, label
from shipmill.domain.items import listing as items_listing
from shipmill.domain.items.change import Labelled
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName
from shipmill.domain.items.origin import Origin
from shipmill.domain.items.text_write import TextRecord, Went
from shipmill.domain.items.thread import Thread
from shipmill.domain.reference import ItemRef
from shipmill.forge.gh_route import RouteWrite, route_write
from shipmill.forge.gh_text import text_call
from shipmill.forge.item_hub import read_thread
from shipmill.host.origin_head import state_folder
from shipmill.ops.text_write import text_write
from shipmill.store import cache as store_cache
from shipmill.store.cache import Cache, Reads

from . import test_s158_settle as settle
from . import threads
from .gh_main import main
from .test_app import REPO, FakeSigner
from .test_app_gh import Host, checkout
from .test_app_gh import host as host  # noqa: F401  (the fixture)
from .test_app_token import MintApi
from .test_s166_store import LOCAL
from .text_rules import edit, unread

SEVEN = ItemRef(REPO, 7)
EIGHT = ItemRef(REPO, 8)  # an item no route here writes on: its row and listing entry stay
READ_AT = dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC)


@dataclass
class RouteGh(settle.Gh):
    """gh for a hand-run route as the host: the repo's visibility, then the write itself"""

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        if args[-2:] == ["--jq", ".visibility"]:
            self.calls.append(args)
            return 0, "public\n"
        if args[0] == "api" and "-f" in args:  # a comment's create by hand, as GitHub answers it
            self.calls.append(args)
            return 0, json.dumps({"id": 1, "html_url": f"https://github.com/{REPO}/issues/7#issuecomment-1"})
        return super().__call__(argv, env)


def warm(root: Path, login: str | None = None, waits: Sequence[items_listing.Blocker] = ()) -> Path:
    """The checkout's cache holding rows of 7 (waiting on waits in the listing) and 8 that login
    extracted (None: no App's, as the host's settle opens it), and the repo's listing of both just kept"""
    folder = state_folder(root)
    assert folder is not None
    reads = settle_reads(waits)
    cache = Cache(folder, reads, lambda: READ_AT, login=lambda: login, listed_mounts=LOCAL)
    try:
        cache.refresh(REPO)
        for ref, labels in ((SEVEN, ("focus",)), (EIGHT, ())):
            facts = ItemFacts(
                ref,
                Kind.ISSUE,
                title=f"issue {ref.number}",
                updated_at="2026-12-15T08:00:00Z",
                labels=label.Labels.of(labels),
                child_count=0,
            )
            assert cache.write(facts, READ_AT)
    finally:
        cache.close()
    return folder


def settle_reads(waits: Sequence[items_listing.Blocker] = ()) -> Reads:
    from .test_s158_write_through import NoReads

    reads = NoReads()
    reads.listings[REPO] = items_listing.Listing(
        {
            7: items_listing.Listed(7, Kind.ISSUE, "issue 7", READ_AT, label.Labels.of(["focus"]), tuple(waits)),
            8: items_listing.Listed(8, Kind.ISSUE, "issue 8", READ_AT, label.Labels.of([])),
        }
    )
    return reads


def rows(folder: Path, login: str | None = None) -> dict[ItemRef, ItemFacts]:
    cache = Cache(folder, store_cache.NoReads(), login=lambda: login, listed_mounts=LOCAL)
    try:
        return {ref: known.facts for ref in (SEVEN, EIGHT) if (known := cache.known(ref)) is not None}
    finally:
        cache.close()


def kept(folder: Path, login: str | None = None) -> items_listing.Listing | None:
    cache = Cache(folder, store_cache.NoReads(), login=lambda: login, listed_mounts=LOCAL)
    try:
        found = cache.kept_listing(REPO)
    finally:
        cache.close()
    return None if found is None else found[0]


def run(root: Path, host: Host, gh: RouteGh, args: Sequence[str], printed: str = "") -> int:
    """`shipmill gh <args>` as the host, gh stood in for by gh; an `issue create` prints printed"""
    return main(
        ["--repo", str(root), "gh", *args],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        gh_runner=lambda argv, env: gh(argv, env)[0],
        gh_feed=lambda argv, env, fed: gh(argv, env)[0],
        gh_tee=lambda argv, env, fed: (gh(argv, env)[0], printed),
    )


def routed(
    tmp_path: Path, host: Host, args: Sequence[str], printed: str = "", waits: Sequence[items_listing.Blocker] = ()
) -> tuple[Path, RouteGh]:
    root = checkout(tmp_path, settle.HOST_CONFIG)
    folder = warm(root, waits=waits)
    gh = RouteGh()
    assert run(root, host, gh, args, printed) == 0
    assert gh.calls and gh.calls[-1][: len(args[:2])] == list(args[:2])  # no request after the write
    return folder, gh


# proves: S-158-37
def test_s158_37_issue_edits_labels_update_the_row_and_the_listing(tmp_path: Path, host: Host) -> None:
    folder, _ = routed(tmp_path, host, ["issue", "edit", "7", "--add-label", "held", "--remove-label", "focus"])
    found = rows(folder)
    assert set(found) == {SEVEN, EIGHT}
    assert found[SEVEN].labels == label.Labels.of(["held"])
    listing = kept(folder)
    assert listing is not None and listing.items[7].labels == label.Labels.of(["held"])
    assert listing.items[8].labels == label.Labels.of([])


# proves: S-158-37
@pytest.mark.parametrize(
    "args",
    [["issue", "close", "7"], ["pr", "close", "7"], ["pr", "merge", "7", "--squash"]],
    ids=["issue close", "pr close", "pr merge"],
)
def test_s158_37_a_close_or_a_merge_drops_the_row_and_takes_the_item_out_of_the_listing(
    tmp_path: Path, host: Host, args: list[str]
) -> None:
    folder, _ = routed(tmp_path, host, args)
    assert set(rows(folder)) == {EIGHT}
    listing = kept(folder)
    assert listing is None or 7 not in listing.items  # gh gives no closed_at, so the listing goes (S-158-35)


# proves: S-158-37
def test_s158_37_a_reopen_drops_the_row_and_the_listing(tmp_path: Path, host: Host) -> None:
    folder, _ = routed(tmp_path, host, ["issue", "reopen", "7"])
    assert set(rows(folder)) == {EIGHT} and kept(folder) is None


# proves: S-158-37
@pytest.mark.parametrize(
    "args",
    [["issue", "comment", "7", "--body", "Rebased"], ["issue", "edit", "7", "--title", "New"]],
    ids=["a comment", "a route the table doesn't name"],
)
def test_s158_37_a_comment_or_an_unnamed_route_drops_the_row_alone(tmp_path: Path, host: Host, args: list[str]) -> None:
    folder, _ = routed(tmp_path, host, args)
    assert set(rows(folder)) == {EIGHT}
    listing = kept(folder)
    assert listing is not None and set(listing.items) == {7, 8}


# proves: S-171-39
def test_s171_39_a_comment_through_gh_api_drops_its_row_as_gh_issue_comment_does(tmp_path: Path, host: Host) -> None:
    folder, _ = routed(tmp_path, host, ["api", f"repos/{REPO}/issues/7/comments", "-f", "body=Rebased"])
    assert set(rows(folder)) == {EIGHT}
    listing = kept(folder)
    assert listing is not None and set(listing.items) == {7, 8}


# proves: S-158-37
def test_s158_37_an_issue_create_names_the_issue_its_url_gives_and_drops_the_listing(
    tmp_path: Path, host: Host
) -> None:
    printed = f"https://github.com/{REPO}/issues/51\n"
    folder, _ = routed(tmp_path, host, ["issue", "create", "--title", "Hold", "--body", "Why"], printed)
    assert set(rows(folder)) == {SEVEN, EIGHT}  # no row for #51: gh's URL gives no body or author
    assert kept(folder) is None  # nor its updatedAt, so the next items show lists the repo once


# proves: S-158-37
@pytest.mark.parametrize(
    "args",
    [
        ["issue", "edit", "7", "--add-label", "held"],
        ["issue", "close", "7", "-r", "not planned"],
        ["pr", "merge", "7", "--squash"],
    ],
    ids=["label edit", "close", "merge"],
)
def test_s158_37_a_failed_write_drops_its_rows_and_the_listing_it_may_have_moved(
    tmp_path: Path, host: Host, args: list[str]
) -> None:
    root = checkout(tmp_path, settle.HOST_CONFIG)
    folder = warm(root)

    def failing(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        return (0, "public\n") if list(argv[-2:]) == ["--jq", ".visibility"] else (1, "")

    code = main(
        ["--repo", str(root), "gh", *args],
        environ=host.env(),
        home=host.home,
        gh_capture=failing,
        gh_runner=lambda argv, env: failing(argv, env)[0],
        gh_feed=lambda argv, env, fed: failing(argv, env)[0],
    )
    assert code == 1
    assert set(rows(folder)) == {EIGHT}
    assert kept(folder) is None  # gh may have written it (#2490), so the listing can't say


# proves: S-158-37
@pytest.mark.parametrize(
    "args",
    [
        ["pr", "comment", "--body", "Rebased"],
        ["pr", "close", "fix/x"],
        ["pr", "reopen", "fix/x"],
        ["pr", "comment", "fix/x", "--body", "Rebased"],
    ],
    ids=["comment on the branch's", "close by branch", "reopen by branch", "comment by branch"],
)
def test_s158_37_a_pull_request_named_by_branch_or_none_drops_the_listing(
    tmp_path: Path, host: Host, args: list[str]
) -> None:
    folder, _ = routed(tmp_path, host, args)
    assert set(rows(folder)) == {SEVEN, EIGHT}  # a branch names no row without a read
    assert kept(folder) is None  # so the next list read deletes the pull request's stale row


# proves: S-158-37
@pytest.mark.parametrize(
    "args",
    [["issue", "edit", "7", "--add-label", "held", "--title", "New"], ["pr", "edit", "7", "--add-label", "held"]],
    ids=["labels beside a title", "a pull request's labels"],
)
def test_s158_37_labels_no_change_names_drop_the_row_and_the_listing(
    tmp_path: Path, host: Host, args: list[str]
) -> None:
    folder, _ = routed(tmp_path, host, args)
    assert set(rows(folder)) == {EIGHT} and kept(folder) is None


# proves: S-158-37
def test_s158_37_a_create_whose_url_wasnt_read_drops_the_listing(tmp_path: Path, host: Host) -> None:
    folder, _ = routed(tmp_path, host, ["issue", "create", "--title", "Hold", "--body", "Why"], printed="")
    assert set(rows(folder)) == {SEVEN, EIGHT} and kept(folder) is None


# proves: S-158-37
def test_s158_37_a_comment_on_an_issue_with_a_recorded_wait_drops_the_listing(tmp_path: Path, host: Host) -> None:
    waits = (items_listing.Blocker("x/y", 9, False, None, items_listing.Source.LINE),)
    folder, _ = routed(tmp_path, host, ["issue", "comment", "7", "--body", "Rebased"], waits=waits)
    assert set(rows(folder)) == {EIGHT} and kept(folder) is None  # its blockers are its records


# proves: S-158-37
def test_s158_37_a_route_in_a_checkout_with_no_item_cache_makes_none(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, settle.HOST_CONFIG)
    gh = RouteGh()
    assert run(root, host, gh, ["issue", "close", "7"]) == 0
    folder = state_folder(root)
    assert folder is not None and not list(folder.glob("items-v*.db"))


LABELS = tuple(Labelled(ref, (LabelName("a"), LabelName("b")), (LabelName("c"),)) for ref in (SEVEN, EIGHT))


class Hub:
    """An issue whose write ends as `went`"""

    app = False
    went = Went(0)

    def login(self) -> str:
        return "amy"

    def thread(self, ref: ItemRef) -> Thread:
        return read_thread(lambda *args: threads.rest_item(7) if "--paginate" not in args else "", ref, "amy")

    def head(self, ref: ItemRef) -> str:
        raise AssertionError(ref)

    def record(self, path: str) -> TextRecord:
        return TextRecord("Before.", None, SEVEN)

    def steps(self, ref: ItemRef) -> list[tuple[ItemRef, label.Labels]]:
        raise AssertionError(ref)

    def author(self, decided: int | None) -> str | None:
        return None

    def write(self, body: str | None) -> Went:
        return self.went


class Failed(Hub):
    went = Went(1)


CLOSED = (change.ItemClosed(SEVEN, None, None),)
# What an operation's Done and result name for each case: touched, wrote, unlisted, texts
WRITES: dict[str, tuple[Hub, list[str], tuple[object, ...]]] = {
    "comment": (Hub(), ["issue", "comment", "7", "-b", "x"], ((SEVEN,), (), (), (SEVEN,))),
    "comment edited": (Hub(), edit("x"), ((SEVEN,), (), (), (SEVEN,))),
    "labels of two items": (
        Hub(),
        ["issue", "edit", "7", "8", "--add-label", "a,b", "--remove-label", "c"],
        ((SEVEN, EIGHT), LABELS, (), ()),
    ),
    "a label both ways": (
        Hub(),
        ["issue", "edit", "7", "--add-label", "a", "--remove-label", "a"],
        ((SEVEN,), (), (REPO,), ()),
    ),
    "close by URL": (
        Hub(),
        ["issue", "close", f"https://github.com/{REPO}/issues/7"],
        ((SEVEN,), CLOSED, (), ()),
    ),
    "close by api": (
        Hub(),
        ["api", "-X", "PATCH", f"repos/{REPO}/issues/7", "-f", "state=closed"],
        ((SEVEN,), CLOSED, (), ()),
    ),
    "close that failed": (Failed(), ["issue", "close", "7"], ((SEVEN,), (), (REPO,), ())),
    "pr edit labels": (Hub(), ["pr", "edit", "7", "--add-label", "a"], ((SEVEN,), (), (REPO,), ())),
    "pr edit title": (Hub(), ["pr", "edit", "7", "--title", "t"], ((SEVEN,), (), (), ())),
    "create with no URL": (Hub(), ["issue", "create", "-t", "T", "-b", "x"], ((), (), (REPO,), ())),
}


# proves: S-158-37, S-171-39
@pytest.mark.parametrize("case", list(WRITES))
def test_s158_37_a_text_write_names_its_changes(case: str) -> None:
    hub, args, named = WRITES[case]
    call = text_call(args, REPO, unread)
    assert call is not None
    effect = text_write(hub, call.write, Origin.STEERED)
    found = effect.result
    assert (effect.done.touched, effect.done.wrote, found.unlisted, found.texts) == named


ROUTES: dict[str, tuple[list[str], RouteWrite]] = {
    "merge": (["pr", "merge", "7"], RouteWrite((SEVEN,), CLOSED)),
    "merge by branch": (["pr", "merge", "feature-branch"], RouteWrite(unlisted=(REPO,))),
    "read": (["issue", "view", "7"], RouteWrite()),
    "help": (["issue", "close", "7", "--help"], RouteWrite()),
    "another command": (["label", "create", "held"], RouteWrite()),
}


# proves: S-158-37
@pytest.mark.parametrize("case", list(ROUTES))
def test_s158_37_route_write_reads_its_changes_from_the_args_alone(case: str) -> None:
    args, named = ROUTES[case]
    assert route_write(args, REPO) == named


# proves: S-158-37
def test_s158_37_a_list_read_begun_before_an_unlist_keeps_no_listing(tmp_path: Path) -> None:
    folder = tmp_path / "cache"
    folder.mkdir()
    later = READ_AT + dt.timedelta(minutes=5)
    cache = Cache(folder, store_cache.NoReads(), lambda: later, listed_mounts=LOCAL)
    try:
        cache.unlist([REPO])
        listing = items_listing.Listing(
            {8: items_listing.Listed(8, Kind.ISSUE, "issue 8", READ_AT, label.Labels.of([]))}
        )
        assert not cache.keep(REPO, listing, READ_AT, None)  # its read began before the write
        assert cache.kept_listing(REPO) is None
    finally:
        cache.close()
