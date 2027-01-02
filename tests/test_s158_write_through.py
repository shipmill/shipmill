"""Spec 158 section 11 (D-217): shipmill's own writes name their changes (`model.Change`), and
the item cache follows them: the row of each item a change names is rewritten from GitHub's
answer to the write, or dropped, and the repo's kept listing follows in the same transaction.
Each test runs on a real item cache in a temporary folder; gh is stood in for"""

import copy
import dataclasses
import datetime as dt
import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain import author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import answers, item, label, link, readings
from shipmill.domain.items import change as items_change
from shipmill.domain.items import listing as items_listing
from shipmill.domain.items.change import Rewritten
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.source import Known, Unread
from shipmill.domain.marks import codec
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts
from shipmill.forge.issue_gh import GhCli, WriteThrough
from shipmill.host.origin_head import state_folder
from shipmill.store.cache import Cache, Reads
from shipmill.store.codec import EXTRACTION, encode
from shipmill.store.follow import follow

from . import items, questions, threads
from . import test_s158_triage_facts as nodes
from . import test_s160_pr_depends as pr_depends
from . import writes as wt
from .test_app import REPO as APP_REPO
from .test_progress_wait import as_app as as_app  # noqa: F401  (the fixture)
from .test_progress_wait import host as host  # noqa: F401  (the fixture)
from .test_s158_item_cache import decoded
from .test_s166_store import LOCAL
from .test_triage_state import forward, open_issue

REPO = "o/r"
BOT = nodes.BOT
APP = author.Author(BOT, author.Association.NONE, True)
READ_AT = dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC)
LATER = dt.datetime(2026, 12, 15, 10, 0, tzinfo=dt.UTC)  # the write, after the row was read
DAY = dt.timedelta(days=1)
SEVEN = ItemRef(REPO, 7)
STATUS = 7001  # the App's status comment on #7, which a progress write edits


def at(minute: int) -> dt.datetime:
    return nodes.T0 + dt.timedelta(minutes=minute)


def iso(when: dt.datetime) -> str:
    return items_change.github_time(when)


class NoReads:
    """store.cache.Reads that GitHub is never asked through: a read fails the test, and each
    ref asked of items is kept, so a test can see which rows were read again"""

    def __init__(self, forge: dict[ItemRef, ItemFacts] | None = None) -> None:
        self.forge = forge or {}
        self.asked: list[list[ItemRef]] = []
        self.listed: list[str] = []
        self.listings: dict[str, items_listing.Listing] = {}

    def listing(self, repo: str, recorded: object = None) -> items_listing.Listing:
        self.listed.append(repo)
        return self.listings.get(repo, items_listing.Listing({}))

    def items(self, refs: Sequence[ItemRef]) -> dict[ItemRef, ItemFacts | Unread]:
        self.asked.append(list(refs))
        return {r: self.forge[r] for r in refs}


def opened(folder: Path, reads: Reads, login: str | None = BOT, **more: Any) -> Cache:
    return Cache(folder, reads, lambda: LATER, listed_mounts=nodes.LOCAL, login=lambda: login, **more)


def facts_of(node: dict[str, Any]) -> ItemFacts:
    """An issue's facts as the item cache's full read extracts them with the App's login"""
    return item_facts.issue_facts(copy.deepcopy(node), nodes.REPO, BOT)


def row(folder: Path, ref: ItemRef) -> ItemFacts | None:
    cache = opened(folder, NoReads())
    try:
        known = cache.known(ref)
    finally:
        cache.close()
    return None if known is None else known.facts


def stored(folder: Path, facts: ItemFacts, login: str | None = BOT, **more: Any) -> None:
    cache = opened(folder, NoReads(), login, **more)
    try:
        assert cache.write(facts, READ_AT)
    finally:
        cache.close()


def applied(folder: Path, changes: Sequence[items_change.Change], login: str | None = BOT) -> frozenset[ItemRef]:
    cache = opened(folder, NoReads(), login)
    try:
        return cache.apply(changes)
    finally:
        cache.close()


def through_row(tmp_path: Path, facts: ItemFacts, after: ItemFacts) -> tuple[ItemFacts | None, ItemFacts]:
    """The row a full read's facts give once they are written; and the row of the full read
    after the write, both through the codec, for comparison"""
    full = tmp_path / "full"
    stored(full, after)
    again = row(full, after.ref)
    assert again is not None
    return row(tmp_path / "cache", facts.ref), again


# -- S-158-32: apply_change gives the row a full read after the write gives --------------------


def base() -> dict[str, Any]:
    """Issue #7 as the item cache's read reads it: amy's comment, then the App's status comment"""
    node = nodes.issue(nodes.said("Looks right"), labels=("project",))
    status = {**nodes.said(marked("Status: rebased"), BOT, "NONE", 10), "databaseId": STATUS}
    node["comments"]["nodes"].append(status)
    return node


def blocker(number: int) -> dict[str, Any]:
    return {
        "number": number,
        "state": "OPEN",
        "stateReason": None,
        "closedAt": None,
        "repository": {"nameWithOwner": REPO},
    }


def commented(node: dict[str, Any]) -> items_change.Change:
    body = marked("Decision by `@amy`: option 1.\n<!-- shipmill:relay by=amy option=1 -->")
    node["comments"]["nodes"].append({**nodes.said(body, BOT, "NONE", 90), "databaseId": 7002})
    return items_change.Commented(
        SEVEN, 7002, APP, body, at(90), f"https://github.com/{REPO}/issues/7#issuecomment-7002"
    )


def asked(node: dict[str, Any]) -> items_change.Change:
    """A needs-decision question, whose asks the facts keep (S-160-18)"""
    body = questions.question(asked_for=("scope: src/a.py",))
    node["comments"]["nodes"].append({**nodes.said(body, BOT, "NONE", 90), "databaseId": 7002})
    return items_change.Commented(
        SEVEN, 7002, APP, body, at(90), f"https://github.com/{REPO}/issues/7#issuecomment-7002"
    )


def edited(node: dict[str, Any]) -> items_change.Change:
    body = marked("Status: green")
    status = next(c for c in node["comments"]["nodes"] if c.get("databaseId") == STATUS)
    status.update(body=body, lastEditedAt=iso(at(95)))
    return items_change.CommentEdited(
        SEVEN, STATUS, body, at(95), f"https://github.com/{REPO}/issues/7#issuecomment-{STATUS}"
    )


def labelled(node: dict[str, Any]) -> items_change.Change:
    node["labels"]["nodes"].append({"name": "held"})
    return wt.labelled(REPO, 7, add="held")


def unlabelled(node: dict[str, Any]) -> items_change.Change:
    node["labels"]["nodes"] = []
    return wt.labelled(REPO, 7, remove="project")


def closed(node: dict[str, Any]) -> items_change.Change:
    node.update(state="CLOSED", closedAt=iso(at(100)), stateReason="NOT_PLANNED")
    return items_change.ItemClosed(SEVEN, at(100), BOT, item.Closed.NOT_PLANNED)


def linked(node: dict[str, Any]) -> items_change.Change:
    node["blockedBy"]["nodes"].append(blocker(8))
    return items_change.Linked(SEVEN, ItemRef(REPO, 8))


def child(node: dict[str, Any]) -> items_change.Change:
    node["subIssues"]["nodes"].append(blocker(9))
    return items_change.Linked(SEVEN, ItemRef(REPO, 9), link.LinkKind.CHILD)


WRITES: dict[str, Callable[[dict[str, Any]], items_change.Change]] = {
    "commented": commented,
    "asked": asked,
    "comment edited": edited,
    "labelled": labelled,
    "unlabelled": unlabelled,
    "closed": closed,
    "linked": linked,
    "child linked": child,
}


# proves: S-158-32
@pytest.mark.parametrize("kind", list(WRITES))
def test_s158_32_a_written_row_equals_the_full_read_after_the_write(tmp_path: Path, kind: str) -> None:
    before = base()
    after = copy.deepcopy(before)
    change = WRITES[kind](after)  # the fake GitHub applies the write to its node
    facts = facts_of(before)
    stored(tmp_path / "cache", facts)
    assert applied(tmp_path / "cache", [change]) == {SEVEN}
    expected = facts_of(after)
    if isinstance(change, items_change.ItemClosed):
        # the full read asks no close event; the write's answer names it, as section 11's table says
        assert expected.close is None
        expected = dataclasses.replace(expected, close=item.CloseEvent(at(100), BOT))
    got, full = through_row(tmp_path, facts, expected)
    assert got is not None
    assert dataclasses.replace(got, updated_at=full.updated_at) == full
    assert [c.asks for c in got.comments if c.asks] == (
        [answers.ask_hashes("Asked for: scope: src/a.py")] if kind == "asked" else []
    )
    assert got.updated_at == facts.updated_at  # left as the row had it, as read_at is


def known_row(folder: Path, ref: ItemRef) -> Known | None:
    cache = opened(folder, NoReads())
    try:
        return cache.known(ref)
    finally:
        cache.close()


def test_4040_a_write_through_marks_when_it_changed_the_row_and_keeps_read_at(tmp_path: Path) -> None:
    node = base()
    stored(tmp_path, facts_of(node))
    read = known_row(tmp_path, SEVEN)
    assert read is not None and (read.read_at, read.written_at, read.changed_at) == (READ_AT, None, READ_AT)
    assert applied(tmp_path, [commented(node)]) == {SEVEN}
    written = known_row(tmp_path, SEVEN)
    assert written is not None and (written.read_at, written.written_at, written.changed_at) == (READ_AT, LATER, LATER)
    cache = opened(tmp_path, NoReads({SEVEN: facts_of(node)}))
    try:  # a read after it is as read again
        (again,) = cache.read([SEVEN], max_age=dt.timedelta(0)).values()
    finally:
        cache.close()
    assert isinstance(again, Known) and again.written_at is None
    fresh = known_row(tmp_path, SEVEN)
    assert fresh is not None and fresh.written_at is None and fresh.changed_at == fresh.read_at == LATER


def test_4040_a_row_with_no_written_at_is_as_read(tmp_path: Path) -> None:
    """A row an older shipmill wrote, whose record has no written_at, changed when it was read"""
    encoded = encode(facts_of(base()), READ_AT, LATER)
    assert decoded(encoded).changed_at == LATER
    found = decoded(encoded, {k: v for k, v in encoded.row.items() if k != "written_at"})
    assert (found.read_at, found.written_at, found.changed_at) == (READ_AT, None, READ_AT)


# proves: S-158-32
def test_s158_32_unlinking_gives_the_full_reads_row_too(tmp_path: Path) -> None:
    before = base()
    before["blockedBy"]["nodes"].append(blocker(8))
    after = copy.deepcopy(before)
    after["blockedBy"]["nodes"] = []
    stored(tmp_path / "cache", facts_of(before))
    applied(tmp_path / "cache", [items_change.Unlinked(SEVEN, ItemRef(REPO, 8))])
    got, full = through_row(tmp_path, facts_of(before), facts_of(after))
    assert got is not None and dataclasses.replace(got, updated_at=full.updated_at) == full


# proves: S-158-32
def test_s158_32_a_pull_requests_wait_comment_drops_its_row_as_its_waits_on_moved(tmp_path: Path) -> None:
    """#3204 review: a pull request's wait is its newest waits-on comment (pull_depends), so a
    full read after `shipmill wait` on it waits on the item; a row kept with the comment appended
    would wait on nothing"""
    before = pr_depends.fact_node(pr_depends.node(body=items.body("Builds the parser")))
    after = copy.deepcopy(before)
    body = threads.waits_on("o/r#12", "the schema", repo=REPO)
    after["comments"]["nodes"].append(pr_depends.comment(body, login=BOT.removesuffix("[bot]")))
    full = item_facts.pull_facts(copy.deepcopy(after), nodes.REPO, BOT)
    assert full.waits_on == (ItemRef(REPO, 12),)
    stored(tmp_path, item_facts.pull_facts(copy.deepcopy(before), nodes.REPO, BOT))
    url = f"https://github.com/{REPO}/pull/7#issuecomment-501"
    assert applied(tmp_path, [items_change.Commented(SEVEN, 501, APP, body, at(90), url)]) == frozenset()
    assert row(tmp_path, SEVEN) is None


# proves: S-158-32
def test_s158_32_a_reading_of_the_body_drops_the_row_as_its_depends_moved(tmp_path: Path) -> None:
    """#3204 review: a reading of a person's body binds its `depends=` into the issue's waits_on
    (body_depends), so `readings record --of body depends=...` moves what the issue waits on"""
    before = base()
    after = copy.deepcopy(before)
    reading = next(c for c in after["comments"]["nodes"] if c.get("databaseId") == 9007)
    mark = codec.Marker.of(
        codec.READ_KIND,
        REPO,
        of=codec.CommentRef(None),
        edited=nodes.stamp(nodes.OPENED),
        v=codec.READ_VERSION,
        depends=(ItemRef(REPO, 12),),
    )
    body = readings.bodies([mark], REPO)[0]
    reading.update(body=body, lastEditedAt=iso(at(95)))
    assert facts_of(after).waits_on == (ItemRef(REPO, 12),)
    stored(tmp_path, facts_of(before))
    url = f"https://github.com/{REPO}/issues/7#issuecomment-9007"
    assert applied(tmp_path, [items_change.CommentEdited(SEVEN, 9007, body, at(95), url)]) == frozenset()
    assert row(tmp_path, SEVEN) is None


def filed_node(number: int = 51) -> dict[str, Any]:
    body = marked("Hold the lane: the deploy failed.")
    node = open_issue(number, [], ("shipmill-hold",))
    node.update(
        title="Hold: deploy failed",
        body=body,
        author=nodes.author(BOT, bot=True),
        authorAssociation="NONE",
        createdAt=iso(at(120)),
        updatedAt=iso(at(120)),
        blockedBy=forward([]),
        subIssues=forward([]),
        parent=None,
    )
    return node


def filed(number: int = 51, updated: dt.datetime | None = None) -> items_change.Created:
    node = filed_node(number)
    return items_change.Created(
        ItemRef(REPO, number),
        Kind.ISSUE,
        node["title"],
        f"https://github.com/{REPO}/issues/{number}",
        body=node["body"],
        labels=label.Labels.of(["shipmill-hold"]),
        author=APP,
        at=at(120),
        updated=updated,
    )


# proves: S-158-32
def test_s158_32_a_filed_issue_gets_the_row_a_full_read_gives(tmp_path: Path) -> None:
    assert applied(tmp_path / "cache", [filed(updated=at(120))]) == {ItemRef(REPO, 51)}
    got = row(tmp_path / "cache", ItemRef(REPO, 51))
    full = tmp_path / "full"
    stored(full, facts_of(filed_node()))
    assert got is not None and got == row(full, ItemRef(REPO, 51))


# -- S-158-34: a change applies only where it can; else the row is dropped ----------------------


def warm(folder: Path, login: str | None = BOT, **more: Any) -> ItemFacts:
    facts = facts_of(base())
    stored(folder, facts, login, **more)
    return facts


# proves: S-158-34
@pytest.mark.parametrize(
    ("login", "more"),
    [("someone-else[bot]", {}), (None, {}), (BOT, {"extraction": EXTRACTION + 1})],
    ids=["another login", "no login", "another extraction"],
)
def test_s158_34_a_row_another_login_or_version_extracted_is_dropped(
    tmp_path: Path, login: str | None, more: dict[str, int]
) -> None:
    warm(tmp_path, login, **more)
    assert applied(tmp_path, [labelled(base())]) == frozenset()
    assert row(tmp_path, SEVEN) is None


UNAPPLIED: dict[str, items_change.Change] = {
    "an edit of a comment the row lacks": items_change.CommentEdited(SEVEN, 4242, "x", at(95), "https://x/1"),
    "a reopen": items_change.Reopened(SEVEN),
    "a close with no time": items_change.ItemClosed(SEVEN, None, None, item.Closed.NOT_PLANNED),
    "a wait comment": items_change.Commented(
        SEVEN, 7002, APP, threads.waits_on("o/r#12", "the schema", repo=REPO), at(110), f"https://github.com/{REPO}/x"
    ),
}


# proves: S-158-34
@pytest.mark.parametrize("what", list(UNAPPLIED))
def test_s158_34_a_change_that_cant_be_applied_drops_the_row_and_the_next_read_reads_it_alone(
    tmp_path: Path, what: str
) -> None:
    listed(tmp_path, entry(7), entry(99))
    facts = warm(tmp_path)
    stored(tmp_path, dataclasses.replace(facts_of(base()), ref=ItemRef(REPO, 99), title="kept"))
    assert applied(tmp_path, [UNAPPLIED[what]]) == frozenset()
    assert row(tmp_path, SEVEN) is None and row(tmp_path, ItemRef(REPO, 99)) is not None
    reads = NoReads({SEVEN: facts})
    cache = opened(tmp_path, reads)
    try:
        found = cache.read([SEVEN, ItemRef(REPO, 99)], max_age=DAY, list_age=dt.timedelta(days=365))
    finally:
        cache.close()
    assert isinstance(found[SEVEN], Known) and reads.asked == [[SEVEN]]


# proves: S-158-34
def test_s158_34_a_filed_issue_whose_answer_lacks_a_fact_gets_no_row(tmp_path: Path) -> None:
    assert applied(tmp_path, [filed(updated=None)]) == frozenset()
    assert row(tmp_path, ItemRef(REPO, 51)) is None


# proves: S-158-34
# proves: S-158-34
def test_s158_34_a_write_the_table_doesnt_name_drops_the_rows_it_touched(tmp_path: Path) -> None:
    """an item a Done touched with no change naming it (an unnamed write) is forgotten, while the
    one its change names is written"""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    folder = state_folder(tmp_path)
    assert folder is not None
    warm(folder)
    stored(folder, dataclasses.replace(facts_of(base()), ref=ItemRef(REPO, 8)))
    follow(lambda: folder, lambda: LOCAL, "issue edit", (SEVEN, ItemRef(REPO, 8)), (labelled(base()),), lambda: BOT)
    seven = row(folder, SEVEN)
    assert seven is not None and "held" in seven.labels and row(folder, ItemRef(REPO, 8)) is None


# -- S-158-35: the kept listing follows the write ----------------------------------------------


def entry(number: int, labels: Sequence[str] = (), blockers: Sequence[int] = ()) -> items_listing.Listed:
    waits = tuple(items_listing.Blocker(REPO, b, False, None) for b in blockers)
    return items_listing.Listed(number, Kind.ISSUE, f"issue {number}", READ_AT, label.Labels.of(labels), waits)


def listed(folder: Path, *entries: items_listing.Listed) -> None:
    """The repo's listing kept as a list read at READ_AT keeps it"""
    reads = NoReads()
    reads.listings[REPO] = items_listing.Listing({e.number: e for e in entries})
    cache = Cache(folder, reads, lambda: READ_AT, listed_mounts=nodes.LOCAL, login=lambda: BOT)
    try:
        cache.refresh(REPO)
    finally:
        cache.close()


def kept(folder: Path) -> items_listing.Listing | None:
    cache = opened(folder, NoReads())
    try:
        found = cache.kept_listing(REPO)
    finally:
        cache.close()
    return None if found is None else found[0]


# proves: S-158-35
def test_s158_35_a_close_leaves_the_open_set_and_closes_the_blockers_naming_it(tmp_path: Path) -> None:
    listed(tmp_path, entry(7), entry(8, blockers=(7,)))
    applied(tmp_path, [items_change.ItemClosed(SEVEN, at(100), BOT, item.Closed.COMPLETED)])
    listing = kept(tmp_path)
    assert listing is not None and set(listing.items) == {8}
    assert listing.items[8].blockers == (items_listing.Blocker(REPO, 7, True, at(100)),)


# proves: S-158-35
def test_s158_35_a_filed_hold_enters_the_open_set_with_no_read(tmp_path: Path) -> None:
    listed(tmp_path, entry(7))
    applied(tmp_path, [filed(updated=at(120))])
    listing = kept(tmp_path)
    assert listing is not None and set(listing.items) == {7, 51}
    assert "shipmill-hold" in listing.items[51].labels and listing.items[51].updated == at(120)


# proves: S-158-35
def test_s158_35_labels_move_the_entry_and_a_link_holds_the_waiting_item(tmp_path: Path) -> None:
    listed(tmp_path, entry(7, ("project",)), entry(8))
    applied(tmp_path, [wt.labelled(REPO, 7, add="needs-decision"), items_change.Linked(SEVEN, ItemRef(REPO, 8))])
    listing = kept(tmp_path)
    assert listing is not None and listing.items[7].asked
    assert listing.items[7].blockers == (items_listing.Blocker(REPO, 8, False, None),)
    applied(tmp_path, [items_change.Unlinked(SEVEN, ItemRef(REPO, 8))])
    listing = kept(tmp_path)
    assert listing is not None and listing.items[7].blockers == ()


DROPPING: dict[str, items_change.Change] = {
    "a filed issue with no updatedAt": dataclasses.replace(filed(), updated=None),
    "a close with no closed_at": items_change.ItemClosed(SEVEN, None, None, item.Closed.NOT_PLANNED),
    "a reopen": items_change.Reopened(SEVEN),
}


# proves: S-158-35
@pytest.mark.parametrize("what", list(DROPPING))
def test_s158_35_a_change_the_listing_cant_follow_drops_it_and_the_next_list_read_runs_once(
    tmp_path: Path, what: str
) -> None:
    listed(tmp_path, entry(7))
    applied(tmp_path, [DROPPING[what]])
    assert kept(tmp_path) is None
    reads = NoReads()
    cache = opened(tmp_path, reads)
    try:
        cache.listing(REPO, DAY)
        cache.listing(REPO, DAY)
    finally:
        cache.close()
    assert reads.listed == [REPO]


# proves: S-158-35
@pytest.mark.parametrize("by", ["a wait comment", "a comment", "a body", "an unlink"])
def test_s158_35_a_move_of_an_issues_recorded_waits_drops_the_listing(tmp_path: Path, by: str) -> None:
    """#3204 review: a wait comment gives an entry a blocker the listing can't state, and any text or link
    of an issue that has one may take it away; an entry with none follows a plain comment"""
    line = items_listing.Blocker("x/y", 9, False, None, items_listing.Source.LINE)
    plain, waiting = entry(7), dataclasses.replace(entry(7), blockers=(line,))
    listed(tmp_path, plain if by == "a wait comment" else waiting)
    url = f"https://github.com/{REPO}/issues/7#issuecomment-7002"
    changes: dict[str, items_change.Change] = {
        "a wait comment": items_change.Commented(
            SEVEN, 7002, APP, threads.waits_on("o/r#12", "the schema", repo=REPO), at(90), url
        ),
        "a comment": items_change.Commented(SEVEN, 7002, APP, "Rebased", at(90), url),
        "a body": Rewritten(SEVEN),
        "an unlink": items_change.Unlinked(SEVEN, ItemRef("x/y", 9)),
    }
    applied(tmp_path, [changes[by]])
    assert kept(tmp_path) is None
    listed(tmp_path / "plain", plain)
    applied(tmp_path / "plain", [changes["a comment"]])
    assert kept(tmp_path / "plain") is not None


# proves: S-158-35
def test_s158_35_with_no_listing_kept_none_is_written(tmp_path: Path) -> None:
    warm(tmp_path)
    applied(tmp_path, [labelled(base()), filed(updated=at(120))])
    assert kept(tmp_path) is None


# -- S-158-36: an older read can't write over the updated row or listing ------------------------


# proves: S-158-36
def test_s158_36_a_read_begun_before_the_write_cant_write_its_older_row(tmp_path: Path) -> None:
    facts = warm(tmp_path)
    applied(tmp_path, [labelled(base())])
    cache = Cache(tmp_path, NoReads(), lambda: READ_AT, listed_mounts=nodes.LOCAL, login=lambda: BOT)
    try:
        assert not cache.write(facts, READ_AT + dt.timedelta(minutes=5))  # read before the write, at LATER
    finally:
        cache.close()
    seven = row(tmp_path, SEVEN)
    assert seven is not None and "held" in seven.labels


# proves: S-158-36
def test_s158_36_a_list_read_begun_before_the_write_keeps_no_listing_and_the_next_reads_the_item(
    tmp_path: Path,
) -> None:
    facts = warm(tmp_path)
    reads = NoReads()
    reads.listings[REPO] = items_listing.Listing({7: entry(7, ("project",))})
    older = Cache(tmp_path, reads, lambda: READ_AT, listed_mounts=nodes.LOCAL, login=lambda: BOT)
    try:
        applied(tmp_path, [labelled(base())])  # lands while the list read is in flight
        older.refresh(REPO)
    finally:
        older.close()
    assert kept(tmp_path) is None
    moved = dataclasses.replace(entry(7, ("project", "held")), updated=LATER)
    reads.listings[REPO] = items_listing.Listing({7: moved})
    reads.forge[SEVEN] = dataclasses.replace(facts, labels=label.Labels.of(["project", "held"]), updated_at=iso(LATER))
    nxt = opened(tmp_path, reads)
    try:
        found = nxt.read([SEVEN], max_age=DAY, list_age=dt.timedelta(0))
    finally:
        nxt.close()
    seven = found[SEVEN]
    assert reads.asked == [[SEVEN]] and isinstance(seven, Known) and seven.facts.updated_at == iso(LATER)


# -- S-158-33: through the CLI, a write shows on the next read with no read of GitHub ------------


def shown(root: Path, ref: ItemRef) -> ItemFacts:
    """The row `items show` serves with no --fresh, from a cache that fails on any read"""
    folder = state_folder(root)
    assert folder is not None
    cache = Cache(folder, NoReads(), lambda: LATER, login=lambda: BOT_LOGIN, listed_mounts=LOCAL)
    try:
        found = cache.read([ref], max_age=DAY, list_age=dt.timedelta(days=365))[ref]
    finally:
        cache.close()
    assert isinstance(found, Known), found
    return found.facts


BOT_LOGIN = "demo-agent[bot]"  # the App's login the CLI's settle opens the cache with (FakeApi's slug)


def warm_cli(root: Path, *numbers: int) -> Path:
    """The checkout's cache holding rows of numbers that the App's login extracted, each repo's
    list read just made, so items show serves them"""
    folder = state_folder(root)
    assert folder is not None
    reads = NoReads()
    reads.listings[APP_REPO] = items_listing.Listing(
        {n: items_listing.Listed(n, Kind.ISSUE, f"issue {n}", READ_AT, label.Labels.of([])) for n in numbers}
    )
    cache = Cache(folder, reads, lambda: READ_AT, login=lambda: BOT_LOGIN, listed_mounts=LOCAL)
    try:
        cache.refresh(APP_REPO)
        for n in numbers:
            facts = ItemFacts(
                ItemRef(APP_REPO, n), Kind.ISSUE, title=f"issue {n}", updated_at=iso(READ_AT), child_count=0
            )
            assert cache.write(facts, READ_AT)
    finally:
        cache.close()
    return folder


# proves: S-158-33
# proves: S-158-33
def test_s158_33_an_operate_hold_issue_shows_on_the_next_read(tmp_path: Path) -> None:
    """operate's GhCli files the shipmill-hold issue through gh api, and its write-through gives the
    cache the issue's row and the listing its entry"""
    folder = tmp_path / "shipmill"
    listed(folder, entry(7))
    node = filed_node()
    answer = {
        "number": 51,
        "title": node["title"],
        "html_url": f"https://github.com/{REPO}/issues/51",
        "body": node["body"],
        "labels": [{"name": "shipmill-hold"}],
        "assignees": [],
        "user": {"login": BOT, "type": "Bot"},
        "created_at": iso(at(120)),
        "updated_at": iso(at(120)),
    }
    (tmp_path / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
    script = tmp_path / "gh"
    script.write_text(
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >> "{tmp_path / "args"}"\n'
        'case "$1 $2" in\n'
        "  'label list') echo '[{\"name\": \"shipmill-hold\"}]' ;;\n"
        f"  'api repos/{{owner}}/{{repo}}/issues') cat > /dev/null; cat \"{tmp_path / 'answer.json'}\" ;;\n"
        "  *) exit 2 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    script.chmod(0o755)

    def follow(changes: Sequence[items_change.Change], unnamed: Sequence[ItemRef]) -> None:
        assert unnamed == ()
        applied(folder, changes)

    gh = GhCli(tmp_path, gh=str(script), through=WriteThrough(REPO, follow), ledger=tmp_path / "host-ledger")
    assert gh.create_issue(node["title"], "Hold the lane: the deploy failed.", ("shipmill-hold",)) == 51
    assert len((tmp_path / "args").read_text(encoding="utf-8").splitlines()) == 2  # the label read, the write
    reads = NoReads()
    cache = opened(folder, reads)
    try:
        found = cache.read([ItemRef(REPO, 51)], max_age=DAY)[ItemRef(REPO, 51)]
        listing = cache.listing(REPO, DAY)
    finally:
        cache.close()
    assert isinstance(found, Known) and "shipmill-hold" in found.facts.labels
    assert reads.asked == [] and reads.listed == [] and set(listing.items) == {7, 51}


def comment(id: int, minute: int) -> items_change.Commented:
    body = marked("Decision by `@amy`: option 1.\n<!-- shipmill:relay by=amy option=1 -->")
    return items_change.Commented(
        SEVEN, id, APP, body, at(minute), f"https://github.com/{REPO}/issues/7#issuecomment-{id}"
    )


# proves: S-158-32
@pytest.mark.parametrize(
    "late",
    [comment(STATUS, 90), comment(7003, 5)],
    ids=["a comment the row holds already", "a comment older than the row's newest"],
)
def test_s158_32_a_comment_the_row_holds_or_follows_drops_it(tmp_path: Path, late: items_change.Commented) -> None:
    """a reader that read the item after the write wrote the comment into the row before settle
    ran, or two settles ran in the other order than their writes: appending would duplicate or
    reorder the thread a full read gives, so the row is dropped (review F-2)"""
    warm(tmp_path)
    assert applied(tmp_path, [late]) == frozenset()
    assert row(tmp_path, SEVEN) is None


# proves: S-158-34
def test_s158_34_a_ghcli_write_whose_answer_cant_be_read_drops_the_row(tmp_path: Path) -> None:
    folder = tmp_path / "shipmill"
    warm(folder)
    script = tmp_path / "gh"
    script.write_text("#!/bin/sh\ncat > /dev/null\necho 'not json'\n", encoding="utf-8")
    script.chmod(0o755)
    dropped: list[Sequence[ItemRef]] = []

    def follow(changes: Sequence[items_change.Change], unnamed: Sequence[ItemRef]) -> None:
        dropped.append(unnamed)
        cache = opened(folder, NoReads())
        try:
            cache.apply(changes)
            cache.forget(unnamed)
        finally:
            cache.close()

    gh = GhCli(tmp_path, gh=str(script), through=WriteThrough(REPO, follow), ledger=tmp_path / "host-ledger")
    with pytest.raises(ShipmillError, match="no JSON"):
        gh.comment_issue(7, "Released v1.0.0.")
    assert dropped == [(SEVEN,)] and row(folder, SEVEN) is None


# proves: S-158-35
@pytest.mark.parametrize("other", [ItemRef(REPO, 8), ItemRef("o/lib", 8)], ids=["closed", "another repo"])
def test_s158_35_a_link_to_a_blocker_the_listing_cant_tell_is_open_drops_it(tmp_path: Path, other: ItemRef) -> None:
    """a blocker outside the open set may be closed, so adding it as open would hold the waiting
    entry until the next list read; the listing goes instead (review F-4)"""
    listed(tmp_path, entry(7))
    applied(tmp_path, [items_change.Linked(SEVEN, other)])
    assert kept(tmp_path) is None
