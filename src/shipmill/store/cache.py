"""Spec 158: the item cache, `model.ItemSource` over SQLite, lifted from the old
`item_cache.py` into `store/` (spec 166 section 7, S-1).

`items-v<N>.db` sits in the gate's state folder, `<git common dir>/shipmill`, which every worktree
of a clone shares (`store.files`). It holds GitHub's facts per item (`model.ItemFacts`) and
nothing derived: a reader derives state, holder and chain on read with `model.derive`. GitHub
stays the source: deleting the file loses nothing a read can't rebuild (N-2).

A signal that a row may be stale deletes it, and a missing row is read: the list read deletes the
rows whose `updatedAt`, head or check rollup moved, the rows of items that left the open set, and
the rows of issues whose blocker closed since the last list read, leaving a tombstone for each; an
operation's `forget` deletes the rows it wrote on, leaving a tombstone too. A read begun before a
tombstone is refused, however late it ends (S-171-45). A row read longer than `max_age` ago is
missing. D-211: the list read's listing is kept too, in the `answers` table, so
`items show` answers from the cache as it is (`model.AS_IS`) with no list read.

The cache reads GitHub through `Reads`, a protocol its caller implements, and reads a text's
markers through the `TextRead` its caller passes, so it imports no read of GitHub's (S-1, S-2).
"""

import datetime as dt
import json
import os
import sqlite3
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from shipmill.domain.author import Author, app_of
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import CHANGES, Change, Created, apply_change, changed, created_facts
from shipmill.domain.items.goal import GoalFacts, KeptDirection
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_text import extracted
from shipmill.domain.items.listing import Listing, ListingRead, RecordedWaits
from shipmill.domain.items.source import AS_IS, Known, Unread
from shipmill.domain.items.verdict import BaseHead, StoredVerdict, VerdictKey, VerdictStore
from shipmill.domain.marks.codec import Malformed, Marker
from shipmill.domain.reference import ItemRef
from shipmill.store import verdict_row
from shipmill.store.codec import (
    BODY_SEQ,
    DRILL,
    EXTRACTION,
    SCHEMA,
    TABLES,
    decode,
    drop,
    encode,
    follow,
    goal_key,
    goal_of,
    goal_record,
    insert,
    key,
    listing_key,
    listing_of,
    listing_record,
    listing_repo,
    login_key,
    moment,
    moved,
    older,
    recorded,
    stamp,
)
from shipmill.store.connection import CacheLocked, connected
from shipmill.store.files import NAME, sweep, synced

type TextRead = Callable[
    [ItemRef, str, Author, dt.datetime, str | None],
    tuple[bool, tuple[Marker, ...], tuple[Malformed, ...], tuple[str, ...]],
]
"""How the cache's reads extract a text, `(ref, body, author, at, app)`: whether it is shipmill's
own, its markers and malformed lines, and the asks its question names; `app` is the App's
login where one is set (D-62). `domain`'s `extracted` unless a caller passes another"""

BUSY_MS = 5000  # S-158-1: a writer waits this long for another's lock

MARK_KEPT = dt.timedelta(hours=1)
"""How long a tombstone stays its item's own. Older ones are folded into one time for the whole repo
(`_fold`), so a read slower than this is refused for any item, and one tombstone is never lost"""

READ_TRIES = 3  # a read a write lands in is made again, at most this many reads in all

CURSOR_OVERLAP = dt.timedelta(minutes=5)  # walk.CURSOR_OVERLAP: an update GitHub indexed late is listed again

FRESH = "fresh:"  # before an item's key: the tombstone a read at max_age 0 leaves
FOLDED = "forgotten:"  # before a repo, in `meta`: its newest tombstone `_fold` dropped


class Mode(StrEnum):
    """How the cache opened: for writing, read-only (`mode=ro`), or not at all, every read then
    going to GitHub without a write (S-158-12)"""

    WRITE = "write"
    READ_ONLY = "read-only"
    NONE = "none"


class Reads(Protocol):
    """What the cache reads GitHub through: a repo's list read (spec 123) and the full reads of
    a call's refs together (#3095), each ref's facts, or `Unread` naming why GitHub couldn't
    give them"""

    def listing(self, repo: str, recorded: Mapping[int, RecordedWaits]) -> Listing:
        """recorded: what the cache keeps of the open issues' marks, waits the list read asks no text for"""
        ...

    def items(self, refs: Sequence[ItemRef]) -> Mapping[ItemRef, ItemFacts | Unread]: ...


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


@dataclass(frozen=True, slots=True)
class Opened:
    """How the cache opened: its mode, its connection (None when it didn't open), why it didn't
    open for writing, and its journal mode"""

    mode: Mode
    db: sqlite3.Connection | None
    why: str | None
    journal: str | None


def connect(path: Path, journal: str) -> sqlite3.Connection:
    db = connected(path, timeout=BUSY_MS / 1000)
    try:
        db.execute(f"PRAGMA busy_timeout = {BUSY_MS}")
        found = db.execute(f"PRAGMA journal_mode = {journal}").fetchone()[0]
        if str(found).lower() != journal.lower():
            raise ShipmillError(f"the item cache {path} can't use journal_mode={journal}: it reads {found}")
    except ShipmillError:
        db.close()
        raise
    return db


def create(path: Path, journal: str) -> sqlite3.Connection:
    """The cache at path open for writing with its tables, a file of another schema deleted first"""
    db = connect(path, journal)
    try:
        if schema_of(db) not in (None, str(SCHEMA)):
            db.close()
            for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
                p.unlink(missing_ok=True)
            db = connect(path, journal)
        for statement in TABLES:
            db.execute(statement)
        db.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema', ?)", (str(SCHEMA),))
    except ShipmillError:
        db.close()
        raise
    return db


def created(path: Path, journal: str) -> sqlite3.Connection:
    """`create`, tried again while another process holds the file: SQLite refuses at once, without
    waiting busy_timeout, a file two processes turn to WAL together"""
    until = time.monotonic() + BUSY_MS / 1000
    while True:
        try:
            return create(path, journal)
        except CacheLocked:
            if time.monotonic() >= until:
                raise
        time.sleep(0.02)


def schema_of(db: sqlite3.Connection) -> str | None:
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "meta" not in tables:
        return None
    row = db.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
    return None if row is None else str(row[0])


def open_cache(folder: Path, at: dt.datetime, listed_mounts: str) -> Opened:
    """S-158-1, S-158-4, S-158-10, S-158-12, S-158-13: open items-v<N>.db in folder: WAL, or
    rollback-journal on a network or synced file system; a file of another schema deleted and
    created again; for writing, else read-only, else not at all, naming why"""
    path = folder / NAME
    journal = "DELETE" if synced(folder.parent, listed_mounts) is not None else "WAL"
    why: str | None = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        writable = os.access(folder, os.W_OK)
    except OSError as error:
        writable, why = False, f"{folder}: {error.strerror}"
    if not writable and why is None:
        why = f"{folder} is not writable"
    if writable:
        sweep(folder, at)
        return Opened(Mode.WRITE, created(path, journal), None, journal)
    if not path.exists():
        return Opened(Mode.NONE, None, why, None)
    try:
        db = connected(path, read_only=True)
        if schema_of(db) != str(SCHEMA):
            db.close()
            return Opened(Mode.NONE, None, f"{why}, and its schema is not {SCHEMA}", None)
        return Opened(Mode.READ_ONLY, db, why, None)
    except ShipmillError as error:
        return Opened(Mode.NONE, None, f"{why}, and it doesn't open read-only: {error}", None)


class Cache:
    """S-158-5: `model.ItemSource` over items-v<N>.db: rows no older than a reader's max_age, a
    repo's list read when its listed_at is older, and a full read of each missing row, written
    with its links in one transaction"""

    def __init__(
        self,
        folder: Path,
        reads: Reads,
        clock: Callable[[], dt.datetime] = now,
        *,
        listed_mounts: str,
        login: Callable[[], str | None] = lambda: None,
        extraction: int = EXTRACTION,
        text: TextRead = extracted,
    ) -> None:
        """login gives the --bot-login reads extracts facts with (D-62), asked when a row is read or
        written, as items show sets it only once its rules are (S-158-31); text is how its reads
        extract a text, which `apply` needs too (S-2: `domain`'s, so the store imports no read)"""
        self._reads = reads
        self._clock = clock
        self._login = login
        self._extraction = extraction
        self._text = text
        self._opened = open_cache(folder, clock(), listed_mounts)
        self._heads: dict[str, BaseHead | None] = {}  # S-159-13: each repo's default head, as listed
        # D-211: each repo's listing this cache listed or read back, when it was listed, and the record
        # the file held then; no record for a listing the file doesn't keep
        self._listings: dict[str, tuple[Listing, dt.datetime, str | None]] = {}

    @property
    def mode(self) -> Mode:
        return self._opened.mode

    def clock(self) -> dt.datetime:
        return self._clock()

    @property
    def why(self) -> str | None:
        """S-158-12: why the cache didn't open for writing; None when it did"""
        return self._opened.why

    @property
    def journal(self) -> str | None:
        return self._opened.journal

    def close(self) -> None:
        if self._opened.db is not None:
            self._opened.db.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """One short BEGIN IMMEDIATE transaction"""
        db = self._opened.db
        if db is None or self._opened.mode is not Mode.WRITE:
            raise ShipmillError(f"the item cache can't be written: {self.why}")
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.execute("COMMIT")
        finally:
            if db.in_transaction:
                db.execute("ROLLBACK")

    @staticmethod
    @contextmanager
    def _read(db: sqlite3.Connection) -> Iterator[None]:
        """One read transaction, so its statements read one snapshot (a deferred BEGIN; a read-only
        cache opens one too)"""
        db.execute("BEGIN")
        try:
            yield
        finally:
            if db.in_transaction:  # ended on every path, so a reader never pins the WAL
                db.execute("COMMIT")

    def listed_at(self, repo: str) -> dt.datetime | None:
        db = self._opened.db
        if db is None:
            return None
        row = db.execute("SELECT listed_at FROM lists WHERE repo = ?", (repo.casefold(),)).fetchone()
        return None if row is None else moment(row["listed_at"], "listed_at")

    def _identity(self) -> dict[str, object]:
        """S-158-31: what this cache's reads extract facts with, as an items row records it"""
        return {"login": login_key(self._login()), "extraction": self._extraction}

    def recorded(self, repo: str) -> dict[int, RecordedWaits]:
        """The waits of repo's open issues that this cache's own rows hold and no relation does (D-242)"""
        return {} if self._opened.db is None else recorded(self._opened.db, repo, self._identity())

    def _row(self, ref: ItemRef, *, own: bool = False) -> Known | None:
        """ref's row with its links, texts and marks rows, read in one transaction, so in one
        snapshot (#3097: a write or a list read committed between them can't mix two versions'
        facts, or drop its texts and marks); with own, only a row extracted with this cache's
        login and extraction version (S-158-31), another's then None"""
        db = self._opened.db
        if db is None:
            return None
        with self._read(db):
            row = db.execute("SELECT * FROM items WHERE key = ?", (key(ref),)).fetchone()
            if row is None:
                return None
            if own and {k: row[k] for k in ("login", "extraction")} != self._identity():
                return None
            links = db.execute("SELECT * FROM links WHERE src = ? ORDER BY kind, seq", (key(ref),)).fetchall()
            texts = db.execute("SELECT * FROM texts WHERE item = ? ORDER BY seq", (key(ref),)).fetchall()
            marks = db.execute("SELECT * FROM marks WHERE item = ? ORDER BY seq, line", (key(ref),)).fetchall()
        return decode(row, links, texts, marks)

    def known(self, ref: ItemRef) -> Known | None:
        """The row there is for ref, whatever its age and whatever login extracted it; None
        without one"""
        return self._row(ref)

    def drill(self, ref: ItemRef, depth: int) -> tuple[ItemRef, ...]:
        """S-158-14: the items the stored links reach from ref, in one recursive query: what it
        waits on, its sub-issues and the pull requests that close it, transitively to depth
        through the open ones (a closed item's own links keep nothing open), then
        its parent and the items whose links wait on it, one level; ref itself not among them.
        S-158-31: the links of rows another login or extraction version extracted are not followed"""
        db = self._opened.db
        if db is None:
            return ()
        rows = db.execute(DRILL, {"root": key(ref), "depth": depth, **self._identity()}).fetchall()
        found = (ItemRef.parse(str(r["ref"])) for r in rows)
        return tuple(dict.fromkeys(r for r in found if r != ref))

    def write(self, facts: ItemFacts, read_at: dt.datetime) -> bool:
        """S-158-29: write an item's facts and links read at read_at, in one transaction; refused,
        leaving the stored state, when the stored row's updated_at is newer than the write's or a
        tombstone of the item was left after the read began. A read that gave no body facts (no
        createdAt) keeps the stored body's texts and marks rows, never writing none over them (3b).
        Whether it was written. S-158-31: the row records the login and extraction version this
        cache's reads extract with, and keeps a stored body only one of the same extracted"""
        encoded = encode(facts, read_at)
        identity = self._identity()
        row = {**encoded.row, **identity}
        with self._write() as db:
            stored = db.execute(
                "SELECT updated_at, login, extraction FROM items WHERE key = ?", (row["key"],)
            ).fetchone()
            if stored is not None and older(facts.updated_at, stored["updated_at"]):
                return False
            if self._marked(db, facts.ref, read_at) or self._marked(db, facts.ref, read_at, prefix=FRESH):
                return False
            kept_texts: list[tuple[object, ...]] = []
            kept_marks: list[tuple[object, ...]] = []
            same = stored is not None and {k: stored[k] for k in identity} == identity
            if facts.body is None and same:
                kept_texts = [
                    tuple(r)
                    for r in db.execute(
                        "SELECT item, seq, text, login, association, bot, at, edited, shipmill, asks FROM texts"
                        " WHERE item = ? AND seq = ?",
                        (row["key"], BODY_SEQ),
                    )
                ]
                kept_marks = [
                    tuple(r)
                    for r in db.execute(
                        "SELECT item, seq, line, kind, keys, author, at, head FROM marks WHERE item = ? AND seq = ?",
                        (row["key"], BODY_SEQ),
                    )
                ]
            columns = ", ".join(row)
            db.execute(
                f"INSERT OR REPLACE INTO items ({columns}) VALUES ({', '.join('?' for _ in row)})", tuple(row.values())
            )
            drop(db, str(row["key"]))
            encoded.texts.extend(kept_texts)
            encoded.marks.extend(kept_marks)
            db.executemany("INSERT INTO links (src, dst, kind, seq, dst_ref) VALUES (?, ?, ?, ?, ?)", encoded.links)
            db.executemany(
                "INSERT INTO texts (item, seq, text, login, association, bot, at, edited, shipmill, asks)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                encoded.texts,
            )
            db.executemany(
                "INSERT INTO marks (item, seq, line, kind, keys, author, at, head) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                encoded.marks,
            )
        return True

    def answer(self, asked: str, max_age: dt.timedelta) -> str | None:
        """#2939: the answer kept for a repo read, when read no longer than max_age ago; None
        without one"""
        db = self._opened.db
        if db is None:
            return None
        row = db.execute("SELECT read_at, answer FROM answers WHERE key = ?", (asked,)).fetchone()
        if row is None or self._clock() - moment(row["read_at"], "an answer's read_at") > max_age:
            return None
        return str(row["answer"])

    def keep_answer(self, asked: str, answer: str, read_at: dt.datetime) -> None:
        """#2939: keep a repo read's answer read at read_at; a cache not open for writing keeps
        nothing (S-158-12)"""
        if self._opened.mode is not Mode.WRITE:
            return
        with self._write() as db:
            kept = (asked, stamp(read_at), answer)
            db.execute("INSERT OR REPLACE INTO answers (key, read_at, answer) VALUES (?, ?, ?)", kept)

    def forget(self, refs: Iterable[ItemRef]) -> None:
        """Drop the rows of these items and leave a tombstone each, so a slow reader that read one
        before can't write it back (S-158-29); an operation's forget drops a pull request's
        verdict too (spec 159, section 3)"""
        self._drop(refs)

    @staticmethod
    def _marked(db: sqlite3.Connection, ref: ItemRef, since: dt.datetime, *, prefix: str = "") -> bool:
        """S-171-45: whether a write left a tombstone of ref after since, its own or one folded into
        its repo's; with prefix FRESH, whether a fresh read did"""
        row = db.execute(
            "SELECT MAX(at) FROM (SELECT at FROM forgotten WHERE key = ?"
            " UNION ALL SELECT value FROM meta WHERE key = ?)",
            (prefix + key(ref), FOLDED + ref.repo.casefold()),
        ).fetchone()
        return row[0] is not None and moment(row[0], "tombstone") > since

    @staticmethod
    def _fold(db: sqlite3.Connection, folded: str, before: dt.datetime) -> None:
        """S-171-45: drop the repo's tombstones older than before, the newest kept as the repo's own
        time, so a read begun before a dropped one is refused still"""
        gone = "FROM forgotten WHERE repo = ? AND at < ?"
        newest = db.execute(f"SELECT MAX(at) {gone}", (folded, stamp(before))).fetchone()[0]
        if newest is not None:
            db.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?)"
                " ON CONFLICT (key) DO UPDATE SET value = MAX(value, excluded.value)",
                (FOLDED + folded, newest),
            )
            db.execute(f"DELETE {gone}", (folded, stamp(before)))

    def _drop(self, refs: Iterable[ItemRef], *, fresh: bool = False) -> None:
        """The rows of refs deleted and a tombstone left for each; with fresh, for a read at max_age 0,
        which is no write: it keeps the verdicts, and a read it crosses isn't made again"""
        at = stamp(self._clock())
        with self._write() as db:
            for ref in refs:
                db.execute("DELETE FROM items WHERE key = ?", (key(ref),))
                drop(db, key(ref))
                if not fresh:
                    db.execute("DELETE FROM verdicts WHERE pull = ?", (verdict_row.pull_key(ref),))
                db.execute(
                    "INSERT OR REPLACE INTO forgotten (key, repo, at) VALUES (?, ?, ?)",
                    ((FRESH if fresh else "") + key(ref), ref.repo.casefold(), at),
                )

    # -- spec 158 section 11 (D-217): shipmill's own writes, followed in the rows and the listing

    def extract(
        self, ref: ItemRef, body: str, author: Author, at: dt.datetime
    ) -> tuple[bool, tuple[Marker, ...], tuple[Malformed, ...], tuple[str, ...]]:
        """`model.Extract` as this cache's reads extract a text (`codec.EXTRACTION`, with its
        --bot-login): whether it is shipmill's own, its markers and malformed lines, and the asks
        its question names"""
        app = app_of(self._login())
        return self._text(ref, body, author, at, app)

    def apply(self, changes: Sequence[Change]) -> frozenset[ItemRef]:
        """S-158-32, S-158-34, S-158-35: follow shipmill's own writes in one transaction. Each item
        a change names: its row, when one of this cache's login and extraction version holds it and
        every change of the item applies (`model.apply_change`), is rewritten with the facts they
        give, its `read_at` and `updated_at` kept and its `written_at` the write's time (#4040: when
        the row last changed, which a read's row has none of); a filed issue gets its row when the answer gave
        every fact a full read extracts (`model.created_facts`); any other row is dropped. Either
        way a tombstone is left as `forget` leaves one (S-158-29), and a pull request's verdict goes.
        Each kept listing follows the changes or is dropped (`follow`). The items whose rows it
        wrote; none for a cache not open for writing (S-158-12)"""
        wrote = tuple(changes)
        if not all(isinstance(change, CHANGES) for change in wrote):
            raise ShipmillError(f"the item cache applies model.Changes alone, not {wrote!r}")
        if self._opened.mode is not Mode.WRITE or not wrote:
            return frozenset()
        by_item: dict[ItemRef, list[Change]] = {}
        for change in wrote:
            for ref in changed(change):
                by_item.setdefault(ref, []).append(change)
        at = self._clock()
        identity = self._identity()
        written: set[ItemRef] = set()
        with self._write() as db:
            for ref, mine in by_item.items():
                facts, read_at = self._applied(db, ref, mine, identity, at)
                k = key(ref)
                db.execute("DELETE FROM items WHERE key = ?", (k,))
                drop(db, k)
                db.execute("DELETE FROM verdicts WHERE pull = ?", (verdict_row.pull_key(ref),))
                db.execute(
                    "INSERT OR REPLACE INTO forgotten (key, repo, at) VALUES (?, ?, ?)",
                    (k, ref.repo.casefold(), stamp(at)),
                )
                if facts is None:
                    continue
                insert(db, encode(facts, read_at, at), identity)
                written.add(ref)
            for row in db.execute("SELECT key, read_at, answer FROM answers").fetchall():
                listed = listing_repo(str(row["key"]))
                if listed is None:
                    continue
                self._listings.pop(listed, None)
                found = follow(listing_of(str(row["answer"])), listed, wrote)
                if found is None:
                    db.execute("DELETE FROM answers WHERE key = ?", (row["key"],))
                else:
                    db.execute("UPDATE answers SET answer = ? WHERE key = ?", (listing_record(found), row["key"]))
        return frozenset(written)

    def unlist(self, repos: Iterable[str], *, texts: Iterable[ItemRef] = ()) -> None:
        """S-158-37: drop the kept listing of each repo in repos, where a hand-run write moved what
        a listing holds and names no change it can follow (a label edit beside another edit, a
        write gh reported failed, a create whose URL wasn't read, a pull request named by branch);
        and of the repo of each item in texts, a comment's item, whose entry has a blocker
        its marks give, as `follow` drops it. Each repo gets a tombstone, as
        `forget` leaves one, so a list read begun before the write keeps no listing (S-158-36). A
        cache not open for writing drops nothing (S-158-12)"""
        if self._opened.mode is not Mode.WRITE:
            return
        dropped = {repo.casefold() for repo in repos}
        at = stamp(self._clock())
        with self._write() as db:
            for ref in texts:
                folded = ref.repo.casefold()
                if folded in dropped:
                    continue
                row = db.execute("SELECT answer FROM answers WHERE key = ?", (listing_key(ref.repo),)).fetchone()
                entry = None if row is None else listing_of(str(row["answer"])).items.get(ref.number)
                if entry is not None and entry.recorded:
                    dropped.add(folded)
            for folded in dropped:
                self._listings.pop(folded, None)
                db.execute("DELETE FROM answers WHERE key = ?", (listing_key(folded),))
                db.execute(
                    "INSERT OR REPLACE INTO forgotten (key, repo, at) VALUES (?, ?, ?)",
                    (listing_key(folded), folded, at),
                )

    def _applied(
        self,
        db: sqlite3.Connection,
        ref: ItemRef,
        changes: Sequence[Change],
        identity: Mapping[str, object],
        at: dt.datetime,
    ) -> tuple[ItemFacts | None, dt.datetime]:
        """The facts ref's row takes once changes moved it, and the read_at it keeps; None facts
        where the row is another's, none is held, or a change doesn't apply (S-158-34)"""
        row = db.execute("SELECT * FROM items WHERE key = ?", (key(ref),)).fetchone()
        facts: ItemFacts | None
        if row is not None:
            if {k: row[k] for k in identity} != identity:
                return None, at
            links = db.execute("SELECT * FROM links WHERE src = ? ORDER BY kind, seq", (key(ref),)).fetchall()
            texts = db.execute("SELECT * FROM texts WHERE item = ? ORDER BY seq", (key(ref),)).fetchall()
            marks = db.execute("SELECT * FROM marks WHERE item = ? ORDER BY seq, line", (key(ref),)).fetchall()
            known = decode(row, links, texts, marks)
            facts, read_at, rest = known.facts, known.read_at, changes
        else:
            created = next((c for c in changes if isinstance(c, Created) and c.ref == ref), None)
            if created is None or changes[0] is not created:
                return None, at
            facts, read_at, rest = created_facts(created, self.extract), at, changes[1:]
        for change in rest:
            if facts is None:
                break
            facts = apply_change(facts, change, self.extract)
        return facts, read_at

    # -- spec 159: model.VerdictStore over the verdicts table, its columns verdict_row's alone

    def get(self, pull: ItemRef, key: VerdictKey) -> StoredVerdict | None:
        """S-159-2, section 5: pull's stored verdict when its key equals key part for part"""
        db = self._opened.db
        if db is None:
            return None
        row = db.execute("SELECT * FROM verdicts WHERE pull = ?", (verdict_row.pull_key(pull),)).fetchone()
        return verdict_row.matching(row, key)

    def put(self, pull: ItemRef, key: VerdictKey, verdict: StoredVerdict) -> bool:
        """S-159-6: keep the verdict in one BEGIN IMMEDIATE transaction, refused, leaving the stored
        row, when that row was judged later; a cache not open for writing keeps nothing. Whether it
        was written; a SQLite failure raises a ShipmillError"""
        if self._opened.mode is not Mode.WRITE:
            return False
        row = verdict_row.encode(pull, key, verdict)
        try:
            with self._write() as db:
                stored = db.execute("SELECT judged_at FROM verdicts WHERE pull = ?", (row["pull"],)).fetchone()
                if stored is not None and verdict.judged_at < verdict_row.moment(stored["judged_at"], "judged_at"):
                    return False
                columns = ", ".join(row)
                db.execute(
                    f"INSERT OR REPLACE INTO verdicts ({columns}) VALUES ({', '.join('?' for _ in row)})",
                    tuple(row.values()),
                )
        except ShipmillError as error:
            raise ShipmillError(f"the item cache can't keep {pull}'s verdict: {error}") from error
        return True

    def threads(self, pull: ItemRef) -> tuple[ItemRef, ...]:
        """Section 5: the items pull's stored key names as its threads"""
        db = self._opened.db
        if db is None:
            return ()
        row = db.execute("SELECT * FROM verdicts WHERE pull = ?", (verdict_row.pull_key(pull),)).fetchone()
        return verdict_row.threads(row)

    def listed_head(self, repo: str) -> BaseHead | None:
        """S-159-13: the repo's default branch head and its rollup, as this cache's list read of it
        gave them in the same query; None when it listed the repo not, or read no head"""
        return self._heads.get(repo.casefold())

    def direction(self, repo: str) -> KeptDirection | None:
        """S-161 section 8: repo's goal rows and the direction SHAs they were read from, both read
        in one transaction, so in one snapshot (#3074: a keep between them can't pair the SHAs with
        goals they weren't read with); None before the direction was read into this cache"""
        db = self._opened.db
        if db is None:
            return None
        folded = repo.casefold()
        with self._read(db):
            files = db.execute("SELECT path, sha, read_at FROM direction WHERE repo = ?", (folded,)).fetchall()
            goals = db.execute("SELECT facts FROM goals WHERE repo = ? ORDER BY key", (folded,)).fetchall()
        if not files:
            return None
        found = tuple(sorted((goal_of(str(g["facts"])) for g in goals), key=lambda g: g.ref))
        read_at = min(moment(f["read_at"], "a direction row's read_at") for f in files)
        return KeptDirection({str(f["path"]): str(f["sha"]) for f in files}, found, read_at)

    def keep_direction(
        self, repo: str, shas: Mapping[str, str], goals: Sequence[GoalFacts], read_at: dt.datetime
    ) -> None:
        """S-161 section 8: keep the direction read at read_at: every goal it has and the SHA of
        each of its files, deleting the rows of goals and files it no longer has, in one
        transaction; a cache not open for writing keeps nothing (S-158-12). No SHAs is a direction
        gone entirely (#3074): it has no goal, and every row of the repo is deleted"""
        if not shas and goals:
            raise ShipmillError(f"{repo}'s direction is kept with the SHA of each of its files, and none was given")
        if any(g.ref.repo.casefold() != repo.casefold() for g in goals):
            raise ShipmillError(f"a goal of {repo}'s direction is a goal of {repo}")
        if self._opened.mode is not Mode.WRITE:
            return
        folded, at = repo.casefold(), stamp(read_at)
        with self._write() as db:
            db.execute("DELETE FROM goals WHERE repo = ?", (folded,))
            db.execute("DELETE FROM direction WHERE repo = ?", (folded,))
            for goal in goals:
                kept = (goal_key(goal.ref), folded, at, json.dumps(goal_record(goal)))
                db.execute("INSERT INTO goals (key, repo, read_at, facts) VALUES (?, ?, ?, ?)", kept)
            for path, sha in shas.items():
                db.execute(
                    "INSERT INTO direction (repo, path, sha, read_at) VALUES (?, ?, ?, ?)", (folded, path, sha, at)
                )

    def refresh(self, repo: str) -> Listing:
        """S-158-3: the repo's list read, then what it shows kept as `keep` keeps it, read with this
        cache's own login, so with no login asked of it (D-217); a cache not open for writing keeps
        nothing (S-158-12). S-171-45: the kept listing where a newer list read overtook this one"""
        start = self._clock()
        folded = repo.casefold()
        listing = self._reads.listing(repo, self.recorded(repo))
        self._listings.pop(folded, None)
        if self._keep(repo, listing, start, own=True):
            self._listings[folded] = (listing, start, listing_record(listing))
        elif self._opened.mode is not Mode.WRITE:
            self._listings[folded] = (listing, start, None)
        else:  # S-158-36: a write after the read began moved it, or a newer list read overtook it
            newer = self.kept_listing(repo)
            if newer is not None and newer[1] > start:
                return newer[0]
        self._heads[folded] = listing.default
        return listing

    def keep(self, repo: str, listing: Listing, started: dt.datetime, login: str | None) -> bool:
        """S-158-38: `_keep` of a list read made with login, this cache's own or another's (D-210),
        the cache's login asked before its transaction, as asking it may keep an answer"""
        if self._opened.mode is not Mode.WRITE:
            return False
        return self._keep(repo, listing, started, own=login_key(login) == login_key(self._login()))

    def _keep(self, repo: str, listing: Listing, started: dt.datetime, *, own: bool) -> bool:
        """S-158-3, S-158-9, S-158-27, S-158-29, S-158-38: what a list read of repo that began at
        started shows, in one transaction: the rows it shows stale deleted (a row whose updatedAt
        moved, a pull request's whose head or check rollup moved, an open row the list no longer
        names, a closed row it names again, an open issue's whose blocker closed at or after the
        last listed_at, and a closed row no open row links to), each stale row leaving a tombstone
        at the read's start (#3097); then, only when own, the login whose rows gave the list read its
        recorded waits being this cache's own (D-210), and no tombstone of the repo is newer than started
        (D-217: a write-through or a forget after the read began), the listing kept with its
        listed_at and the repo's old tombstones folded. S-171-45: a list read begun before the one
        last kept says nothing newer, so it changes nothing. Whether the listing was kept; a cache not
        open for writing keeps nothing (S-158-12)"""
        if self._opened.mode is not Mode.WRITE:
            return False
        folded = repo.casefold()
        with self._write() as db:
            since = self.listed_at(repo)
            # one later than this clock is no newer list: the clock was set back
            if since is not None and started < since + CURSOR_OVERLAP <= self._clock():
                return False
            newest = db.execute("SELECT MAX(at) FROM forgotten WHERE repo = ?", (folded,)).fetchone()[0]
            kept = own and (newest is None or moment(newest, "tombstone") <= started)
            stale: set[str] = set()
            for row in db.execute("SELECT * FROM items WHERE repo = ?", (folded,)).fetchall():
                number = int(str(row["key"]).rsplit("#", 1)[1])
                listed = listing.items.get(number)
                if not row["open"]:  # a closed row the open list names was reopened
                    if listed is not None:
                        stale.add(row["key"])
                elif listed is None or moved(row, listed, since):
                    stale.add(row["key"])
            for k in stale:
                db.execute("DELETE FROM items WHERE key = ?", (k,))
                drop(db, k)
                # #3097: a tombstone at the read's start, as forget leaves, so another reader's write
                # of facts read before it is refused (S-158-29); a later one kept; the next list read drops it
                tomb = db.execute("SELECT at FROM forgotten WHERE key = ?", (k,)).fetchone()
                if tomb is None or moment(tomb["at"], "tombstone") < started:
                    db.execute(
                        "INSERT OR REPLACE INTO forgotten (key, repo, at) VALUES (?, ?, ?)", (k, folded, stamp(started))
                    )
            db.execute(
                "DELETE FROM items WHERE open = 0 AND key NOT IN"
                " (SELECT l.dst FROM links l JOIN items i ON i.key = l.src WHERE i.open = 1)"
            )
            db.execute("DELETE FROM links WHERE src NOT IN (SELECT key FROM items)")
            db.execute("DELETE FROM texts WHERE item NOT IN (SELECT key FROM items)")
            db.execute("DELETE FROM marks WHERE item NOT IN (SELECT key FROM items)")
            # spec 159, section 3: a pull request's verdict goes once it left the open set
            for row in db.execute("SELECT pull FROM verdicts WHERE repo = ?", (folded,)).fetchall():
                if int(str(row["pull"]).rsplit("#", 1)[1]) not in listing.items:
                    db.execute("DELETE FROM verdicts WHERE pull = ?", (row["pull"],))
            if not kept:
                return False
            db.execute(
                "INSERT OR REPLACE INTO lists (repo, listed_at) VALUES (?, ?)",
                (folded, stamp(started - CURSOR_OVERLAP)),
            )
            # D-211: the listing itself, in the same transaction, so it is never kept apart from its listed_at
            answer = (listing_key(repo), stamp(started), listing_record(listing))
            db.execute("INSERT OR REPLACE INTO answers (key, read_at, answer) VALUES (?, ?, ?)", answer)
            self._fold(db, folded, started - MARK_KEPT)
        return True

    def kept_listing(self, repo: str) -> tuple[Listing, dt.datetime] | None:
        """D-211: the repo's listing as last listed, and when, at any age: the one kept in the
        `answers` table, not decoded again while the table holds the record this cache saw; in a cache
        that can't write, its own list read until a write or a newer list read is kept (S-171-45); None
        when there is none. A kept one sets the repo's default head as its list read gave it (S-159-13)"""
        folded = repo.casefold()
        held = self._listings.get(folded)
        db = self._opened.db
        if db is None:
            return None if held is None else held[:2]
        row = db.execute("SELECT read_at, answer FROM answers WHERE key = ?", (listing_key(repo),)).fetchone()
        at = None if row is None else moment(row["read_at"], "a kept listing's read_at")
        if held is not None:
            if held[2] is None:
                newest = db.execute("SELECT MAX(at) FROM forgotten WHERE repo = ?", (folded,)).fetchone()[0]
                current = (at is None or at <= held[1]) and (newest is None or moment(newest, "tombstone") <= held[1])
            else:
                current = row is not None and str(row["answer"]) == held[2] and at == held[1]
            if current:
                return held[:2]
            del self._listings[folded]
        if row is None or at is None:
            return None
        listing = listing_of(str(row["answer"]))
        self._listings[folded] = (listing, at, str(row["answer"]))
        self._heads[folded] = listing.default
        return listing, at

    def listing(self, repo: str, max_age: dt.timedelta) -> Listing:
        """D-211, S-161-34: the repo's listing no older than max_age: the kept one while it is,
        `model.AS_IS` taking it at any age; else, and always for max_age 0, the list read
        (`refresh`). With no listing kept the list read runs once, never a guess at the open set"""
        if max_age < dt.timedelta(0):
            raise ShipmillError(f"a listing's max_age is 0 or more, got {max_age}")
        kept = None if max_age == dt.timedelta(0) else self.kept_listing(repo)
        if kept is not None and (max_age == AS_IS or self._clock() - kept[1] <= max_age):
            return kept[0]
        return self.refresh(repo)

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> dict[ItemRef, Known | Unread]:
        """S-158-5, S-158-28: each ref's facts no older than max_age: a repo whose listed_at is
        older than list_age, max_age unless given (S-161-15), is list-read first, one list read
        per repo; a row read longer ago than max_age, or none, is read from GitHub and written, all of
        them in one batched read (#3095);
        max_age 0 reads every ref again. D-211: list_age `model.AS_IS` lists no repo, and max_age
        `model.AS_IS` serves a row of any age, so only a ref with no row is read. S-158-17: a
        repo whose list read fails gives each of its
        refs as `Unread`, with why, and the other repos' refs are read as before. S-171-45: a ref a
        write lands on before this returns is taken again, READ_TRIES times in all, then `Unread`"""
        if max_age < dt.timedelta(0):
            raise ShipmillError(f"an item cache read's max_age is 0 or more, got {max_age}")
        listing_age = max_age if list_age is None else list_age
        if listing_age < dt.timedelta(0):
            raise ShipmillError(f"an item cache read's list_age is 0 or more, got {listing_age}")
        start = self._clock()
        writes = self._opened.mode is Mode.WRITE
        found: dict[ItemRef, Known | Unread] = {}
        if max_age == dt.timedelta(0) and writes:
            self._drop(refs, fresh=True)  # a keyed verdict stays: fresh facts only match it or not
        elif writes and listing_age != AS_IS:
            for repo in dict.fromkeys(r.repo.casefold() for r in refs):
                listed = self.listed_at(repo)
                if listed is not None and start - listed <= listing_age:
                    continue
                try:
                    self.refresh(next(r.repo for r in refs if r.repo.casefold() == repo))
                except ShipmillError as error:
                    why = f"the list read of {repo} failed: {' '.join(str(error).split())}"
                    found |= {r: Unread(r, why) for r in refs if r.repo.casefold() == repo}
        todo = [ref for ref in dict.fromkeys(refs) if ref not in found]
        for _ in range(READ_TRIES):
            began = self._clock()
            taken = self._rows(todo, max_age, start) if max_age > dt.timedelta(0) else {}
            missing = [ref for ref in todo if ref not in taken]
            read_at = self._clock()
            found |= taken | (self._github(missing, read_at) if missing else {})
            todo = self._written_on({ref: began if ref in taken else read_at for ref in todo})
            if not todo:
                break
        found |= {ref: Unread(ref, f"{ref} was written on during each of {READ_TRIES} reads of it") for ref in todo}
        return {ref: found[ref] for ref in dict.fromkeys(refs)}

    def _rows(self, refs: Iterable[ItemRef], max_age: dt.timedelta, start: dt.datetime) -> dict[ItemRef, Known]:
        """The rows of refs this cache's login extracted, read no longer than max_age before start"""
        rows = ((ref, self._row(ref, own=True)) for ref in refs)
        return {ref: row for ref, row in rows if row is not None and start - row.read_at <= max_age}

    def _github(self, refs: Sequence[ItemRef], read_at: dt.datetime) -> dict[ItemRef, Known | Unread]:
        """refs read from GitHub together (#3095) at read_at, and written; the stored row where it is
        newer than what GitHub answered (S-171-45)"""
        read = self._reads.items(refs)
        found: dict[ItemRef, Known | Unread] = {}
        for ref in refs:
            facts = read.get(ref)
            if facts is None:
                found[ref] = Unread(ref, f"{ref}: the read gave no facts for it")
            elif isinstance(facts, Unread):
                found[ref] = facts
            else:
                found[ref] = Known(facts, read_at)
                if self._opened.mode is Mode.WRITE and not self.write(facts, read_at):
                    row = self._row(ref, own=True)
                    if row is not None and older(facts.updated_at, row.facts.updated_at):
                        found[ref] = row
        return found

    def _written_on(self, since: Mapping[ItemRef, dt.datetime]) -> list[ItemRef]:
        """The refs a write left a tombstone of since each was read. One later than this clock is no
        write during the read: the clocks disagree, and reading again wouldn't help"""
        db, until = self._opened.db, self._clock()
        if db is None:
            return []
        return [ref for ref, at in since.items() if self._marked(db, ref, at) and not self._marked(db, ref, until)]


def read_listing(
    folder: Path,
    repo: str,
    login: str | None,
    read: Callable[[], Listing],
    clock: Callable[[], dt.datetime],
    mounts: Callable[[], str],
) -> ListingRead:
    """A real gate tick's list read of repo, made through the item cache at freshness 0 (S-4): one call of
    read, begun at clock's time, and what it gave kept in the cache of the gate's state folder. The tick
    gets its own listing back. `Cache.listing` with max_age 0 would do for a reader that wants the newest:
    it answers a newer listing another process kept meanwhile (S-171-45), which here would let a tick
    decide on a read it didn't make. A read that fails raises; a cache that fails is said in `unkept`"""
    began = clock()
    listing = read()
    return ListingRead(listing, _keep_listing(folder, repo, login, listing, began, mounts))


def recorded_waits(folder: Path, repo: str, login: str | None, *, dry_run: bool = False) -> dict[int, RecordedWaits]:
    """D-242: `Cache.recorded` of the gate's state folder for a tick's list read, opened to read alone, and on a
    dry run with no file made beside it. None there, or one that doesn't open, records none: the tick's keep says why
    (`_keep_listing`), and the sweep's full read still finds each wait"""
    path = folder / NAME
    if not path.exists():
        return {}
    try:
        with closing(connected(path, read_only=True, traceless=dry_run)) as db:
            if schema_of(db) != str(SCHEMA):
                return {}
            return recorded(db, repo, {"login": login_key(login), "extraction": EXTRACTION})
    except ShipmillError:
        return {}


@dataclass(frozen=True, slots=True)
class KeptFacts:
    """`kept_facts`' answer: the facts the cache keeps for each ref it has a row of, and why it couldn't be read"""

    facts: Mapping[ItemRef, ItemFacts]
    error: str | None = None


def kept_facts(folder: Path, refs: Sequence[ItemRef], mounts: str) -> KeptFacts:
    """#3943: the facts the cache in folder keeps for each of refs, whatever their age or the login that extracted
    them, with no GitHub read (D-211); a ref with no row is left out. No cache there reads nothing and makes no
    file; one that can't be opened or read is the answer's error"""
    if not refs or not (folder / NAME).is_file():
        return KeptFacts({})
    try:
        cache = Cache(folder, NoReads(), listed_mounts=mounts)
    except ShipmillError as error:
        return KeptFacts({}, " ".join(str(error).split()))
    try:
        found = {}
        for ref in refs:
            known = cache.known(ref)
            if known is not None:
                found[ref] = known.facts
        return KeptFacts(found)
    except ShipmillError as error:
        return KeptFacts({}, " ".join(str(error).split()))
    finally:
        cache.close()


def _keep_listing(
    folder: Path,
    repo: str,
    login: str | None,
    listing: Listing,
    started: dt.datetime,
    mounts: Callable[[], str],
) -> str | None:
    """S-158-38 (D-217): keep a real gate tick's list read of repo, begun at started, as its listing
    in the cache of the gate's state folder, opened with login, the bot login the tick's reads use,
    through `Cache.keep`, with no GitHub call. None once the keep ran (the cache itself leaves the
    listing out after a newer tombstone); else why it kept nothing, which fails no tick"""
    try:
        cache = Cache(folder, NoReads(), listed_mounts=mounts(), login=lambda: login)
    except (OSError, ShipmillError) as error:
        return f"the item cache kept no listing: {' '.join(str(error).split())}"
    try:
        if cache.mode is not Mode.WRITE:
            return f"the item cache kept no listing: {cache.why}"
        cache.keep(repo, listing, started, login)
    except (OSError, ShipmillError) as error:
        return f"the item cache kept no listing: {' '.join(str(error).split())}"
    finally:
        cache.close()
    return None


class NoReads:
    """Reads for a cache a writer opens only to write what it read itself: it reads nothing"""

    def listing(self, repo: str, recorded: Mapping[int, RecordedWaits]) -> Listing:
        raise ShipmillError(f"this item cache only writes: it lists no repo ({repo})")

    def items(self, refs: Sequence[ItemRef]) -> dict[ItemRef, ItemFacts | Unread]:
        return {ref: Unread(ref, f"this item cache only writes: it reads no item ({ref})") for ref in refs}


def _unwritten(why: object, stale: Sequence[ItemRef]) -> str:
    """Why `record` wrote nothing more, on one line, with the items whose rows it was to drop and didn't"""
    said = " ".join(str(why).split())
    if not stale:
        return said
    return f"{said}; not dropped, so a row an earlier read left may be stale: {', '.join(map(str, stale))}"


def record(
    folder: Path,
    facts: Iterable[ItemFacts],
    read_at: dt.datetime,
    refused: Iterable[ItemRef] = (),
    *,
    login: str | None,
    mounts: str,
) -> str | None:
    """Spec 158: a reader's full reads written to the cache in folder, each in its own short
    transaction, a write the cache refuses (S-158-29) left out, and the rows of the items whose
    facts the read refused dropped, so none is served stale (#2915); why it couldn't write, or None:
    a damaged or locked cache costs its caller nothing but the write (#3815), and the reason names
    the refused items whose rows it couldn't drop.
    login is the --bot-login the facts were extracted with, which each row records (S-158-31)"""
    stale = list(refused)
    try:
        cache = Cache(folder, NoReads(), listed_mounts=mounts, login=lambda: login)
    except (OSError, ShipmillError) as error:
        return _unwritten(error, stale)
    try:
        if cache.mode is not Mode.WRITE:
            return _unwritten(cache.why, stale)
        if stale:
            cache.forget(stale)
            stale = []
        for found in facts:
            cache.write(found, read_at)
        return None
    except (OSError, ShipmillError) as error:
        return _unwritten(error, stale)
    finally:
        cache.close()


@contextmanager
def verdict_store(folder: Path, mounts: str) -> Iterator[VerdictStore | None]:
    """Spec 159, section 4: the cache in folder as a writer's `model.VerdictStore`, closed after;
    None when it can't be opened for writing (S-158-12), and the writer then records nothing"""
    try:
        cache = Cache(folder, NoReads(), listed_mounts=mounts)
    except ShipmillError, OSError:
        yield None
        return
    try:
        yield cache if cache.mode is Mode.WRITE else None
    finally:
        cache.close()
