"""Spec 158: the item cache, `items-v<N>.db`, the SQLite adapter of `model.ItemSource`"""

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands._doctor.checkout_rows import cache_row
from shipmill.domain import author as domain_author
from shipmill.domain import reference
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item as items_item
from shipmill.domain.items import item_marks
from shipmill.domain.items import listing as items_listing
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.source import Known, Unread
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.question_family import relay_pair
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts, item_list
from shipmill.forge.reads import GitHubReads
from shipmill.host.origin_head import state_folder
from shipmill.policy.agents import read_agents
from shipmill.store import cache as store_cache
from shipmill.store import files
from shipmill.store.cache import BUSY_MS, CURSOR_OVERLAP, Cache, Mode, Reads
from shipmill.store.codec import EXTRACTION, SCHEMA, Encoded, decode, encode, stamp
from shipmill.store.files import NAME, mount_type

from . import items, questions, threads, verdicts
from . import test_s158_triage_facts as nodes
from .cache_shape import fingerprint
from .in_process import keep_facts

REPO = "acme/widget"
OTHER = "acme/lib"
T0 = dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC)
MINUTE = dt.timedelta(minutes=1)
DAY = dt.timedelta(days=1)
HEAD_A, HEAD_B = "a" * 40, "b" * 40
LOCAL = "/dev/disk3s5 on / (apfs, local, journaled)\n"
# S-158-4: model.ItemFacts' shape at each schema; a change to it fails here until SCHEMA is raised
FINGERPRINT = {
    1: "728409db138e736c0559afcf12d8d69358e57b6c46c7c49844d21f915864a213",
    2: "eaa645d0af097c2e27ba8fd1b39aafd13ec975ceb00b491b2a888481e301e416",  # #2915: the gate's markers
    3: "5f7fb284a0c91f09c04638f77c7e8b43555c3f8722e303a4cfb77ac5294f3bae",  # #2920: linked pull requests
    4: "5694d8200bbc8dd2eb91f379a13df04476864148ae016159a9b747eda789baf2",  # #2921: the holds
    5: "c43c66fb091a092c1fffad29bb81969682bb8272beb698ba804c954643659df5",  # #2921: checks, revisits, closes
    6: "1ac628fbeab426b716e17ce48878c59f1e947945d343c940e7396f568588427b",  # #2922: a person's item, decisions
    7: "f86ec3065edfea1d98a3823db8628bb83fe272c6c81350838c525569e4ee2764",  # #2921: a closed issue's last close
    8: "140cd3a7b24db43ef402efc96fc94308062d1b9ad18ef475a587c0667d3e5a16",  # #2923: builds, evidence
    9: "140cd3a7b24db43ef402efc96fc94308062d1b9ad18ef475a587c0667d3e5a16",  # #2934: {Bk} keys, reverts from #1
    10: "e0fbbb7b78f99b6466b5f617536bf29e70e3c3e9ae07b875e2c1476aeefcf3b0",  # #2924: verdict ids, grouping
    11: "09e85d516999b759efde9a22a5145fb5b7de0982792e84697f841bbe21c17f2b",  # #2939: a pull request's fork
    12: "ecd06540a97e54b6152046723d1d552600a79f4fd6c0a047176f281bbdff6201",  # spec 160 part 3: texts and marks
    13: "ecd06540a97e54b6152046723d1d552600a79f4fd6c0a047176f281bbdff6201",  # #2960: relays and notes
    14: "ecd06540a97e54b6152046723d1d552600a79f4fd6c0a047176f281bbdff6201",  # #2960: verdicts from markers
    15: "ecd06540a97e54b6152046723d1d552600a79f4fd6c0a047176f281bbdff6201",  # #2960: builds and evidence from marks
    16: "67e8564cc2cd2a9ffb52383dd737d28b597f583c956dfd6334cfa195a96ac20c",  # #2960: an upgrade read from its pair
    17: "67e8564cc2cd2a9ffb52383dd737d28b597f583c956dfd6334cfa195a96ac20c",  # #2960: the thread kinds from pairs
    18: "67e8564cc2cd2a9ffb52383dd737d28b597f583c956dfd6334cfa195a96ac20c",  # #2960: holds and reverts from pairs
    19: "67e8564cc2cd2a9ffb52383dd737d28b597f583c956dfd6334cfa195a96ac20c",  # #2960: depends from readings
    20: "41dd3ce1f4ddf0b555a1b97db960024ec718fa0a70d70e342665239e0d39c0fc",  # #2960: no VETO mark, no done
    21: "3bcd463ebafd750ae5bb8a82bab8e7eddd15974b687f5016d8bab0ab2e43e21f",  # #2960: the slimmed Remark and ItemFacts
    22: "36bf80e4f9fae3923a3b39b41bb24d18e9335e8587c6e3aae3288dbded6268f1",  # #3053: goals, their ref, kind and facts
    23: "db3a2b4014353821dc0311a25c103d53aa40329714dc2758e0d05242fe30785f",  # #2918: verdicts, and all tables
    24: "db3a2b4014353821dc0311a25c103d53aa40329714dc2758e0d05242fe30785f",  # #3041: the facts' comment count
    25: "2610004d9efd63733315d56792c4fb19fd314ae261c45f6382edeb615954c922",  # #3098: a row's login and extraction
    26: "482e401a76bbc058e859f725bb980ccb3a315581807f14d457e73aeff53a2d54",  # #3270: a goal's typed end (M-1)
    27: "2ea2dace228fa0cb1b222f8e29b9a0a4658bf8de37851747946300ba5ae61ce9",  # #3323: accepted_by, blocking
    28: "31d322a12a95a80d9630e2cf140e93d3a85e9ffc21e34b2f2a87f9c2ad046b1e",  # #3514: a question's asks
    29: "d0a9f91fd27c583fa6630427bab925fb85e44eb0dcbc97d92d764274ae9b9ad4",  # #3922: no accepted_by
    30: "1406ca8b97718adabc5cb5bbfd4edc6ea95974b443781956d701e4bc4656b351",  # #3992: a pull request's goals
    31: "da693ad9ee5da4e9a119bc4d116087d2488a6feac25ae6f2c2cffdff3a55bbf9",  # #4040: a row's written_at
}


LINK_COLUMNS = ("src", "dst", "kind", "seq", "dst_ref")
TEXT_COLUMNS = ("item", "seq", "text", "login", "association", "bot", "at", "edited", "shipmill", "asks")
MARK_COLUMNS = ("item", "seq", "line", "kind", "keys", "author", "at", "head")


def decoded(encoded: Encoded, row: dict[str, object] | None = None) -> Known:
    """An item's rows decoded as the cache reads them back, its items row replaced by row"""
    return decode(
        encoded.row if row is None else row,
        [dict(zip(LINK_COLUMNS, link, strict=True)) for link in encoded.links],
        [dict(zip(TEXT_COLUMNS, text, strict=True)) for text in encoded.texts],
        [dict(zip(MARK_COLUMNS, mark, strict=True)) for mark in encoded.marks],
    )


def ref(number: int, repo: str = REPO) -> ItemRef:
    return ItemRef(repo, number)


def iso(at: dt.datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    def __init__(self, at: dt.datetime = T0) -> None:
        self.at = at

    def __call__(self) -> dt.datetime:
        return self.at


class Forge:
    """A fake GitHub: each item's facts, read in full one by one, and the list read of each repo,
    counting every read"""

    def __init__(self) -> None:
        self.facts: dict[ItemRef, ItemFacts] = {}
        self.listed: dict[str, dict[int, items_listing.Listed]] = {}
        self.item_reads: list[ItemRef] = []
        self.list_reads: list[str] = []
        self.broken: set[ItemRef] = set()
        self.batches: list[list[ItemRef]] = []

    def put(self, facts: ItemFacts, *, blockers: tuple[items_listing.Blocker, ...] = ()) -> None:
        self.facts[facts.ref] = facts
        if facts.open:
            assert facts.updated_at is not None
            pull = facts.pull
            self.listed.setdefault(facts.ref.repo.casefold(), {})[facts.ref.number] = items_listing.Listed(
                facts.ref.number,
                facts.kind,
                facts.title or "",
                dt.datetime.fromisoformat(facts.updated_at),
                facts.labels,
                blockers,
                None if pull is None else pull.head,
                None if pull is None else pull.rollup,
                None if pull is None else f"branch-{facts.ref.number}",
                pull is not None and pull.fork,
            )
        else:
            self.listed.get(facts.ref.repo.casefold(), {}).pop(facts.ref.number, None)

    def listing(self, repo: str, recorded: object = None) -> items_listing.Listing:
        self.list_reads.append(repo)
        return items_listing.Listing(dict(self.listed.get(repo.casefold(), {})))

    def item(self, ref: ItemRef) -> ItemFacts:
        self.item_reads.append(ref)
        if ref in self.broken:
            raise ShipmillError(f"{ref} can't be read: HTTP 502")
        return self.facts[ref]

    def items(self, refs: Sequence[ItemRef]) -> dict[ItemRef, ItemFacts | Unread]:
        """#3095: the batched read, each call's refs kept in batches"""
        self.batches.append(list(refs))
        found: dict[ItemRef, ItemFacts | Unread] = {}
        for r in refs:
            self.item_reads.append(r)
            found[r] = Unread(r, f"{r} can't be read: HTTP 502") if r in self.broken else self.facts[r]
        return found


def issue(number: int, at: dt.datetime = T0, repo: str = REPO, **fields: object) -> ItemFacts:
    return ItemFacts(ItemRef(repo, number), Kind.ISSUE, title=f"issue {number}", updated_at=iso(at), **fields)  # type: ignore[arg-type]


def pull(number: int, head: str = HEAD_A, rollup: items_item.Rollup | None = items_item.Rollup.PENDING) -> ItemFacts:
    facts = items_item.PullFacts(head, "main", False, items_item.MergeState.BLOCKED, rollup)
    return ItemFacts(ref(number), Kind.PULL, title=f"pull {number}", updated_at=iso(T0), pull=facts)


@pytest.fixture
def forge() -> Forge:
    return Forge()


@pytest.fixture
def clock() -> Clock:
    return Clock()


def cache_in(folder: Path, forge: Forge, clock: Clock) -> Cache:
    return Cache(folder, forge, clock, listed_mounts=LOCAL)


@pytest.fixture
def cache(tmp_path: Path, forge: Forge, clock: Clock) -> Iterator[Cache]:
    found = cache_in(tmp_path / "shipmill", forge, clock)
    yield found
    found.close()


def rows(folder: Path) -> dict[str, sqlite3.Row]:
    db = sqlite3.connect(folder / NAME)
    db.row_factory = sqlite3.Row
    found = {r["key"]: r for r in db.execute("SELECT * FROM items")}
    db.close()
    return found


def test_s158_1_the_cache_opens_wal_with_its_tables_and_two_worktrees_share_it(tmp_path: Path, forge: Forge) -> None:
    clone = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(clone), "worktree", "add", "-q", str(tmp_path / "wt"), "-b", "w"], check=True)
    one, two = state_folder(clone), state_folder(tmp_path / "wt")
    assert one is not None and one == two and one == (clone / ".git" / "shipmill").resolve()
    found = Cache(one, forge, Clock(), listed_mounts=LOCAL)
    assert (one / NAME).exists() and found.journal == "WAL" and found.mode is Mode.WRITE
    db = sqlite3.connect(one / NAME)
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tables >= {"items", "links", "lists", "forgotten", "meta"}
    indexes = {
        r[0]: r[1] for r in db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")
    }
    assert "(src, kind)" in indexes["links_src"] and "(dst, kind)" in indexes["links_dst"]
    assert BUSY_MS == 5000 and found._opened.db is not None
    assert found._opened.db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    assert state_folder(tmp_path) is None  # outside a checkout there is no cache
    found.close()
    db.close()


GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
}

APP = domain_author.Author("app[bot]", domain_author.Association.NONE, bot=True)
DERIVED = {"state", "holder", "own", "chain", "walk", "verdict", "trusted", "due", "until_due", "body", "text", "note"}


def test_s158_2_a_row_holds_the_facts_alone(tmp_path: Path, cache: Cache, forge: Forge) -> None:
    owner = domain_author.Author("roman", domain_author.Association.OWNER)
    said = threads.remark(verdicts.verdict("implement", serves=("G-23",), repo=REPO), owner, T0, repo=REPO, id=11)
    body = threads.item_body(owner, T0, repo=REPO, serves=["G-15"])
    forge.put(issue(1, comments=(said,), labels=Labels.of(["bug"]), body=body))
    cache.read([ref(1)], max_age=DAY)
    row = rows(tmp_path / "shipmill")[f"{REPO}#1"]
    columns = set(row.keys())
    rest = json.loads(row["facts"])
    assert columns == {"key", "repo", "kind", "open", "title", "updated_at", "closed_at", "project"} | {
        "read_at",
        "written_at",  # #4040: when shipmill's own write last changed the row, no derived state
        "facts",
        "login",  # S-158-31: what its facts were extracted with, no trust verdict
        "extraction",
    }
    assert row["written_at"] is None  # a read's row is as read
    assert not (columns | set(rest)) & DERIVED
    assert "comments" not in rest and "check" not in rest and "depends" not in rest  # S-160-18: no field per kind
    db = sqlite3.connect(tmp_path / "shipmill" / NAME)
    marks = [tuple(r) for r in db.execute("SELECT seq, kind, keys FROM marks ORDER BY seq, line")]
    db.close()
    assert marks[0][:2] == (0, "item") and json.loads(marks[0][2]) == {"serves": "G-15"}
    assert (marks[2][:2], json.loads(marks[2][2])) == ((1, "verdict"), {"word": "implement", "serves": "G-23"})


def test_s158_3_the_list_read_deletes_exactly_the_three_stale_rows(cache: Cache, forge: Forge, clock: Clock) -> None:
    blocker_closes = T0 + 30 * MINUTE
    forge.put(issue(1))  # its updatedAt moves
    forge.put(issue(2))  # it leaves the open set
    forge.put(issue(3), blockers=(items_listing.Blocker(REPO, 9, False, None),))  # its blocker closes
    forge.put(issue(4))  # unchanged: kept
    cache.read([ref(n) for n in (1, 2, 3, 4)], max_age=DAY)
    listed = cache.listed_at(REPO)
    assert listed == T0 - CURSOR_OVERLAP
    clock.at = T0 + 2 * DAY
    forge.put(issue(1, T0 + DAY))
    forge.put(issue(2, open=False, closed_at=iso(T0 + DAY)))
    forge.put(issue(3), blockers=(items_listing.Blocker(REPO, 9, True, blocker_closes),))
    cache.refresh(REPO)
    assert {n for n in (1, 2, 3, 4) if cache.known(ref(n)) is not None} == {4}
    assert cache.listed_at(REPO) == clock.at - CURSOR_OVERLAP


def test_s158_4_another_schema_is_deleted_and_created_empty(tmp_path: Path, forge: Forge, clock: Clock) -> None:
    folder = tmp_path / "shipmill"
    first = cache_in(folder, forge, clock)
    forge.put(issue(1))
    first.read([ref(1)], max_age=DAY)
    first.close()
    db = sqlite3.connect(folder / NAME)
    db.execute("UPDATE meta SET value = '0' WHERE key = 'schema'")
    db.commit()
    db.close()
    again = cache_in(folder, forge, clock)
    assert again.known(ref(1)) is None and again.listed_at(REPO) is None
    again.close()


def test_s158_4_a_change_to_the_facts_shape_fails_until_the_schema_is_raised() -> None:
    shape = fingerprint()
    digest = hashlib.sha256("\n".join(shape).encode()).hexdigest()
    assert digest == FINGERPRINT[SCHEMA], "model.ItemFacts changed: raise item_cache.SCHEMA"
    assert "ItemFacts.comments: tuple[Remark, ...]" in shape
    assert "ItemFacts.body: TextFacts | None" in shape and "Remark.marks: tuple[Marker, ...]" in shape


def test_s158_4_a_change_to_a_markers_extraction_fails_until_the_schema_is_raised() -> None:

    node = {
        "number": 7,
        "title": "Plans page",
        "body": items.body("Depends on #5", serves=("G-2",)),  # shipmill's own body, its pair (spec 160)
        "createdAt": "2026-12-01T09:00:00Z",
        "updatedAt": "2026-12-01T10:00:00Z",
        "author": {"__typename": "User", "login": "roman"},
        "authorAssociation": "OWNER",
        "labels": {"nodes": [{"name": "bug"}]},
        "assignees": {"nodes": [{"login": "amy"}]},
        "milestone": {"title": "1.5.0"},
        "comments": {
            "nodes": [
                {
                    "body": questions.question("which?", ("--x", "--y"), to="roman"),
                    "createdAt": "2026-12-01T10:30:00Z",
                    "author": {"__typename": "Bot", "login": "shipmill-acme"},
                    "authorAssociation": "NONE",
                },
                {
                    "body": verdicts.verdict("implement", ".\n\nWaits on #6.", serves=("G-2",)),
                    "createdAt": "2026-12-01T11:00:00Z",
                    "author": {"__typename": "Bot", "login": "shipmill-acme"},
                    "authorAssociation": "NONE",
                },
                {
                    "body": threads.handoff(threads.quote("Run the check"), step="Run the check"),
                    "createdAt": "2026-12-02T11:00:00Z",
                    "author": {"__typename": "User", "login": "roman"},
                    "authorAssociation": "OWNER",
                },
                {
                    "body": marked(relay_pair("o/r", by="roman", option=3, refused="format")),
                    "createdAt": "2026-12-03T11:00:00Z",
                    "author": {"__typename": "Bot", "login": "shipmill-acme"},
                    "authorAssociation": "NONE",
                },
                {
                    "body": "Done, the check ran",
                    "createdAt": "2026-12-04T11:00:00Z",
                    "author": {"__typename": "User", "login": "amy"},
                    "authorAssociation": "NONE",
                },
            ]
        },
        "timelineItems": {"nodes": []},
        "blockedBy": {
            "nodes": [{"number": 4, "state": "OPEN", "closedAt": None, "repository": {"nameWithOwner": OTHER}}]
        },
        "subIssues": {"nodes": []},
        "parent": None,
    }
    facts = item_facts.issue_facts(node, ("acme", "widget"))
    encoded = encode(facts, T0)
    row, links = encoded.row, encoded.links
    assert json.loads(str(row["facts"])) == {
        "ref": "acme/widget#7",
        "labels": ["bug"],
        "author": ["roman", "OWNER", False],
        "pull": None,
        "closed_as": None,
        "close": None,
        "child_count": 0,
        "comment_count": 5,  # #3041
        "blocked_by": ["acme/lib#4"],
        "pulls": [],
        "assignees": ["amy"],
        "milestone": "1.5.0",
        "blocking": [],
    }, "a row's facts changed: raise item_cache.SCHEMA"
    # S-160-19: what each text says is its marks rows, its keys as its line spells them
    kinds = [(seq, kind) for _, seq, _, kind, _, _, _, head in encoded.marks if head]
    assert kinds == [(0, "item"), (1, "needs-decision"), (2, "verdict"), (3, "handoff"), (4, "relay")]
    assert item_marks.goal_of(facts, None) == reference.GoalRef.parse("G-2")
    assert [(dst, kind) for _, dst, kind, _, _ in links] == [("acme/lib#4", "waits_on")]


def test_s158_5_a_read_lists_once_and_reads_only_what_is_missing_or_old(
    cache: Cache, forge: Forge, clock: Clock
) -> None:
    forge.put(issue(1))
    forge.put(issue(2))
    first = cache.read([ref(1), ref(2)], max_age=DAY)
    assert forge.list_reads == [REPO] and forge.item_reads == [ref(1), ref(2)]
    assert first[ref(1)] == Known(forge.facts[ref(1)], T0)
    clock.at = T0 + 2 * dt.timedelta(hours=1)
    again = cache.read([ref(1), ref(2)], max_age=DAY)
    assert forge.list_reads == [REPO] and forge.item_reads == [ref(1), ref(2)]  # no other GitHub read
    assert again == first
    clock.at = T0 + 2 * DAY  # older than max_age: listed again, and read again
    cache.read([ref(1)], max_age=DAY)
    assert forge.list_reads == [REPO, REPO] and forge.item_reads[-1] == ref(1)
    fresh = cache.read([ref(2)], max_age=dt.timedelta(0))  # max_age 0 reads it again
    assert forge.item_reads[-1] == ref(2) and fresh[ref(2)] == Known(forge.facts[ref(2)], clock.at)


def test_s158_5_a_row_read_longer_ago_than_max_age_is_read_again(cache: Cache, forge: Forge, clock: Clock) -> None:
    forge.put(issue(1))
    cache.read([ref(1)], max_age=7 * DAY)
    clock.at = T0 + 2 * DAY
    cache.read([ref(1)], max_age=DAY)
    assert forge.item_reads == [ref(1), ref(1)]


def test_item_cache_a_failed_read_is_unread_and_writes_nothing(cache: Cache, forge: Forge) -> None:
    forge.put(issue(1))
    forge.broken.add(ref(1))
    found = cache.read([ref(1)], max_age=DAY)
    assert found[ref(1)] == Unread(ref(1), "acme/widget#1 can't be read: HTTP 502")
    assert cache.known(ref(1)) is None


def test_s158_9_a_closed_rows_is_deleted_once_no_open_row_links_to_it(cache: Cache, forge: Forge, clock: Clock) -> None:
    forge.put(issue(5, open=False, closed_at=iso(T0)))
    forge.put(issue(1, waits_on=(ref(5),)))
    forge.put(issue(6, open=False, closed_at=iso(T0)))
    cache.read([ref(1), ref(5), ref(6)], max_age=DAY)
    clock.at = T0 + 2 * DAY
    cache.refresh(REPO)
    assert cache.known(ref(5)) is not None and cache.known(ref(6)) is None
    forge.put(issue(1, T0 + DAY))  # it moved: its row and links go, and #5 is linked no more
    cache.refresh(REPO)
    cache.refresh(REPO)
    assert cache.known(ref(5)) is None


def test_s158_3_a_kept_closed_row_whose_item_reopened_is_deleted(cache: Cache, forge: Forge, clock: Clock) -> None:
    """proves: S-158-3. A closed row kept for an open row's link (S-158-9) is stale once the list
    read names its item open again, though the waiter's own row didn't move"""
    forge.put(issue(5, open=False, closed_at=iso(T0)))
    forge.put(issue(1, waits_on=(ref(5),)))
    cache.read([ref(1), ref(5)], max_age=DAY)
    forge.put(issue(5, T0 + MINUTE))  # reopened
    clock.at = T0 + 2 * MINUTE
    cache.refresh(REPO)
    assert cache.known(ref(5)) is None
    assert cache.known(ref(1)) is not None
    found = cache.read([ref(5)], max_age=DAY)[ref(5)]
    assert isinstance(found, Known) and found.facts.open


def test_s158_10_another_schemas_old_file_is_deleted_and_a_recent_one_kept(
    tmp_path: Path, forge: Forge, clock: Clock
) -> None:
    folder = tmp_path / "shipmill"
    folder.mkdir()
    stale = [folder / f"items-v{SCHEMA + 1}.db{s}" for s in ("", "-wal", "-shm")]
    recent = folder / f"items-v{SCHEMA - 1}.db"  # other schemas than this one
    for path in (*stale, recent):
        path.write_bytes(b"")
    old = (T0 - 8 * DAY).timestamp()
    for path in stale:
        os.utime(path, (old, old))
    os.utime(recent, ((T0 - 6 * DAY).timestamp(),) * 2)
    cache_in(folder, forge, clock).close()
    assert not any(p.exists() for p in stale) and recent.exists()


def test_s158_12_a_folder_not_writable_opens_read_only_or_reads_without_writing(
    tmp_path: Path, forge: Forge, clock: Clock
) -> None:
    folder = tmp_path / "shipmill"
    first = cache_in(folder, forge, clock)
    forge.put(issue(1))
    forge.put(issue(2))
    first.read([ref(1)], max_age=DAY)
    first.close()
    folder.chmod(0o555)
    try:
        ro = cache_in(folder, forge, clock)
        # mode=ro, or, where WAL can't open even that without its -shm file, no cache at all
        assert ro.mode in (Mode.READ_ONLY, Mode.NONE) and str(ro.why).startswith(f"{folder} is not writable")
        assert isinstance(ro.read([ref(1)], max_age=DAY)[ref(1)], Known)
        assert isinstance(ro.read([ref(2)], max_age=DAY)[ref(2)], Known)  # read from GitHub, not written
        assert ro.known(ref(2)) is None
        ro.close()
        empty = tmp_path / "locked"
        empty.mkdir(mode=0o555)
        none = cache_in(empty / "shipmill", forge, clock)
        assert none.mode is Mode.NONE and none.why is not None
        assert isinstance(none.read([ref(2)], max_age=DAY)[ref(2)], Known)
    finally:
        folder.chmod(0o755)
        (tmp_path / "locked").chmod(0o755) if (tmp_path / "locked").exists() else None


NFS = "fileserver:/home on /Volumes/home (nfs, nodev, nosuid)\n/dev/disk3s5 on / (apfs, local)\n"


def test_s158_13_a_network_or_synced_folder_opens_rollback_journal_and_doctor_warns(
    tmp_path: Path, forge: Forge, clock: Clock
) -> None:
    assert mount_type(Path("/Volumes/home/repo/.git"), NFS) == "nfs"
    assert (
        files.synced(Path("/Volumes/home/repo/.git"), NFS)
        == "/Volumes/home/repo/.git is on a network file system (nfs)"
    )
    synced = tmp_path / "Library" / "Mobile Documents" / "repo" / ".git"
    assert files.synced(synced, LOCAL) is not None
    assert files.synced(tmp_path, LOCAL) is None
    found = Cache(synced / "shipmill", forge, clock, listed_mounts=LOCAL)
    assert found.journal == "DELETE"
    db = sqlite3.connect(synced / "shipmill" / NAME)
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    db.close()
    found.close()
    check = cache_row(files.synced(synced, LOCAL))
    assert check is not None and check.status == "WARN" and "journal_mode=DELETE" in check.detail
    assert cache_row(files.synced(tmp_path, LOCAL)) is None


def test_s158_13_the_host_mounts_are_read_without_sbin_on_path(tmp_path: Path) -> None:
    """proves: S-158-13. A launchd PATH of /usr/bin:/bin lacks macOS's /sbin/mount: the mount
    check still reads the host's mounts there, rather than failing the reader's cache write"""
    code = (
        "from pathlib import Path; from shipmill.host.disk import mounts; from shipmill.store import files;"
        " print(files.synced(Path('.'), mounts()))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env={**os.environ, "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "None"


def test_item_cache_the_codec_round_trips_facts_and_refuses_what_a_type_refuses(cache: Cache, forge: Forge) -> None:
    facts = ItemFacts(
        ref(7),
        Kind.ISSUE,
        title="Plans page",
        updated_at=iso(T0),
        project=ref(3),
        waits_on=(ref(9), ref(4, OTHER), ref(5)),
        parent=ref(2, OTHER),
        children=(ref(11), ref(10)),
        closes=(ref(20),),
        labels=Labels.of(["Bug", "role:maintainer"]),
        author=domain_author.Author("roman", domain_author.Association.OWNER),
        comments=(
            threads.remark(questions.note("ship it", by="roman", until="the next release"), APP, T0, repo=REPO, id=12),
            threads.remark(threads.waits_on(str(ref(9)), repo=REPO), APP, T0, repo=REPO),
        ),
    )
    forge.put(facts)
    forge.put(pull(20))
    cache.read([ref(7), ref(20)], max_age=DAY)
    assert cache.known(ref(7)) == Known(facts, T0)
    assert cache.known(ref(20)) == Known(forge.facts[ref(20)], T0)
    encoded = encode(facts, T0)
    bad = {**encoded.row, "facts": str(encoded.row["facts"]).replace('"acme/widget#7"', '"acme/widget#seven"')}
    with pytest.raises(ShipmillError):
        decoded(encoded, bad)
    wrong = [("acme/widget#7", "acme/widget#9", "blocks", 0, "acme/widget#9")]
    with pytest.raises(ShipmillError, match="doesn't parse"):
        decoded(replace(encoded, links=wrong))
    with pytest.raises(ShipmillError):
        decoded(replace(encoded, texts=[(*t[:4], "OWNERS", *t[5:]) for t in encoded.texts]))


@pytest.mark.parametrize("login", ["legacy-", "old--name", "jane_acme"])
def test_item_cache_a_login_github_serves_round_trips(cache: Cache, forge: Forge, login: str) -> None:
    author = domain_author.Author(login, domain_author.Association.CONTRIBUTOR)
    remark = threads.remark(questions.note("ship it", by=login), author, T0, repo=REPO)
    facts = issue(8, author=author, comments=(remark,))
    forge.put(facts)
    cache.read([ref(8)], max_age=DAY)
    assert cache.known(ref(8)) == Known(facts, T0)
    assert decoded(encode(facts, T0)) == Known(facts, T0)


def test_3041_a_row_missing_its_last_comments_texts_row_fails_its_read() -> None:
    """#3041: the facts record the comment count, so a texts row lost from the end, which leaves
    the places in order, still fails the read rather than reading a shorter thread"""
    author = domain_author.Author("jane", domain_author.Association.MEMBER)
    said = tuple(threads.remark(questions.note(f"note {n}", by="jane"), author, T0, repo=REPO) for n in (1, 2))
    encoded = encode(issue(8, author=author, comments=said), T0)
    last = max(int(str(t[1])) for t in encoded.texts)
    assert decoded(encoded).facts.comments == said
    with pytest.raises(ShipmillError, match="holds 1 comments' texts rows, its facts say 2"):
        texts = [t for t in encoded.texts if t[1] != last]
        decoded(replace(encoded, texts=texts, marks=[m for m in encoded.marks if m[1] != last]))


def test_s158_25_each_link_row_comes_from_a_relation_field(cache: Cache, forge: Forge) -> None:
    facts = issue(1, waits_on=(ref(2),), parent=ref(3), children=(ref(4),), closes=(ref(5),))
    links = encode(facts, T0).links
    assert [(dst, kind) for _, dst, kind, _, _ in links] == [
        ("acme/widget#2", "waits_on"),
        ("acme/widget#3", "parent"),
        ("acme/widget#4", "child"),
        ("acme/widget#5", "closes"),
    ]


def test_s158_27_a_pull_whose_head_or_rollup_moved_is_deleted_with_its_updated_at_kept(
    cache: Cache, forge: Forge, clock: Clock
) -> None:
    forge.put(pull(20))
    forge.put(pull(21))
    forge.put(pull(22))
    cache.read([ref(20), ref(21), ref(22)], max_age=DAY)
    clock.at = T0 + 2 * DAY
    forge.put(pull(20, head=HEAD_B))  # a push
    forge.put(pull(21, rollup=items_item.Rollup.SUCCESS))  # a CI run finished
    cache.refresh(REPO)
    assert [n for n in (20, 21, 22) if cache.known(ref(n)) is not None] == [22]
    assert "headRefOid" in item_list.PULL_NODES and "statusCheckRollup { state }" in item_list.PULL_NODES


def test_s158_27_the_list_read_reads_a_pulls_head_and_rollup() -> None:
    node = {
        "number": 20,
        "title": "t",
        "updatedAt": iso(T0),
        "labels": {"nodes": []},
        "headRefOid": HEAD_A,
        "headRefName": "fix/x",
        "isCrossRepository": False,
        "createdAt": iso(T0),
        "mergeable": "CONFLICTING",
        "author": {"__typename": "Bot", "login": "gate"},
        "authorAssociation": "NONE",
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE"}}}]},
    }
    found = item_list.listed(node, Kind.PULL)
    assert (found.head, found.rollup) == (HEAD_A, items_item.Rollup.FAILURE)
    assert (found.branch, found.fork) == ("fix/x", False)  # S-161-4: the stack clause's head branch
    assert (found.opened, found.conflicts) == (T0, True)  # #3992
    assert found.author == domain_author.Author("gate[bot]", domain_author.Association.NONE, bot=True)  # #4016
    ghost = item_list.listed({**node, "author": None}, Kind.PULL).author
    assert ghost == domain_author.Author("ghost", domain_author.Association.NONE)
    for wrong in ({"author": "amy"}, {"author": {"login": None}}, {"authorAssociation": "FRIEND"}):
        with pytest.raises(ShipmillError, match="author"):
            item_list.listed({**node, **wrong}, Kind.PULL)
    assert item_list.listed({**node, "mergeable": "UNKNOWN"}, Kind.PULL).conflicts is None
    with pytest.raises(ShipmillError, match="mergeable"):
        item_list.listed({**node, "mergeable": "MAYBE"}, Kind.PULL)
    bare = item_list.listed({**node, "commits": {"nodes": [{"commit": {"statusCheckRollup": None}}]}}, Kind.PULL)
    assert bare.rollup is None
    with pytest.raises(ShipmillError, match="headRefOid"):
        item_list.listed({**node, "headRefOid": "nope"}, Kind.PULL)
    with pytest.raises(ShipmillError, match="headRefName and isCrossRepository"):
        item_list.listed({**node, "isCrossRepository": "no"}, Kind.PULL)


def test_s158_28_another_repos_item_lists_its_repo_once(cache: Cache, forge: Forge, clock: Clock) -> None:
    forge.put(issue(1, waits_on=(ref(4, OTHER), ref(5, OTHER))))
    forge.put(issue(4, repo=OTHER))
    forge.put(issue(5, repo=OTHER))
    cache.read([ref(1), ref(4, OTHER), ref(5, OTHER)], max_age=DAY)
    assert forge.list_reads == [REPO, OTHER]
    clock.at = T0 + 2 * DAY
    forge.put(issue(4, T0 + DAY, repo=OTHER))
    cache.read([ref(4, OTHER), ref(5, OTHER)], max_age=DAY)
    assert forge.list_reads == [REPO, OTHER, OTHER]
    assert forge.item_reads.count(ref(4, OTHER)) == 2 and forge.item_reads.count(ref(5, OTHER)) == 2


def test_s158_29_an_older_write_or_one_after_a_tombstone_is_refused(cache: Cache, forge: Forge, clock: Clock) -> None:
    newer = issue(1, T0 + DAY)
    assert cache.write(newer, T0 + DAY)
    assert not cache.write(issue(1, T0), T0 + 2 * DAY)  # an older updated_at
    assert cache.known(ref(1)) == Known(newer, T0 + DAY)
    read_began = clock.at
    clock.at = T0 + MINUTE
    cache.forget([ref(1)])
    assert not cache.write(newer, read_began)  # read before the operation deleted it
    assert cache.known(ref(1)) is None
    assert cache.write(newer, clock.at + MINUTE)
    clock.at = T0 + 2 * DAY
    cache.refresh(REPO)  # the next list read drops the tombstone, keeping only those it leaves itself (#3097)
    db = sqlite3.connect(Path(cache._opened.db.execute("PRAGMA database_list").fetchone()[2]))  # type: ignore[union-attr]
    assert db.execute("SELECT count(*) FROM forgotten WHERE at < ?", (stamp(clock.at),)).fetchone()[0] == 0
    db.close()


def test_s158_29_a_write_read_before_a_refresh_deleted_its_row_is_refused(
    tmp_path: Path, forge: Forge, clock: Clock
) -> None:
    """#3097: a list read that deletes a stale row leaves a tombstone at its start, as forget does,
    so another reader's write of facts read before it is refused, and one read after it is kept"""
    folder = tmp_path / "shipmill"
    slow, lister = cache_in(folder, forge, clock), cache_in(folder, forge, clock)
    forge.put(issue(1))
    lister.read([ref(1)], max_age=DAY)
    read_began = T0 + MINUTE  # the slow reader reads #1 from GitHub, its facts still those of T0
    clock.at = T0 + 2 * MINUTE
    forge.put(issue(1, T0 + MINUTE))  # #1 moves on GitHub
    lister.refresh(REPO)  # the list shows it moved: its row is deleted
    assert lister.known(ref(1)) is None
    assert not slow.write(issue(1), read_began)
    assert slow.known(ref(1)) is None
    assert slow.write(issue(1, T0 + MINUTE), clock.at)  # read at the list read's start: kept
    assert lister.known(ref(1)) == Known(issue(1, T0 + MINUTE), clock.at)
    slow.close()
    lister.close()


def test_s158_5_a_write_between_a_rows_reads_gives_no_mixed_facts(tmp_path: Path, forge: Forge, clock: Clock) -> None:
    """#3097: a row's items, links, texts and marks are read in one snapshot: a second connection's
    write committed between the items read and the links read, run from the first connection's
    trace hook, is not seen by that read, and the next read sees all of it"""
    folder = tmp_path / "shipmill"
    reader, writer = cache_in(folder, forge, clock), cache_in(folder, forge, clock)
    jane = domain_author.Author("jane", domain_author.Association.MEMBER)
    said = threads.remark(questions.note("one", by="jane"), jane, T0, repo=REPO)
    again = threads.remark(questions.note("two", by="jane"), jane, T0 + MINUTE, repo=REPO)
    before = issue(1, waits_on=(ref(2),), comments=(said,))
    after = issue(1, T0 + MINUTE, waits_on=(ref(3),), comments=(again,))
    assert writer.write(before, T0)
    db = reader._opened.db
    assert db is not None
    written: list[bool] = []

    def between(statement: str) -> None:
        if statement.startswith("SELECT * FROM links") and not written:
            written.append(writer.write(after, T0 + MINUTE))

    db.set_trace_callback(between)
    try:
        found = reader.known(ref(1))
    finally:
        db.set_trace_callback(None)
    assert written == [True]
    assert found == Known(before, T0)
    assert reader.known(ref(1)) == Known(after, T0 + MINUTE)
    reader.close()
    writer.close()


def test_s158_19_cache_days_loads_from_1_to_the_day_bound_7_by_default() -> None:
    from shipmill.policy.agents import CACHE_DAYS, AgentsConfig
    from shipmill.policy.table import Table

    def parsed(extra: str) -> AgentsConfig:
        import tomllib

        raw = tomllib.loads(f'prompt = "go"\n{extra}')
        return read_agents(Table(raw, ".github/shipmill.toml [agents]"))

    assert CACHE_DAYS == 7 and parsed("").cache_days == 7
    assert parsed("cache_days = 1").cache_days == 1 and parsed("cache_days = 90").cache_days == 90
    for bad in ("cache_days = 0", "cache_days = 91", 'cache_days = "7"', "cache_days = true", "cache_days = 1.5"):
        with pytest.raises(ShipmillError, match="cache_days"):
            parsed(bad)


# -- #3095: the item cache reads its missing refs in batched GraphQL queries -----------------------

ALIASED = re.compile(r"(\w+): issueOrPullRequest\(number: (\d+)\)")
SINGLE = re.compile(r"issueOrPullRequest\(number: (\d+)\)")
BEFORE = re.compile(r'before: "([^"]+)"')
AFTER = re.compile(r'(blockedBy|subIssues|timelineItems)\((?:itemTypes: \[[A-Z_, ]+\], )?first: \d+, after: "([^"]+)"')


def open_node(number: int, *comments: dict[str, Any]) -> dict[str, Any]:
    """An open issue as GitHub answers the item cache's read of it"""
    node = nodes.issue(*comments, number=number)
    return {**node, "__typename": "Issue", "state": "OPEN", "stateReason": None, "closedAt": None}


class Runner:
    """A stand-in GraphQL runner for GitHubReads: each item's node by (repo, number), None for one
    GitHub has not; an alias it answers with an error; numbers whose query fails whole; and the
    older comments each cursor names, and the next blockedBy, subIssues (#3173) or timelineItems
    (#3344) page each cursor names. It keeps every query with its repo"""

    def __init__(
        self,
        found: Mapping[tuple[str, int], dict[str, Any] | None],
        errors: Mapping[tuple[str, int], str] | None = None,
        failing: frozenset[tuple[str, int]] = frozenset(),
        older: Mapping[str, dict[str, Any]] | None = None,
        later: Mapping[str, dict[str, Any]] | None = None,
    ) -> None:
        self.found = found
        self.errors = errors or {}
        self.failing = failing
        self.older = older or {}
        self.later = later or {}
        self.queries: list[tuple[str, str]] = []

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        repo = f"{variables['owner']}/{variables['name']}"
        self.queries.append((repo, query))
        cursor = BEFORE.search(query)
        if cursor is not None:
            return {"data": {"repository": {"issueOrPullRequest": {"comments": self.older[cursor[1]]}}}}
        after = AFTER.search(query)
        if after is not None:
            page = json.loads(json.dumps(self.later[after[2]]))
            return {"data": {"repository": {"issue": {after[1]: page}}}}
        aliased = [(alias, (repo, int(n))) for alias, n in ALIASED.findall(query)]
        if not aliased:
            single = SINGLE.search(query)
            assert single is not None
            node = self.found.get((repo, int(single[1])))
            return {"data": {"repository": {"issueOrPullRequest": json.loads(json.dumps(node))}}}
        if any(k in self.failing for _, k in aliased):
            raise ShipmillError("gh api graphql exited 1: HTTP 502")
        data: dict[str, Any] = {}
        errors = []
        for alias, k in aliased:
            if k in self.errors:
                data[alias] = None
                errors.append({"type": "FORBIDDEN", "path": ["repository", alias], "message": self.errors[k]})
            else:
                data[alias] = json.loads(json.dumps(self.found.get(k)))
        answer: dict[str, Any] = {"data": {"repository": data}}
        return {**answer, "errors": errors} if errors else answer

    def item_queries(self) -> list[tuple[str, list[int]]]:
        """Each batched item query's repo and numbers, in order"""
        return [(repo, [int(n) for _, n in ALIASED.findall(q)]) for repo, q in self.queries if ALIASED.search(q)]


def github_reads(runner: Runner) -> GitHubReads:
    return GitHubReads(runner, bot_login=lambda: nodes.BOT)


def test_s161_18_sixty_missing_refs_make_three_item_queries_with_the_single_reads_facts() -> None:
    """proves: S-161-18 (#3095): an empty cache's reads cost a query per 25 items, not one each"""
    found = {("o/r", n): open_node(n, nodes.said(f"comment on {n}")) for n in range(1, 61)}
    refs = [ItemRef("o/r", n) for n in range(1, 61)]
    batched = Runner(found)
    read = github_reads(batched).items(refs)
    assert batched.item_queries() == [
        ("o/r", list(range(1, 26))),
        ("o/r", list(range(26, 51))),
        ("o/r", list(range(51, 61))),
    ]
    assert len(batched.queries) == 3  # no thread holds more: nothing is paged back
    single = Runner(found)
    assert read == {r: github_reads(single).item(r) for r in refs}
    assert len(single.queries) == 60


def test_3095_a_null_node_or_an_erroring_alias_is_unread_and_the_others_are_read() -> None:
    found: dict[tuple[str, int], dict[str, Any] | None] = {("o/r", n): open_node(n) for n in (1, 3, 4, 5)}
    found["o/r", 2] = None
    runner = Runner(found, errors={("o/r", 4): "Resource not accessible by integration"})
    read = github_reads(runner).items([ItemRef("o/r", n) for n in range(1, 6)])
    assert len(runner.queries) == 1
    assert read[ItemRef("o/r", 2)] == Unread(
        ItemRef("o/r", 2), "o/r#2 can't be read: GitHub has no such issue or pull request"
    )
    unread = read[ItemRef("o/r", 4)]
    assert isinstance(unread, Unread) and "o/r#4 can't be read" in unread.why
    assert "Resource not accessible by integration" in unread.why
    for n in (1, 3, 5):
        facts = read[ItemRef("o/r", n)]
        assert isinstance(facts, ItemFacts) and facts.ref == ItemRef("o/r", n)


def test_3095_a_failed_batch_leaves_its_refs_unread_and_the_next_batch_is_read() -> None:
    found = {("o/r", n): open_node(n) for n in range(1, 31)}
    runner = Runner(found, failing=frozenset({("o/r", 3)}))
    read = github_reads(runner).items([ItemRef("o/r", n) for n in range(1, 31)])
    assert len(runner.item_queries()) == 2
    for n in range(1, 26):
        assert read[ItemRef("o/r", n)] == Unread(ItemRef("o/r", n), "gh api graphql exited 1: HTTP 502")
    assert all(isinstance(read[ItemRef("o/r", n)], ItemFacts) for n in range(26, 31))


def test_3095_a_long_thread_is_paged_back_for_its_item_alone() -> None:
    whole = open_node(2, nodes.said("the oldest"), nodes.said("a newer one"))
    thread = whole["comments"]["nodes"]
    capped = {**whole, "comments": {"pageInfo": {"hasPreviousPage": True, "startCursor": "c2"}, "nodes": thread[1:]}}
    found = {("o/r", 1): open_node(1), ("o/r", 2): capped, ("o/r", 3): open_node(3)}
    older = {"c2": {"pageInfo": {"hasPreviousPage": False, "startCursor": "c1"}, "nodes": thread[:1]}}
    runner = Runner(found, older=older)
    read = github_reads(runner).items([ItemRef("o/r", n) for n in (1, 2, 3)])
    assert len(runner.item_queries()) == 1 and len(runner.queries) == 2
    assert 'issueOrPullRequest(number: 2) { ... on Issue { comments(last: 100, before: "c2")' in runner.queries[1][1]
    assert read[ItemRef("o/r", 2)] == github_reads(Runner({("o/r", 2): whole})).item(ItemRef("o/r", 2))
    paged = read[ItemRef("o/r", 2)]
    assert isinstance(paged, ItemFacts) and len(paged.comments) == len(thread)


def relation(number: int, repo: str = "o/r") -> dict[str, Any]:
    """A closed blockedBy or subIssues node, as the item read's selection asks it"""
    return {
        "number": number,
        "state": "CLOSED",
        "stateReason": "COMPLETED",
        "closedAt": "2026-12-01T00:00:00Z",
        "repository": {"nameWithOwner": repo},
        "title": f"child {number}",
        "body": "",
        "createdAt": "2026-11-01T00:00:00Z",
    }


def connection(numbers: range, cursor: str | None, total: int | None = None) -> dict[str, Any]:
    page: dict[str, Any] = {
        "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
        "nodes": [relation(n) for n in numbers],
    }
    return page if total is None else {**page, "totalCount": total}


def test_3173_sub_issues_and_blockers_past_fifty_are_paged_and_counted() -> None:
    """#3173: an item with 87 sub-issues and 55 blockers keeps every one, past the first 50 of
    each, and counts its children from GitHub's totalCount"""
    capped = {
        **open_node(2683),
        "subIssues": connection(range(1000, 1050), "s50", total=87),
        "blockedBy": connection(range(2000, 2050), "b50"),
    }
    later = {"s50": connection(range(1050, 1087), None, total=87), "b50": connection(range(2050, 2055), None)}
    runner = Runner({("o/r", 2683): capped}, later=later)
    facts = github_reads(runner).item(ItemRef("o/r", 2683))
    assert facts.children == tuple(ItemRef("o/r", n) for n in range(1000, 1087))
    assert facts.blocked_by == tuple(ItemRef("o/r", n) for n in range(2000, 2055))
    assert facts.child_count == 87
    paged = [q for _, q in runner.queries if AFTER.search(q)]
    assert len(paged) == 2
    assert any('subIssues(first: 100, after: "s50")' in q for q in paged)
    assert any('blockedBy(first: 100, after: "b50")' in q for q in paged)


def test_3173_a_relation_cursor_that_does_not_advance_fails_the_item() -> None:
    capped = {**open_node(7), "subIssues": connection(range(1, 51), "s50")}
    runner = Runner({("o/r", 7): capped}, later={"s50": connection(range(51, 61), "s50")})
    with pytest.raises(ShipmillError, match=r"o/r#7.*sub-issues.*did not advance"):
        github_reads(runner).item(ItemRef("o/r", 7))


def test_3173_the_extraction_version_moved_past_the_capped_read() -> None:
    """D-210: rows a read that kept the first 50 sub-issues and blockers extracted are read again"""
    assert EXTRACTION >= 2


def linking(numbers: range, cursor: str | None, closes: bool = False) -> dict[str, Any]:
    """A timelineItems page: a cross-reference from each pull request, which closes the issue or not"""
    events = [
        {
            "willCloseTarget": closes,
            "isCrossRepository": False,
            "source": {"number": n, "state": "OPEN", "title": "", "body": "", "mergedAt": None, "closedAt": None}
            | {"isDraft": False, "labels": {"nodes": []}, "author": None, "authorAssociation": "NONE"},
        }
        for n in numbers
    ]
    return {"pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}, "nodes": events}


@pytest.mark.parametrize("batched", [False, True])
def test_3344_a_pull_request_linked_past_the_first_fifty_events_is_read(batched: bool) -> None:
    """#3344: an issue with 151 timeline events keeps every pull request, the closer at its last"""
    capped = {**open_node(7), "timelineItems": linking(range(100, 150), "t50")}
    later = {"t50": linking(range(150, 250), "t150"), "t150": linking(range(250, 251), None, closes=True)}
    runner = Runner({("o/r", 7): capped}, later=later)
    if batched:
        facts = github_reads(runner).items([ItemRef("o/r", 7)])[ItemRef("o/r", 7)]
        assert isinstance(facts, ItemFacts)
    else:
        facts = github_reads(runner).item(ItemRef("o/r", 7))
    assert [p.number for p in facts.pulls] == list(range(100, 251))
    assert facts.closes == (ItemRef("o/r", 250),)
    assert len(runner.queries) == 3


def test_3344_a_timeline_cursor_that_does_not_advance_fails_the_item() -> None:
    capped = {**open_node(7), "timelineItems": linking(range(100, 150), "t50")}
    runner = Runner({("o/r", 7): capped}, later={"t50": linking(range(150, 151), "t50")})
    with pytest.raises(ShipmillError, match=r"o/r#7.*timeline events.*did not advance"):
        github_reads(runner).item(ItemRef("o/r", 7))


def test_3344_the_extraction_version_moved_past_the_capped_timeline() -> None:
    """D-210: rows a read that kept the first 50 timeline events extracted are read again"""
    assert EXTRACTION >= 3


def test_3095_refs_of_two_repos_go_in_separate_queries_and_no_refs_make_no_call() -> None:
    found = {("o/r", 1): open_node(1), ("o/r", 2): open_node(2), ("o/s", 1): open_node(1)}
    runner = Runner(found)
    read = github_reads(runner).items([ItemRef("o/r", 1), ItemRef("o/s", 1), ItemRef("O/R", 2)])
    assert runner.item_queries() == [("o/r", [1, 2]), ("o/s", [1])]
    assert set(read) == {ItemRef("o/r", 1), ItemRef("o/s", 1), ItemRef("o/r", 2)}
    assert all(isinstance(f, ItemFacts) for f in read.values())
    assert github_reads(runner).items([]) == {} and len(runner.queries) == 2


def test_s161_18_a_cache_read_hands_its_missing_refs_to_one_batched_read(
    cache: Cache, forge: Forge, clock: Clock
) -> None:
    """proves: S-161-18 (#3095): a read's missing or stale refs are read together, and a read that
    misses none reads no item"""
    for n in range(1, 61):
        forge.put(issue(n))
    refs = [ref(n) for n in range(1, 61)]
    first = cache.read(refs, max_age=DAY)
    assert forge.batches == [refs] and first[ref(60)] == Known(forge.facts[ref(60)], T0)
    clock.at = T0 + dt.timedelta(hours=2)
    assert cache.read(refs, max_age=DAY) == first and forge.batches == [refs]
    forge.put(issue(7, T0 + dt.timedelta(hours=1)))  # its updatedAt moved: the next list read drops its row
    cache.read(refs, max_age=DAY, list_age=dt.timedelta(hours=1))
    assert forge.batches == [refs, [ref(7)]]


def with_login(folder: Path, reads: Reads, clock: Clock, login: str | None, extraction: int = EXTRACTION) -> Cache:
    """A cache whose reads extract with the --bot-login login (S-158-31)"""
    return Cache(folder, reads, clock, listed_mounts=LOCAL, login=lambda: login, extraction=extraction)


def test_s158_31_a_row_of_another_login_is_read_again(tmp_path: Path, forge: Forge, clock: Clock) -> None:
    """#3098: a row records the --bot-login its facts were extracted with; a reader of another
    login reads it again, one of the same login (GitHub's logins ignore case) serves it"""
    folder = tmp_path / "shipmill"
    forge.put(issue(1))
    bare = with_login(folder, forge, clock, None)
    bare.read([ref(1)], max_age=DAY)
    bare.read([ref(1)], max_age=DAY)
    assert forge.item_reads == [ref(1)]  # a no-login reader serves its own row
    app = with_login(folder, forge, clock, APP.login)
    app.read([ref(1)], max_age=DAY)
    assert forge.item_reads == [ref(1), ref(1)]  # the App-login reader reads a no-login row again
    with_login(folder, forge, clock, APP.login.upper()).read([ref(1)], max_age=DAY)
    assert forge.item_reads == [ref(1), ref(1)]
    with_login(folder, forge, clock, "app").read([ref(1)], max_age=DAY)  # a person's login, no [bot]
    bare.read([ref(1)], max_age=DAY)
    assert forge.item_reads == [ref(1)] * 4
    bare.close()
    app.close()


def test_s158_31_a_row_of_another_extraction_version_is_read_again(tmp_path: Path, forge: Forge, clock: Clock) -> None:
    folder = tmp_path / "shipmill"
    forge.put(issue(1))
    with_login(folder, forge, clock, None).read([ref(1)], max_age=DAY)
    with_login(folder, forge, clock, None).read([ref(1)], max_age=DAY)
    assert forge.item_reads == [ref(1)]
    later = with_login(folder, forge, clock, None, extraction=EXTRACTION + 1)
    later.read([ref(1)], max_age=DAY)
    assert forge.item_reads == [ref(1), ref(1)]
    later.close()


def test_s158_31_a_row_extracted_before_the_close_event_was_read_is_read_again(
    tmp_path: Path, forge: Forge, clock: Clock
) -> None:
    """proves: S-158-31 (#4078): a row extracted at 5, before the item cache's read filled an issue's
    close event (#4076), is read again, not served with no close"""
    folder = tmp_path / "shipmill"
    forge.put(issue(1))
    with_login(folder, forge, clock, None, extraction=5).read([ref(1)], max_age=DAY)
    assert forge.item_reads == [ref(1)]
    now = with_login(folder, forge, clock, None)
    now.read([ref(1)], max_age=DAY)
    assert forge.item_reads == [ref(1), ref(1)]
    now.close()


def outsider_node() -> dict[str, object]:
    """An issue an outsider opened, its body pasted from one of shipmill's own, the agent marker
    and an `item depends=#5` pair included, as the triage read reads it"""
    return {
        "number": 7,
        "title": "Plans page",
        "body": items.body("Plans page", depends=("#5",), repo=REPO),
        "createdAt": iso(T0 - DAY),
        "updatedAt": iso(T0),
        "author": {"__typename": "User", "login": "mallory"},
        "authorAssociation": "NONE",
        "labels": {"nodes": []},
        "assignees": {"nodes": []},
        "milestone": None,
        "comments": {"nodes": []},
        "timelineItems": {"nodes": []},
        "blockedBy": {"nodes": []},
        "subIssues": {"nodes": []},
        "parent": None,
    }


class Extracting:
    """Reads whose item read extracts an issue's facts from its node as GitHubReads does, with the
    --bot-login login gives; the list read is the forge's"""

    def __init__(self, node: dict[str, object], forge: Forge, login: str | None) -> None:
        self.node, self.forge, self.login = node, forge, login

    def listing(self, repo: str, recorded: object = None) -> items_listing.Listing:
        return self.forge.listing(repo)

    def item(self, ref: ItemRef) -> ItemFacts:

        self.forge.item_reads.append(ref)
        return item_facts.issue_facts(dict(self.node), ("acme", "widget"), self.login)

    def items(self, refs: Sequence[ItemRef]) -> dict[ItemRef, ItemFacts | Unread]:
        """#3095: the batched read, each ref read as item reads it"""
        return {r: self.item(r) for r in refs}


def test_s158_31_an_outsiders_depends_pair_gives_the_app_reader_no_waits_on(
    tmp_path: Path, forge: Forge, clock: Clock
) -> None:
    """#3098, D-62: with no login, any body carrying the agent marker counts as shipmill's own, so
    a no-login reader's row holds the outsider's pasted `item depends=#5` as a waits_on and its
    link; a reader with the App's login neither serves that row nor follows its link"""
    folder = tmp_path / "shipmill"
    forge.put(issue(7))  # its list row: its updatedAt is the node's
    node = outsider_node()
    bare = with_login(folder, Extracting(node, forge, None), clock, None)
    found = bare.read([ref(7)], max_age=DAY)[ref(7)]
    assert isinstance(found, Known) and found.facts.waits_on == (ref(5),)
    assert bare.drill(ref(7), 20) == (ref(5),)
    app = with_login(folder, Extracting(node, forge, APP.login), clock, APP.login)
    assert app.drill(ref(7), 20) == ()  # the no-login row's link is not followed
    found = app.read([ref(7)], max_age=DAY)[ref(7)]
    assert isinstance(found, Known) and found.facts.waits_on == ()
    assert app.drill(ref(7), 20) == () and forge.item_reads == [ref(7), ref(7)]
    bare.close()
    app.close()


def test_s158_31_the_writers_record_the_login_they_extracted_with(tmp_path: Path, forge: Forge, clock: Clock) -> None:
    """#3098: item_cache.record and the triage read's keep_facts write each row with the login
    they extracted with, so a reader of that login serves it and a reader of none reads it again"""
    clone = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    folder = state_folder(clone)
    assert folder is not None
    forge.put(issue(1))
    forge.put(issue(7))
    assert store_cache.record(folder, [issue(1)], T0, login=APP.login, mounts=LOCAL) is None
    keep_facts([outsider_node()], ("acme", "widget"), T0, clone, APP.login)
    app = with_login(folder, forge, clock, APP.login)
    found = app.read([ref(1), ref(7)], max_age=DAY)[ref(7)]
    assert forge.item_reads == [] and isinstance(found, Known) and found.facts.waits_on == ()
    with_login(folder, forge, clock, None).read([ref(1), ref(7)], max_age=DAY)
    assert forge.item_reads == [ref(1), ref(7)]
    app.close()


def test_s158_31_a_write_with_no_body_keeps_no_body_another_login_extracted(
    tmp_path: Path, forge: Forge, clock: Clock
) -> None:
    """#3098, 3b: a read that gave no body keeps the stored body's texts and marks rows only when a
    reader of its own login and extraction version wrote them; else the row it records as its own
    login's would hold a body extracted under another, the outsider's markers kept as shipmill's"""

    folder = tmp_path / "shipmill"
    node = outsider_node()
    bare = with_login(folder, forge, clock, None)
    assert bare.write(item_facts.issue_facts(dict(node), ("acme", "widget"), None), T0)
    stored = bare.known(ref(7))
    assert stored is not None and stored.facts.body is not None and stored.facts.body.own
    app = with_login(folder, forge, clock, APP.login)
    headless = {k: v for k, v in node.items() if k != "createdAt"}  # a read that gave no body facts
    assert app.write(item_facts.issue_facts(headless, ("acme", "widget"), APP.login), T0)
    found = app.known(ref(7))
    assert found is not None and found.facts.body is None
    bare.close()
    app.close()
