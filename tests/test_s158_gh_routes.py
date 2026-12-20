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

from shipmill import item_cache, item_list, model
from shipmill.app_gh import RouteWrite, route_write
from shipmill.cli import main
from shipmill.model import ItemFacts, ItemRef, Kind, Labelled, LabelName

from . import test_s158_settle as settle
from .test_app import REPO, FakeSigner
from .test_app_gh import Host, checkout
from .test_app_gh import host as host  # noqa: F401  (the fixture)
from .test_app_token import MintApi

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


def warm(root: Path) -> Path:
    """The checkout's cache holding rows of 7 (labelled focus) and 8 that no App login extracted,
    as the host's settle opens it, and the repo's listing of both just kept"""
    folder = item_cache.state_folder(root)
    assert folder is not None
    reads = settle_reads()
    cache = item_cache.Cache(folder, reads, lambda: READ_AT)
    try:
        cache.refresh(REPO)
        for ref, labels in ((SEVEN, ("focus",)), (EIGHT, ())):
            facts = ItemFacts(
                ref,
                Kind.ISSUE,
                title=f"issue {ref.number}",
                updated_at="2026-12-15T08:00:00Z",
                labels=model.Labels.of(labels),
                child_count=0,
            )
            assert cache.write(facts, READ_AT)
    finally:
        cache.close()
    return folder


def settle_reads() -> item_cache.Reads:
    from .test_s158_write_through import NoReads

    reads = NoReads()
    reads.listings[REPO] = item_list.Listing(
        {
            7: item_list.Listed(7, Kind.ISSUE, "issue 7", READ_AT, model.Labels.of(["focus"])),
            8: item_list.Listed(8, Kind.ISSUE, "issue 8", READ_AT, model.Labels.of([])),
        }
    )
    return reads


def rows(folder: Path) -> dict[ItemRef, ItemFacts]:
    cache = item_cache.Cache(folder, item_cache.NoReads())
    try:
        return {ref: known.facts for ref in (SEVEN, EIGHT) if (known := cache.known(ref)) is not None}
    finally:
        cache.close()


def kept(folder: Path) -> item_list.Listing | None:
    cache = item_cache.Cache(folder, item_cache.NoReads())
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


def routed(tmp_path: Path, host: Host, args: Sequence[str], printed: str = "") -> tuple[Path, RouteGh]:
    root = checkout(tmp_path, settle.HOST_CONFIG)
    folder = warm(root)
    gh = RouteGh()
    assert run(root, host, gh, args, printed) == 0
    assert gh.calls and gh.calls[-1][: len(args[:2])] == list(args[:2])  # no request after the write
    return folder, gh


# proves: S-158-37
def test_s158_37_issue_edits_labels_update_the_row_and_the_listing(tmp_path: Path, host: Host) -> None:
    folder, _ = routed(tmp_path, host, ["issue", "edit", "7", "--add-label", "held", "--remove-label", "focus"])
    found = rows(folder)
    assert set(found) == {SEVEN, EIGHT}
    assert found[SEVEN].labels == model.Labels.of(["held"])
    listing = kept(folder)
    assert listing is not None and listing.items[7].labels == model.Labels.of(["held"])
    assert listing.items[8].labels == model.Labels.of([])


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


# proves: S-158-37
def test_s158_37_a_gh_api_write_names_no_change(tmp_path: Path, host: Host) -> None:
    folder, _ = routed(tmp_path, host, ["api", f"repos/{REPO}/issues/7/comments", "-f", "body=Rebased"])
    assert set(rows(folder)) == {SEVEN, EIGHT}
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
def test_s158_37_a_failed_write_drops_the_rows_it_touched_and_names_no_change(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, settle.HOST_CONFIG)
    folder = warm(root)

    def failing(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        return (0, "public\n") if list(argv[-2:]) == ["--jq", ".visibility"] else (1, "")

    code = main(
        ["--repo", str(root), "gh", "issue", "edit", "7", "--add-label", "held"],
        environ=host.env(),
        home=host.home,
        gh_capture=failing,
        gh_runner=lambda argv, env: failing(argv, env)[0],
        gh_feed=lambda argv, env, fed: failing(argv, env)[0],
    )
    assert code == 1
    assert set(rows(folder)) == {EIGHT}
    listing = kept(folder)
    assert listing is not None and listing.items[7].labels == model.Labels.of(["focus"])


# proves: S-158-37
@pytest.mark.parametrize(
    ("args", "printed", "found"),
    [
        (["issue", "comment", "7", "-b", "x"], "", RouteWrite((SEVEN,))),
        (
            ["issue", "edit", "7", "8", "--add-label", "a,b", "--remove-label", "c", "-R", REPO],
            "",
            RouteWrite(
                (SEVEN, EIGHT),
                tuple(Labelled(ref, (LabelName("a"), LabelName("b")), (LabelName("c"),)) for ref in (SEVEN, EIGHT)),
            ),
        ),
        (["issue", "edit", "7", "--add-label", "a", "--remove-label", "a"], "", RouteWrite((SEVEN,))),
        (
            ["issue", "close", f"https://github.com/{REPO}/issues/7"],
            "",
            RouteWrite((SEVEN,), (model.ItemClosed(SEVEN, None, None),)),
        ),
        (["pr", "merge", "feature-branch"], "", RouteWrite()),
        (["pr", "edit", "7", "--add-label", "a"], "", RouteWrite((SEVEN,))),
        (["issue", "view", "7"], "", RouteWrite()),
        (["issue", "close", "7", "--help"], "", RouteWrite()),
        (["api", "-X", "PATCH", f"repos/{REPO}/issues/7", "-f", "state=closed"], "", RouteWrite()),
        (["issue", "create", "-t", "T", "-b", "x", "--web"], "", RouteWrite()),
        (["label", "create", "held"], "", RouteWrite()),
    ],
    ids=[
        "comment",
        "labels of two items",
        "a label both ways",
        "close by URL",
        "merge by branch",
        "pr edit",
        "read",
        "help",
        "gh api",
        "create with no URL",
        "another command",
    ],
)
def test_s158_37_route_write_reads_its_changes_from_the_args_alone(
    args: list[str], printed: str, found: RouteWrite
) -> None:
    assert route_write(args, REPO, printed) == found
