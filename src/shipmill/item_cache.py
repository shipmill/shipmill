"""Spec 158: the item cache, `model.ItemSource` over SQLite (an Adapter, `docs/domain-inventory.md`).

`items-v<N>.db` sits in the gate's state folder, `<git common dir>/shipmill`, which every worktree
of a clone shares. It holds GitHub's facts per item (`model.ItemFacts`) and nothing derived: a
reader derives state, holder and chain on read with `model.derive`. GitHub stays the source:
deleting the file loses nothing a read can't rebuild (N-2).

A signal that a row may be stale deletes it, and a missing row is read: the list read deletes the
rows whose `updatedAt`, head or check rollup moved, the rows of items that left the open set, and
the rows of issues whose blocker closed since the last list read, leaving a tombstone for each; an
operation's `forget` deletes the rows it wrote on, leaving a tombstone too. A row read longer than
`max_age` ago is missing. D-211: the list read's listing is kept too, in the `answers` table, so
`items show` answers from the cache as it is (`model.AS_IS`) with no list read.

Only this module reads or writes a row: its codec turns a `model.ItemFacts` into an `items` row and
its `links` rows and back, parsing every column with its type's own parser. No class of it is
imported by another module; the CLI's entry point builds a `Cache` and hands it on as a
`model.ItemSource`.
"""

import dataclasses
import datetime as dt
import json
import os
import re
import sqlite3
import subprocess
import typing
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, fields
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from shipmill import item_facts, item_list, marker_text, model, readings, verdict_row
from shipmill.errors import ReleaseError
from shipmill.label_registry import TEXT_WAIT
from shipmill.model import ItemFacts, ItemRef, Kind, Known, LinkKind, StoredVerdict, Unread, VerdictKey

# S-158-4: raised by any change to model.ItemFacts', model.Remark's or model.GoalFacts' fields, or a table's columns;
# 23 adds spec 159's verdicts table (S-159-7); 24 the item's comment count in its facts (#3041); 25 the
# login and extraction version an items row's facts were extracted with (#3098, S-158-31)
SCHEMA = 25
# S-158-31: the version of how a read's facts are extracted (the triage read's issue_facts and
# pull_facts, the markers they keep), raised by a change to it SCHEMA's fingerprint can't see; a
# row of another version is read again, the file kept for the version that wrote it; 2 pages an
# issue's blockedBy and subIssues past 50 and counts its children from totalCount (#3173)
EXTRACTION = 2
NAME = f"items-v{SCHEMA}.db"
FILE = re.compile(r"items-v(?P<schema>[1-9]\d*)\.db")
BUSY_MS = 5000  # S-158-1: a writer waits this long for another's lock
KEEP_OLD = dt.timedelta(days=7)  # S-158-10: another schema's file not written for this long is deleted
LISTING_VERSION = 1  # D-211: the shape of a kept listing's record, part of its key
CURSOR_OVERLAP = dt.timedelta(minutes=5)  # walk.CURSOR_OVERLAP: an update GitHub indexed late is listed again
# S-158-13: file systems WAL's locks don't hold on, by the type `mount` or /proc/mounts names
NETWORK = frozenset({"nfs", "nfs4", "smbfs", "cifs", "smb3", "afpfs", "webdav", "fuse.sshfs", "9p"})
# S-158-13: folders a sync client keeps (iCloud Drive, a File Provider, Dropbox, OneDrive)
SYNCED = re.compile(r"/(?:Library/Mobile Documents|Library/CloudStorage|Dropbox|OneDrive)(?:/|$)")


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

    def listing(self, repo: str) -> item_list.Listing: ...

    def items(self, refs: Sequence[ItemRef]) -> Mapping[ItemRef, ItemFacts | Unread]: ...


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def state_folder(cwd: Path) -> Path | None:
    """The gate's state folder of the clone cwd is in, `<git common dir>/shipmill`; None outside a
    git checkout, where there is no cache to write"""
    proc = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    return Path(proc.stdout.strip()) / "shipmill" if proc.returncode == 0 and proc.stdout.strip() else None


def mount_type(path: Path, mounts: str) -> str | None:
    """The file system type of the mount path sits on, from `mount`'s lines (`dev on /x (apfs,
    local)`) or /proc/mounts' (`dev /x ext4 rw`): the longest mount point that holds it"""
    best: tuple[int, str] | None = None
    target = str(path.resolve())
    for line in mounts.splitlines():
        darwin = re.fullmatch(r".+? on (?P<point>/.*?) \((?P<type>[^,)]+)[,)].*", line)
        linux = re.fullmatch(r"\S+ (?P<point>/\S*) (?P<type>\S+) .*", line)
        found = darwin or linux
        if found is None:
            continue
        point = found["point"].replace("\\040", " ")
        inside = target == point or target.startswith(point.rstrip("/") + "/")
        if inside and (best is None or len(point) > best[0]):
            best = (len(point), found["type"])
    return None if best is None else best[1]


MOUNT = "/sbin/mount"  # by its path: macOS and the BSDs keep it in /sbin, which a launchd PATH may lack


def mounts() -> str:
    """The host's mounts: /proc/mounts on Linux, `/sbin/mount`'s lines elsewhere, whatever PATH holds"""
    proc_mounts = Path("/proc/mounts")
    if proc_mounts.exists():
        return proc_mounts.read_text(encoding="utf-8")
    return subprocess.run([MOUNT], capture_output=True, text=True, check=True).stdout


def synced(path: Path, listed: str | None = None) -> str | None:
    """S-158-13: why WAL's locks don't hold where path sits (a network file system, or a folder a
    sync client keeps); None on a local disk. listed stands in for the host's mounts"""
    resolved = str(path.resolve())
    if SYNCED.search(resolved) is not None:
        return f"{resolved} is in a synced folder"
    kind = mount_type(path, mounts() if listed is None else listed)
    if kind is not None and kind.lower() in NETWORK:
        return f"{resolved} is on a network file system ({kind})"
    return None


# The codec: one items row and its links rows per model.ItemFacts, and back. Every column is
# written from its model type and parsed back by that type's own parser, refusing what it refuses


def stamp(at: dt.datetime) -> str:
    """A time as a column holds it, ISO in UTC; a time without a zone is refused"""
    if at.utcoffset() is None:
        raise ReleaseError(f"the item cache writes times with a zone, got {at.isoformat()}")
    return at.astimezone(dt.UTC).isoformat()


def moment(text: object, what: str) -> dt.datetime:
    if not isinstance(text, str):
        raise ReleaseError(f"the item cache's {what} is no time: {text!r}")
    found = dt.datetime.fromisoformat(text)
    if found.utcoffset() != dt.timedelta(0):
        raise ReleaseError(f"the item cache's {what} is no time in UTC: {text!r}")
    return found


def key(ref: ItemRef) -> str:
    """A row's key: its ItemRef's one string form, the repo folded as ItemRef compares it"""
    return f"{ref.key[0]}#{ref.key[1]}"


def login_key(login: str | None) -> str | None:
    """S-158-31: the --bot-login an items row records its facts were extracted with, as compared:
    folded, since GitHub logins ignore case (triage.same_login), and its `[bot]` suffix kept as
    given, since that suffix alone tells the App's login from a person's (readings.app_of) and the
    two extract differently; None, or an empty login, is none"""
    return login.casefold() if login else None


def relations(facts: ItemFacts) -> list[tuple[LinkKind, ItemRef]]:
    """S-158-25: an item's links, from its relation fields alone, in their order"""
    found = [(LinkKind.WAITS_ON, r) for r in facts.waits_on]
    found += [] if facts.parent is None else [(LinkKind.PARENT, facts.parent)]
    found += [(LinkKind.CHILD, r) for r in facts.children]
    found += [(LinkKind.CLOSES, r) for r in facts.closes]
    return found


def author_record(author: model.Author) -> list[object]:
    return [author.login, author.association.value, author.bot]


def author_of(record: object) -> model.Author:
    if not isinstance(record, list) or len(record) != 3:
        raise ReleaseError(f"the item cache holds an author that is no [login, association, bot]: {record!r}")
    login, association, bot = record
    return model.Author(login, model.Association(association), bool_of(bot, "bot"))


def pull_record(pull: model.LinkedPull) -> dict[str, object]:
    return {
        "number": pull.number,
        "state": pull.state.value,
        "link": None if pull.link is None else pull.link.value,
        "spec": pull.spec,
        "author": None if pull.author is None else author_record(pull.author),
        "draft": pull.draft,
        "labels": list(pull.labels.names),
        "merged_at": pull.merged_at,
        "closed_at": pull.closed_at,
    }


def pull_of(record: object) -> model.LinkedPull:
    if not isinstance(record, dict):
        raise ReleaseError(f"the item cache holds a linked pull request that is no record: {record!r}")
    link, author = record["link"], record["author"]
    return model.LinkedPull(
        record["number"],
        model.PullState(record["state"]),
        None if link is None else model.PullLink(link),
        bool_of(record["spec"], "spec"),
        None if author is None else author_of(author),
        bool_of(record["draft"], "draft"),
        model.Labels.of(model.LabelName(n) for n in record["labels"]),
        record["merged_at"],
        record["closed_at"],
    )


def close_record(close: model.CloseEvent) -> dict[str, object]:
    return {
        "at": None if close.at is None else stamp(close.at),
        "actor": close.actor,
        "pull": close.pull,
        "commit": close.commit,
    }


def close_of(record: object) -> model.CloseEvent | None:
    if record is None:
        return None
    if not isinstance(record, dict) or set(record) != {"at", "actor", "pull", "commit"}:
        raise ReleaseError(f"the item cache holds a close that is no record: {record!r}")
    at = None if record["at"] is None else moment(record["at"], "close time")
    return model.CloseEvent(at, record["actor"], record["pull"], record["commit"])


def bool_of(value: object, what: str) -> bool:
    if not isinstance(value, bool):
        raise ReleaseError(f"the item cache's {what} is no true or false: {value!r}")
    return value


# Spec 160 part 3: a body's or comment's place among its item's texts rows; the body's is 0, a
# comment's its place among the comments counted from 1, so the rows read back in order
BODY_SEQ = 0
MALFORMED = "malformed"  # a marks row's kind for a malformed line, which no marker kind is named


@dataclass(frozen=True, slots=True)
class Text:
    """Spec 160 part 3: one texts row with its marks rows: a comment's databaseId (None for the
    body, or where the read gave none), its native facts, whether it is shipmill's own, and its
    markers and malformed lines"""

    id: int | None
    author: model.Author
    at: dt.datetime
    edited: dt.datetime | None
    own: bool
    marks: tuple[model.Marker, ...]
    malformed: tuple[model.Malformed, ...]

    @property
    def body(self) -> model.TextFacts:
        return model.TextFacts(
            model.CommentRef(None), self.author, self.at, self.edited, self.own, self.marks, self.malformed
        )

    @property
    def remark(self) -> model.Remark:
        return model.Remark(self.author, self.at, self.own, self.id, self.edited, self.marks, self.malformed)


@dataclass(frozen=True, slots=True)
class Encoded:
    """Spec 158, spec 160 part 3: an item's rows: its items row (flat columns for what readers
    select on, and `facts`, the rest), its links rows (src, dst, kind, its place among its kind,
    dst as read), its texts rows (one per body and comment, their native facts) and its marks rows
    (one per marker and malformed line, its keys as its line spells them)"""

    row: dict[str, object]
    links: list[tuple[str, str, str, int, str]]
    texts: list[tuple[object, ...]]
    marks: list[tuple[object, ...]]


def text_rows(facts: ItemFacts) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
    """S-160-19: an item's body and comments as texts rows, and their markers and malformed lines
    as marks rows; a marker's keys are a JSON object of its line's spellings (marker_text.spelled),
    typed again on read through model.MARKS, so a new kind or key raises no schema (S-160-20)"""
    item = key(facts.ref)
    texts: list[tuple[object, ...]] = []
    marks: list[tuple[object, ...]] = []
    places: list[tuple[int, Text]] = []
    if facts.body is not None:
        b = facts.body
        places.append((BODY_SEQ, Text(None, b.author, b.at, b.edited, b.own, b.marks, b.malformed)))
    for n, c in enumerate(facts.comments, start=1):
        places.append((n, Text(c.id, c.author, c.at, c.edited, c.agent, c.marks, c.malformed)))
    for seq, text in places:
        name = model.BODY if seq == BODY_SEQ else None if text.id is None else str(text.id)
        author = text.author
        at = stamp(text.at)
        texts.append(
            (
                item,
                seq,
                name,
                author.login,
                author.association.value,
                int(author.bot),
                at,
                None if text.edited is None else stamp(text.edited),
                int(text.own),
            )
        )
        for mark in text.marks:
            if mark.spot is None:
                raise ReleaseError(f"{facts.ref}: a marker the cache stores was parsed from its text")
            keys = json.dumps(marker_text.spelled(mark))  # in its line's order, as Marker.unknown keeps it
            marks.append((item, seq, mark.spot.line, mark.kind, keys, author.login, at, int(mark.spot.head)))
        for bad in text.malformed:
            marks.append((item, seq, bad.line, MALFORMED, json.dumps({"why": bad.why}), author.login, at, 0))
    return texts, marks


def texts_of(
    item: str, repo: str, texts: Sequence[Mapping[str, Any]], marks: Sequence[Mapping[str, Any]]
) -> dict[int, Text]:
    """S-160-19: an item's texts rows and marks rows back into each text's facts, by its place"""
    found: dict[int, Text] = {}
    by_text: dict[int, list[Mapping[str, Any]]] = {}
    for mark in marks:
        if mark["item"] != item:
            raise ReleaseError(f"the item cache's marks row of {mark['item']} was read for {item}")
        by_text.setdefault(int(mark["seq"]), []).append(mark)
    for row in texts:
        if row["item"] != item:
            raise ReleaseError(f"the item cache's texts row of {row['item']} was read for {item}")
        seq = int(row["seq"])
        name = row["text"]
        body = seq == BODY_SEQ
        if body != (name == model.BODY):
            raise ReleaseError(f"the item cache's texts row {item} {seq} names {name!r}")
        comment = None if body or name is None else model.CommentRef.parse(str(name)).id
        author = model.Author(
            row["login"],
            model.Association(row["association"]),
            bool_of(bool(row["bot"]) if row["bot"] in (0, 1) else row["bot"], "bot"),
        )
        at = moment(row["at"], "text time")
        edited = None if row["edited"] is None else moment(row["edited"], "text edited time")
        own = bool_of(bool(row["shipmill"]) if row["shipmill"] in (0, 1) else row["shipmill"], "shipmill")
        markers: list[model.Marker] = []
        malformed: list[model.Malformed] = []
        for mark in sorted(by_text.pop(seq, []), key=lambda m: int(m["line"])):
            keys = json.loads(mark["keys"])
            if not isinstance(keys, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in keys.items()
            ):
                raise ReleaseError(f"the item cache's marks row {item} {seq} {mark['line']} holds keys {keys!r}")
            if mark["kind"] == MALFORMED:
                malformed.append(model.Malformed(int(mark["line"]), keys["why"]))
                continue
            spot = model.MarkSpot(int(mark["line"]), bool(mark["head"]), author, at)
            markers.append(marker_text.typed(str(mark["kind"]), keys, repo, spot))
        found[seq] = Text(comment, author, at, edited, own, tuple(markers), tuple(malformed))
    if by_text:
        raise ReleaseError(f"the item cache holds marks rows of {item} with no text: {sorted(by_text)}")
    return found


def encode(facts: ItemFacts, read_at: dt.datetime) -> Encoded:
    """Spec 158: an item's facts as its rows (Encoded)"""
    pull = facts.pull
    rest = {
        "ref": str(facts.ref),
        "labels": list(facts.labels.names),
        "author": None if facts.author is None else author_record(facts.author),
        "closed_as": None if facts.closed_as is None else facts.closed_as.value,
        "close": None if facts.close is None else close_record(facts.close),
        "child_count": facts.child_count,
        "comment_count": len(facts.comments),  # #3041: checked against its texts rows when read back
        "blocked_by": [str(r) for r in facts.blocked_by],
        "pulls": [pull_record(p) for p in facts.pulls],
        "assignees": list(facts.assignees),
        "milestone": facts.milestone,
        "pull": None
        if pull is None
        else {
            "head": pull.head,
            "base": pull.base,
            "draft": pull.draft,
            "merge": pull.merge.value,
            "rollup": None if pull.rollup is None else pull.rollup.value,
            "fork": pull.fork,
        },
    }
    row: dict[str, object] = {
        "key": key(facts.ref),
        "repo": facts.ref.repo.casefold(),
        "kind": facts.kind.value,
        "open": int(facts.open),
        "title": facts.title,
        "updated_at": facts.updated_at,
        "closed_at": facts.closed_at,
        "project": None if facts.project is None else str(facts.project),
        "read_at": stamp(read_at),
        "facts": json.dumps(rest, sort_keys=True),
    }
    seen: dict[LinkKind, int] = {}
    links = []
    for kind, ref in relations(facts):
        seen[kind] = seen.get(kind, -1) + 1
        links.append((key(facts.ref), key(ref), kind.value, seen[kind], str(ref)))
    texts, marks = text_rows(facts)
    return Encoded(row, links, texts, marks)


def decode(
    row: Mapping[str, Any],
    links: Sequence[Mapping[str, Any]],
    texts: Sequence[Mapping[str, Any]] = (),
    marks: Sequence[Mapping[str, Any]] = (),
) -> Known:
    """Spec 158: an items row and its links, texts and marks rows back into the same facts, every
    column parsed by its type's parser: a value the type refuses is refused, as a ReleaseError
    naming the row"""
    try:
        return parsed(row, links, texts, marks)
    except (ValueError, KeyError, TypeError) as error:
        raise ReleaseError(f"the item cache's row {row.get('key')} doesn't parse: {error!r}") from error


def parsed(
    row: Mapping[str, Any],
    links: Sequence[Mapping[str, Any]],
    texts: Sequence[Mapping[str, Any]],
    marks: Sequence[Mapping[str, Any]],
) -> Known:
    rest = json.loads(row["facts"])
    ref = ItemRef.parse(rest["ref"])
    if key(ref) != row["key"]:
        raise ReleaseError(f"the item cache's row {row['key']} holds the facts of {ref}")
    by_kind: dict[LinkKind, list[tuple[int, ItemRef]]] = {k: [] for k in LinkKind}
    for link in links:
        target = ItemRef.parse(link["dst_ref"])
        if key(target) != link["dst"]:
            raise ReleaseError(f"the item cache's link to {link['dst']} names {target}")
        by_kind[LinkKind(link["kind"])].append((int(link["seq"]), target))
    ordered = {k: tuple(r for _, r in sorted(v, key=lambda p: p[0])) for k, v in by_kind.items()}
    if len(ordered[LinkKind.PARENT]) > 1:
        raise ReleaseError(f"the item cache holds two parents of {ref}")
    pull = rest["pull"]
    author = rest["author"]
    read = texts_of(row["key"], ref.repo, texts, marks)
    places = sorted(set(read) - {BODY_SEQ})
    if places != list(range(1, len(places) + 1)):
        raise ReleaseError(
            f"the item cache's row {row['key']} holds texts rows {sorted(read)}, its comments out of order"
        )
    comments = tuple(read[n].remark for n in places)
    if len(comments) != rest["comment_count"]:
        raise ReleaseError(
            f"the item cache's row {row['key']} holds {len(comments)} comments' texts rows,"
            f" its facts say {rest['comment_count']}"
        )
    body = read.get(BODY_SEQ)
    facts = ItemFacts(
        ref,
        model.Kind(row["kind"]),
        open=bool_of(bool(row["open"]) if row["open"] in (0, 1) else row["open"], "open"),
        title=row["title"],
        updated_at=row["updated_at"],
        closed_at=row["closed_at"],
        project=None if row["project"] is None else ItemRef.parse(row["project"]),
        waits_on=ordered[LinkKind.WAITS_ON],
        parent=ordered[LinkKind.PARENT][0] if ordered[LinkKind.PARENT] else None,
        children=ordered[LinkKind.CHILD],
        closes=ordered[LinkKind.CLOSES],
        labels=model.Labels.of(model.LabelName(n) for n in rest["labels"]),
        author=None if author is None else author_of(author),
        comments=comments,
        pull=None
        if pull is None
        else model.PullFacts(
            pull["head"],
            pull["base"],
            bool_of(pull["draft"], "draft"),
            model.MergeState(pull["merge"]),
            None if pull["rollup"] is None else model.Rollup(pull["rollup"]),
            bool_of(pull["fork"], "fork"),
        ),
        blocked_by=tuple(ItemRef.parse(r) for r in rest["blocked_by"]),
        pulls=tuple(pull_of(p) for p in rest["pulls"]),
        assignees=tuple(rest["assignees"]),
        milestone=rest["milestone"],
        closed_as=None if rest["closed_as"] is None else model.Closed(rest["closed_as"]),
        close=close_of(rest["close"]),
        child_count=rest["child_count"],
        body=None if body is None else body.body,
    )
    return Known(facts, moment(row["read_at"], "read_at"))


def fingerprint() -> list[str]:
    """S-158-4: the shape a row's facts take, each record's fields and their types, nested, and
    every table's columns: a test pins it to SCHEMA, so a change fails until SCHEMA is raised"""
    found: list[str] = [f"table: {table}" for table in TABLES]
    # S-161 section 8: a goal row's facts too; S-159-7: a verdicts row's key and verdict
    todo: list[type] = [ItemFacts, model.GoalFacts, VerdictKey, StoredVerdict]
    seen: set[type] = set()
    while todo:
        record = todo.pop(0)
        if record in seen:
            continue
        seen.add(record)
        hints = typing.get_type_hints(record)  # resolved, so a forward reference prints as its type
        for f in fields(record):
            # without the module's prefix, which Python versions print for an alias or not, nor the
            # domain module a type moved into from model (spec 166), so a move changes no shape
            shown = re.sub(r"shipmill\.(?:model|domain\.\w+)\.", "", str(hints[f.name]))
            found.append(f"{record.__name__}.{f.name}: {shown}")
            for name in re.findall(r"[A-Z]\w+", str(hints[f.name])):
                nested = getattr(model, name, None)
                if isinstance(nested, type) and hasattr(nested, "__dataclass_fields__"):
                    todo.append(nested)
                elif isinstance(nested, type) and issubclass(nested, StrEnum):
                    found.append(f"{name}: {sorted(v.value for v in nested)}")
    return sorted(set(found))


TABLES = (
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS items (key TEXT PRIMARY KEY, repo TEXT NOT NULL, kind TEXT NOT NULL,"
    " open INTEGER NOT NULL, title TEXT, updated_at TEXT, closed_at TEXT, project TEXT,"
    " read_at TEXT NOT NULL, facts TEXT NOT NULL, login TEXT, extraction INTEGER NOT NULL)",
    "CREATE INDEX IF NOT EXISTS items_repo ON items (repo, open)",
    "CREATE TABLE IF NOT EXISTS links (src TEXT NOT NULL, dst TEXT NOT NULL, kind TEXT NOT NULL,"
    " seq INTEGER NOT NULL, dst_ref TEXT NOT NULL, PRIMARY KEY (src, kind, seq))",
    "CREATE INDEX IF NOT EXISTS links_src ON links (src, kind)",
    "CREATE INDEX IF NOT EXISTS links_dst ON links (dst, kind)",
    "CREATE TABLE IF NOT EXISTS lists (repo TEXT PRIMARY KEY, listed_at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS forgotten (key TEXT PRIMARY KEY, repo TEXT NOT NULL, at TEXT NOT NULL)",
    # #2939: GitHub's answers to the triage rules' repo reads (tags, compares, decided pull requests,
    # the direction), keyed by the query or command, as read; no item's facts
    "CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, read_at TEXT NOT NULL, answer TEXT NOT NULL)",
    # Spec 160 part 3 (S-160-19): an item's body and comments, their native facts and never their
    # text, and their markers, typed on read through model.MARKS; seq orders an item's texts (the
    # body 0, its comments from 1), and text is a comment's databaseId or body
    "CREATE TABLE IF NOT EXISTS texts (item TEXT NOT NULL, seq INTEGER NOT NULL, text TEXT, login TEXT NOT NULL,"
    " association TEXT NOT NULL, bot INTEGER NOT NULL, at TEXT NOT NULL, edited TEXT, shipmill INTEGER NOT NULL,"
    " PRIMARY KEY (item, seq))",
    "CREATE TABLE IF NOT EXISTS marks (item TEXT NOT NULL, seq INTEGER NOT NULL, line INTEGER NOT NULL,"
    " kind TEXT NOT NULL, keys TEXT NOT NULL, author TEXT NOT NULL, at TEXT NOT NULL, head INTEGER NOT NULL,"
    " PRIMARY KEY (item, seq, line))",
    "CREATE INDEX IF NOT EXISTS marks_kind ON marks (kind)",
    # S-161 section 8: a goal of the direction, one row each, its model.GoalFacts as read from the
    # default branch; and the blob SHA of each direction file the repo's goal rows were read from
    "CREATE TABLE IF NOT EXISTS goals (key TEXT PRIMARY KEY, repo TEXT NOT NULL, read_at TEXT NOT NULL,"
    " facts TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS goals_repo ON goals (repo)",
    "CREATE TABLE IF NOT EXISTS direction (repo TEXT NOT NULL, path TEXT NOT NULL, sha TEXT NOT NULL,"
    " read_at TEXT NOT NULL, PRIMARY KEY (repo, path))",
    # Spec 159: pr_gate.py's verdicts, one row per pull request apart from items, its columns
    # verdict_row's alone (S-159-7, S-159-16)
    verdict_row.TABLE,
)


# S-158-14: `items show`'s drill, one recursive query over links: down the links that keep an item
# open (waits_on, child, closes) to a depth bound, through open items alone (a closed item keeps
# nothing open), then one level up (its parent, and what waits on it). S-158-31: only the links of
# rows extracted with the reader's login and extraction version (own) are followed
DRILL = (
    "WITH RECURSIVE own(key, open, facts) AS ("
    " SELECT key, open, facts FROM items WHERE login IS :login AND extraction = :extraction"
    "), down(key, ref, depth) AS ("
    " SELECT :root, NULL, 0"
    " UNION"
    " SELECT l.dst, l.dst_ref, d.depth + 1 FROM down d"
    " JOIN own i ON i.key = d.key AND i.open = 1 JOIN links l ON l.src = d.key"
    f" WHERE l.kind IN ('{LinkKind.WAITS_ON}', '{LinkKind.CHILD}', '{LinkKind.CLOSES}') AND d.depth < :depth"
    ")"
    " SELECT ref, MIN(depth) AS depth FROM ("
    " SELECT ref, depth FROM down WHERE ref IS NOT NULL"
    " UNION ALL SELECT l.dst_ref, 1 FROM links l JOIN own o ON o.key = l.src"
    f" WHERE l.src = :root AND l.kind = '{LinkKind.PARENT}'"
    " UNION ALL SELECT json_extract(i.facts, '$.ref'), 1 FROM links l JOIN own i ON i.key = l.src"
    f" WHERE l.dst = :root AND l.kind = '{LinkKind.WAITS_ON}'"
    ") GROUP BY ref ORDER BY depth, ref"
)


@dataclass(frozen=True, slots=True)
class Opened:
    """How the cache opened: its mode, its connection (None when it didn't open), why it didn't
    open for writing, and its journal mode"""

    mode: Mode
    db: sqlite3.Connection | None
    why: str | None
    journal: str | None


def sweep(folder: Path, at: dt.datetime) -> None:
    """S-158-10: delete another schema's items-v<M>.db, with its -wal and -shm, not written for
    KEEP_OLD; keep one written since, which a gate or session on that version still uses"""
    for path in folder.glob("items-v*.db"):
        found = FILE.fullmatch(path.name)
        if found is None or int(found["schema"]) == SCHEMA:
            continue
        written = max(
            dt.datetime.fromtimestamp(p.stat().st_mtime, dt.UTC)
            for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm"))
            if p.exists()
        )
        if at - written >= KEEP_OLD:
            for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
                p.unlink(missing_ok=True)


def connect(path: Path, journal: str) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=BUSY_MS / 1000, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute(f"PRAGMA busy_timeout = {BUSY_MS}")
    found = db.execute(f"PRAGMA journal_mode = {journal}").fetchone()[0]
    if str(found).lower() != journal.lower():
        db.close()
        raise ReleaseError(f"the item cache {path} can't use journal_mode={journal}: it reads {found}")
    return db


def schema_of(db: sqlite3.Connection) -> str | None:
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "meta" not in tables:
        return None
    row = db.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
    return None if row is None else str(row[0])


def open_cache(folder: Path, at: dt.datetime, listed_mounts: str | None = None) -> Opened:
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
        db = connect(path, journal)
        if schema_of(db) not in (None, str(SCHEMA)):
            db.close()
            for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
                p.unlink(missing_ok=True)
            db = connect(path, journal)
        for statement in TABLES:
            db.execute(statement)
        db.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema', ?)", (str(SCHEMA),))
        return Opened(Mode.WRITE, db, None, journal)
    if not path.exists():
        return Opened(Mode.NONE, None, why, None)
    try:
        db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, isolation_level=None)
        db.row_factory = sqlite3.Row
        if schema_of(db) != str(SCHEMA):
            db.close()
            return Opened(Mode.NONE, None, f"{why}, and its schema is not {SCHEMA}", None)
        return Opened(Mode.READ_ONLY, db, why, None)
    except sqlite3.Error as error:
        return Opened(Mode.NONE, None, f"{why}, and it doesn't open read-only: {error}", None)


def listing_key(repo: str) -> str:
    """D-211: the `answers` key of a repo's kept listing; a new shape of the record takes a new
    version, so a cache never decodes a record of another shape"""
    return json.dumps({"listing": repo.casefold(), "v": LISTING_VERSION}, sort_keys=True)


def listing_record(listing: item_list.Listing) -> str:
    """D-211: a list read's listing as the `answers` table keeps it"""
    default = listing.default
    return json.dumps(
        {
            "default": None
            if default is None
            else {
                "branch": default.branch,
                "commit": default.commit,
                "rollup": None if default.rollup is None else default.rollup.value,
            },
            "items": [
                {
                    "number": i.number,
                    "kind": i.kind.value,
                    "title": i.title,
                    "updated": i.updated.isoformat(),
                    "labels": [str(n) for n in i.labels.names],
                    "blockers": [
                        {
                            "repo": b.repo,
                            "number": b.number,
                            "closed": b.closed,
                            "closed_at": None if b.closed_at is None else b.closed_at.isoformat(),
                            "source": b.source.value,
                        }
                        for b in i.blockers
                    ],
                    "head": i.head,
                    "rollup": None if i.rollup is None else i.rollup.value,
                    "branch": i.branch,
                    "fork": i.fork,
                }
                for _, i in sorted(listing.items.items())
            ],
        },
        sort_keys=True,
    )


def text_of(value: object, what: str) -> str:
    """A kept record's text field, refused when it is no text"""
    if not isinstance(value, str):
        raise ReleaseError(f"{what} is text, got {value!r}")
    return value


def whole_of(value: object, what: str) -> int:
    """A kept record's whole number, refused when it is no int (a bool included)"""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ReleaseError(f"{what} is a whole number, got {value!r}")
    return value


def fields_of(record: object, names: frozenset[str], what: str) -> dict[str, object]:
    """A kept record's object holding exactly the named keys"""
    if not isinstance(record, dict) or set(record) != names:
        raise ReleaseError(f"{what} holds the keys {sorted(names)}, got {record!r}"[:200])
    return record


LISTING_KEYS = frozenset({"default", "items"})
HEAD_KEYS = frozenset({"branch", "commit", "rollup"})
LISTED_KEYS = frozenset(
    {"number", "kind", "title", "updated", "labels", "blockers", "head", "rollup", "branch", "fork"}
)
BLOCKER_KEYS = frozenset({"repo", "number", "closed", "closed_at", "source"})


def listing_of(text: str) -> item_list.Listing:
    """D-211: a kept listing read back, every field by its type's own parser and every object
    holding exactly its keys; a record that doesn't parse is refused, a ReleaseError naming it"""

    def optional(value: object, what: str) -> str | None:
        return None if value is None else text_of(value, what)

    try:
        found = fields_of(json.loads(text), LISTING_KEYS, "a kept listing")
        head = found["default"]
        default = None
        if head is not None:
            h = fields_of(head, HEAD_KEYS, "a kept listing's default head")
            rollup = optional(h["rollup"], "a kept default head's rollup")
            default = model.BaseHead(
                text_of(h["branch"], "a kept default head's branch"),
                text_of(h["commit"], "a kept default head's commit"),
                None if rollup is None else model.Rollup(rollup),
            )
        rows = found["items"]
        if not isinstance(rows, list):
            raise ReleaseError(f"a kept listing's items are a list, got {rows!r}"[:200])
        items: dict[int, item_list.Listed] = {}
        for row in rows:
            i = fields_of(row, LISTED_KEYS, "a kept listed item")
            kept_blockers, labels = i["blockers"], i["labels"]
            if not isinstance(kept_blockers, list) or not isinstance(labels, list):
                raise ReleaseError(f"a kept listed item's blockers and labels are lists, got {row!r}"[:200])
            blockers = []
            for record in kept_blockers:
                b = fields_of(record, BLOCKER_KEYS, "a kept blocker")
                blockers.append(
                    item_list.Blocker(
                        text_of(b["repo"], "a kept blocker's repo"),
                        whole_of(b["number"], "a kept blocker's number"),
                        bool_of(b["closed"], "a kept blocker's closed"),
                        None if b["closed_at"] is None else moment(b["closed_at"], "a kept blocker's closed_at"),
                        item_list.Source(text_of(b["source"], "a kept blocker's source")),
                    )
                )
            rollup = optional(i["rollup"], "a kept listed item's rollup")
            listed = item_list.Listed(
                whole_of(i["number"], "a kept listed item's number"),
                model.Kind(text_of(i["kind"], "a kept listed item's kind")),
                text_of(i["title"], "a kept listed item's title"),
                moment(i["updated"], "a kept listing's updated"),
                model.Labels.of([text_of(n, "a kept label") for n in labels]),
                tuple(blockers),
                optional(i["head"], "a kept listed item's head"),
                None if rollup is None else model.Rollup(rollup),
                optional(i["branch"], "a kept listed item's branch"),
                bool_of(i["fork"], "a kept listing's fork"),
            )
            items[listed.number] = listed
    except (ValueError, ReleaseError) as error:
        raise ReleaseError(f"the item cache's kept listing doesn't parse: {error}") from error
    return item_list.Listing(items, default)


def goal_key(ref: ItemRef) -> str:
    """A goal row's key: its ref's one string form, the repo folded as ItemRef compares it"""
    if ref.goal is None:
        raise ReleaseError(f"{ref} is no goal: a goal row is keyed by owner/name G-n")
    return f"{ref.key[0]} {ref.goal}"


def goal_record(goal: model.GoalFacts) -> dict[str, object]:
    return {"ref": str(goal.ref), "text": goal.text, "end": goal.end, "by": goal.by, "past": goal.past}


def goal_of(text: str) -> model.GoalFacts:
    """A goal row's facts, strictly: a row this schema didn't write is refused"""
    record = json.loads(text)
    if not isinstance(record, dict) or set(record) != {"ref", "text", "end", "by", "past"}:
        raise ReleaseError(f"a goal row's facts are its ref, text, end, by and past, got {text[:80]!r}")
    try:
        return model.GoalFacts(
            ItemRef.parse(str(record["ref"]), goals=True), record["text"], record["end"], record["by"], record["past"]
        )
    except ValueError as exc:
        raise ReleaseError(f"a goal row's facts are malformed: {exc}") from None


class Cache:
    """S-158-5: `model.ItemSource` over items-v<N>.db: rows no older than a reader's max_age, a
    repo's list read when its listed_at is older, and a full read of each missing row, written
    with its links in one transaction"""

    def __init__(
        self,
        folder: Path,
        reads: Reads,
        clock: Callable[[], dt.datetime] = now,
        listed_mounts: str | None = None,
        login: Callable[[], str | None] = lambda: None,
        extraction: int = EXTRACTION,
    ) -> None:
        """login gives the --bot-login reads extracts facts with (D-62), asked when a row is read or
        written, as items show sets it only once its rules are (S-158-31)"""
        self._reads = reads
        self._clock = clock
        self._login = login
        self._extraction = extraction
        self._opened = open_cache(folder, clock(), listed_mounts)
        self._heads: dict[str, model.BaseHead | None] = {}  # S-159-13: each repo's default head, as listed
        # D-211: each repo's listing this cache listed or read back, with when it was listed
        self._listings: dict[str, tuple[item_list.Listing, dt.datetime]] = {}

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
            raise ReleaseError(f"the item cache can't be written: {self.why}")
        db.execute("BEGIN IMMEDIATE")
        done = False
        try:
            yield db
            done = True
        finally:
            db.execute("COMMIT" if done else "ROLLBACK")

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
            tomb = db.execute("SELECT at FROM forgotten WHERE key = ?", (row["key"],)).fetchone()
            if tomb is not None and moment(tomb["at"], "tombstone") > read_at:
                return False
            kept_texts: list[tuple[object, ...]] = []
            kept_marks: list[tuple[object, ...]] = []
            same = stored is not None and {k: stored[k] for k in identity} == identity
            if facts.body is None and same:
                kept_texts = [
                    tuple(r)
                    for r in db.execute(
                        "SELECT item, seq, text, login, association, bot, at, edited, shipmill FROM texts"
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
                "INSERT INTO texts (item, seq, text, login, association, bot, at, edited, shipmill)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
        self._drop(refs, verdicts=True)

    def _drop(self, refs: Iterable[ItemRef], *, verdicts: bool) -> None:
        at = stamp(self._clock())
        with self._write() as db:
            for ref in refs:
                db.execute("DELETE FROM items WHERE key = ?", (key(ref),))
                drop(db, key(ref))
                if verdicts:
                    db.execute("DELETE FROM verdicts WHERE pull = ?", (verdict_row.pull_key(ref),))
                db.execute(
                    "INSERT OR REPLACE INTO forgotten (key, repo, at) VALUES (?, ?, ?)",
                    (key(ref), ref.repo.casefold(), at),
                )

    # -- spec 158 section 11 (D-217): shipmill's own writes, followed in the rows and the listing

    def extract(
        self, ref: ItemRef, body: str, author: model.Author, at: dt.datetime
    ) -> tuple[bool, tuple[model.Marker, ...], tuple[model.Malformed, ...]]:
        """`model.Extract` as this cache's reads extract a text (`item_cache.EXTRACTION`, with its
        --bot-login): whether it is shipmill's own, and its markers and malformed lines"""
        app = readings.app_of(self._login())
        owner, name = ref.repo.split("/")
        marks, malformed = item_facts.text_marks(body, author, at, (owner, name), app)
        return item_facts.own_text(body, author, app), marks, malformed

    def apply(self, changes: Sequence[model.Change]) -> frozenset[ItemRef]:
        """S-158-32, S-158-34, S-158-35: follow shipmill's own writes in one transaction. Each item
        a change names: its row, when one of this cache's login and extraction version holds it and
        every change of the item applies (`model.apply_change`), is rewritten with the facts they
        give, its `read_at` and `updated_at` kept; a filed issue gets its row when the answer gave
        every fact a full read extracts (`model.created_facts`); any other row is dropped. Either
        way a tombstone is left as `forget` leaves one (S-158-29), and a pull request's verdict goes.
        Each kept listing follows the changes or is dropped (`follow`). The items whose rows it
        wrote; none for a cache not open for writing (S-158-12)"""
        wrote = tuple(changes)
        if not all(isinstance(change, model.CHANGES) for change in wrote):
            raise ReleaseError(f"the item cache applies model.Changes alone, not {wrote!r}")
        if self._opened.mode is not Mode.WRITE or not wrote:
            return frozenset()
        by_item: dict[ItemRef, list[model.Change]] = {}
        for change in wrote:
            for ref in model.changed(change):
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
                insert(db, encode(facts, read_at), identity)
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
        and of the repo of each item in texts, a comment's item, whose entry is labelled text-wait,
        as `follow` drops it, since its blockers are its records. Each repo gets a tombstone, as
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
                if entry is not None and TEXT_WAIT in entry.labels:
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
        changes: Sequence[model.Change],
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
            created = next((c for c in changes if isinstance(c, model.Created) and c.ref == ref), None)
            if created is None or changes[0] is not created:
                return None, at
            facts, read_at, rest = model.created_facts(created, self.extract), at, changes[1:]
        for change in rest:
            if facts is None:
                break
            facts = model.apply_change(facts, change, self.extract, model.LabelName(TEXT_WAIT))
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
        was written; a SQLite failure raises a ReleaseError"""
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
        except sqlite3.Error as error:
            raise ReleaseError(f"the item cache can't keep {pull}'s verdict: {error}") from error
        return True

    def threads(self, pull: ItemRef) -> tuple[ItemRef, ...]:
        """Section 5: the items pull's stored key names as its threads"""
        db = self._opened.db
        if db is None:
            return ()
        row = db.execute("SELECT * FROM verdicts WHERE pull = ?", (verdict_row.pull_key(pull),)).fetchone()
        return verdict_row.threads(row)

    def listed_head(self, repo: str) -> model.BaseHead | None:
        """S-159-13: the repo's default branch head and its rollup, as this cache's list read of it
        gave them in the same query; None when it listed the repo not, or read no head"""
        return self._heads.get(repo.casefold())

    def direction(self, repo: str) -> model.KeptDirection | None:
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
        return model.KeptDirection({str(f["path"]): str(f["sha"]) for f in files}, found, read_at)

    def keep_direction(
        self, repo: str, shas: Mapping[str, str], goals: Sequence[model.GoalFacts], read_at: dt.datetime
    ) -> None:
        """S-161 section 8: keep the direction read at read_at: every goal it has and the SHA of
        each of its files, deleting the rows of goals and files it no longer has, in one
        transaction; a cache not open for writing keeps nothing (S-158-12). No SHAs is a direction
        gone entirely (#3074): it has no goal, and every row of the repo is deleted"""
        if not shas and goals:
            raise ReleaseError(f"{repo}'s direction is kept with the SHA of each of its files, and none was given")
        if any(g.ref.repo.casefold() != repo.casefold() for g in goals):
            raise ReleaseError(f"a goal of {repo}'s direction is a goal of {repo}")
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

    def refresh(self, repo: str) -> item_list.Listing:
        """S-158-3: the repo's list read, then what it shows kept as `keep` keeps it, read with this
        cache's own login, so with no login asked of it (D-217); a cache not open for writing keeps
        nothing (S-158-12)"""
        start = self._clock()
        listing = self._reads.listing(repo)
        self._heads[repo.casefold()] = listing.default
        self._listings[repo.casefold()] = (listing, start)
        if not self._keep(repo, listing, start, own=True) and self._opened.mode is Mode.WRITE:
            self._listings.pop(repo.casefold(), None)  # S-158-36: a write after the read began moved it
        return listing

    def keep(self, repo: str, listing: item_list.Listing, started: dt.datetime, login: str | None) -> bool:
        """S-158-38: `_keep` of a list read made with login, this cache's own or another's (D-210),
        the cache's login asked before its transaction, as asking it may keep an answer"""
        if self._opened.mode is not Mode.WRITE:
            return False
        return self._keep(repo, listing, started, own=login_key(login) == login_key(self._login()))

    def _keep(self, repo: str, listing: item_list.Listing, started: dt.datetime, *, own: bool) -> bool:
        """S-158-3, S-158-9, S-158-27, S-158-29, S-158-38: what a list read of repo that began at
        started shows, in one transaction: the rows it shows stale deleted (a row whose updatedAt
        moved, a pull request's whose head or check rollup moved, an open row the list no longer
        names, a closed row it names again, an open issue's whose blocker closed at or after the
        last listed_at, and a closed row no open row links to), each stale row leaving a tombstone
        at the read's start (#3097); then, only when own, the login the list read picked text-wait
        blockers by being this cache's own (D-210), and no tombstone of the repo is newer than started
        (D-217: a write-through or a forget after the read began), the listing kept with its
        listed_at and the repo's tombstones older than the read dropped. Whether the listing was
        kept; a cache not open for writing keeps nothing (S-158-12)"""
        if self._opened.mode is not Mode.WRITE:
            return False
        since = self.listed_at(repo)
        folded = repo.casefold()
        with self._write() as db:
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
            db.execute("DELETE FROM forgotten WHERE repo = ? AND at < ?", (folded, stamp(started)))
        return True

    def kept_listing(self, repo: str) -> tuple[item_list.Listing, dt.datetime] | None:
        """D-211: the repo's listing as this cache last listed it, and when, at any age: the one
        this cache read in this process, else the one kept in the `answers` table; None when it
        keeps none. A kept one sets the repo's default head as its list read gave it (S-159-13)"""
        folded = repo.casefold()
        if folded in self._listings:
            return self._listings[folded]
        db = self._opened.db
        if db is None:
            return None
        row = db.execute("SELECT read_at, answer FROM answers WHERE key = ?", (listing_key(repo),)).fetchone()
        if row is None:
            return None
        found = (listing_of(str(row["answer"])), moment(row["read_at"], "a kept listing's read_at"))
        self._listings[folded] = found
        self._heads[folded] = found[0].default
        return found

    def listing(self, repo: str, max_age: dt.timedelta) -> item_list.Listing:
        """D-211, S-161-34: the repo's listing no older than max_age: the kept one while it is,
        `model.AS_IS` taking it at any age; else, and always for max_age 0, the list read
        (`refresh`). With no listing kept the list read runs once, never a guess at the open set"""
        if max_age < dt.timedelta(0):
            raise ReleaseError(f"a listing's max_age is 0 or more, got {max_age}")
        kept = None if max_age == dt.timedelta(0) else self.kept_listing(repo)
        if kept is not None and (max_age == model.AS_IS or self._clock() - kept[1] <= max_age):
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
        refs as `Unread`, with why, and the other repos' refs are read as before"""
        if max_age < dt.timedelta(0):
            raise ReleaseError(f"an item cache read's max_age is 0 or more, got {max_age}")
        listing_age = max_age if list_age is None else list_age
        if listing_age < dt.timedelta(0):
            raise ReleaseError(f"an item cache read's list_age is 0 or more, got {listing_age}")
        start = self._clock()
        writes = self._opened.mode is Mode.WRITE
        found: dict[ItemRef, Known | Unread] = {}
        if max_age == dt.timedelta(0) and writes:
            self._drop(refs, verdicts=False)  # a keyed verdict stays: fresh facts only match it or not
        elif writes and listing_age != model.AS_IS:
            for repo in dict.fromkeys(r.repo.casefold() for r in refs):
                listed = self.listed_at(repo)
                if listed is not None and start - listed <= listing_age:
                    continue
                try:
                    self.refresh(next(r.repo for r in refs if r.repo.casefold() == repo))
                except ReleaseError as error:
                    why = f"the list read of {repo} failed: {' '.join(str(error).split())}"
                    found |= {r: Unread(r, why) for r in refs if r.repo.casefold() == repo}
        missing: list[ItemRef] = []
        for ref in dict.fromkeys(refs):
            if ref in found:
                continue
            row = self._row(ref, own=True) if max_age > dt.timedelta(0) else None
            if row is not None and start - row.read_at <= max_age:
                found[ref] = row
                continue
            missing.append(ref)
        if missing:  # #3095: the missing and stale refs read together, a query per BATCH of a repo's
            read_at = self._clock()
            read = self._reads.items(missing)
            for ref in missing:
                facts = read.get(ref)
                if facts is None:
                    found[ref] = Unread(ref, f"{ref}: the read gave no facts for it")
                elif isinstance(facts, Unread):
                    found[ref] = facts
                else:
                    if writes:
                        self.write(facts, read_at)
                    found[ref] = Known(facts, read_at)
        return {ref: found[ref] for ref in dict.fromkeys(refs)}


def insert(db: sqlite3.Connection, encoded: Encoded, identity: Mapping[str, object]) -> None:
    """An item's rows, its links, texts and marks, written as `Cache.write` writes them"""
    row = {**encoded.row, **identity}
    columns = ", ".join(row)
    db.execute(f"INSERT OR REPLACE INTO items ({columns}) VALUES ({', '.join('?' for _ in row)})", tuple(row.values()))
    db.executemany("INSERT INTO links (src, dst, kind, seq, dst_ref) VALUES (?, ?, ?, ?, ?)", encoded.links)
    db.executemany(
        "INSERT INTO texts (item, seq, text, login, association, bot, at, edited, shipmill)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        encoded.texts,
    )
    db.executemany(
        "INSERT INTO marks (item, seq, line, kind, keys, author, at, head) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        encoded.marks,
    )


def listing_repo(asked: str) -> str | None:
    """The repo, casefolded, whose kept listing an `answers` key names (`listing_key`); None for
    the key of any other answer"""
    try:
        found = json.loads(asked)
    except json.JSONDecodeError:
        return None
    if not isinstance(found, dict) or set(found) != {"listing", "v"} or found["v"] != LISTING_VERSION:
        return None
    repo = found["listing"]
    return repo if isinstance(repo, str) else None


def follow(listing: item_list.Listing, repo: str, changes: Sequence[model.Change]) -> item_list.Listing | None:
    """S-158-35: a repo's kept listing once shipmill's own writes moved it: a close takes the item
    out of the open set and marks it closed in every entry whose blockers name it, labels move with
    the item's entry, a filed issue enters the open set, a blocked-by link or unlink moves its
    waiting entry's blockers; None, so the listing is dropped and listed again, where a change
    lacks a fact the listing needs: a close with no time, a reopen, a filed item with no
    `updatedAt`, a pull request or one labelled text-wait (whose blockers its records give), a
    comment on a text-wait issue or text-wait itself moving, which may move those records, and a
    link to a blocker the listing doesn't hold open, whose state it can't say"""
    items = dict(listing.items)
    for change in changes:
        own = change.ref.repo.casefold() == repo
        if isinstance(change, model.Reopened):
            if own:
                return None
        elif isinstance(change, model.ItemClosed):
            if change.at is None:
                return None
            if own:
                items.pop(change.ref.number, None)
            items = {n: closed_blocker(i, change.ref, change.at) for n, i in items.items()}
        elif isinstance(change, (model.Commented, model.CommentEdited)) and own:
            waiting = items.get(change.ref.number)
            if waiting is not None and TEXT_WAIT in waiting.labels:
                return None  # a text-wait issue's blockers are its records, which a comment may move
        elif isinstance(change, model.Labelled) and own and change.ref.number in items:
            if TEXT_WAIT in model.Labels((*change.added, *change.removed)):
                return None  # text-wait moves what records the item's wait (with_lines)
            entry = items[change.ref.number]
            items[change.ref.number] = dataclasses.replace(entry, labels=change.on(entry.labels))
        elif isinstance(change, model.Created) and own:
            if change.kind is not Kind.ISSUE or change.updated is None or TEXT_WAIT in change.labels:
                return None
            items[change.ref.number] = item_list.Listed(
                change.ref.number, Kind.ISSUE, change.title, change.updated, change.labels
            )
        elif isinstance(change, (model.Linked, model.Unlinked)) and own and change.kind is LinkKind.WAITS_ON:
            waiting = items.get(change.ref.number)
            if waiting is None:
                continue
            if waiting.kind is not Kind.ISSUE or TEXT_WAIT in waiting.labels:
                return None  # a pull request's wait is a comment, and text-wait's blockers are its records
            other = (change.other.repo.casefold(), change.other.number)
            kept = tuple(
                b
                for b in waiting.blockers
                if not (b.source is item_list.Source.RELATION and (b.repo.casefold(), b.number) == other)
            )
            if isinstance(change, model.Linked):
                if other[0] != repo or other[1] not in items:
                    return None  # the listing can't say whether the blocker is open (review F-4)
                kept = (*kept, item_list.Blocker(change.other.repo, change.other.number, False, None))
            items[change.ref.number] = dataclasses.replace(waiting, blockers=kept)
    return item_list.Listing(items, listing.default)


def closed_blocker(entry: item_list.Listed, closed: ItemRef, at: dt.datetime) -> item_list.Listed:
    """entry with each of its blockers that names closed marked closed at at"""
    name = (closed.repo.casefold(), closed.number)
    if not any((b.repo.casefold(), b.number) == name for b in entry.blockers):
        return entry
    blockers = tuple(
        dataclasses.replace(b, closed=True, closed_at=at) if (b.repo.casefold(), b.number) == name else b
        for b in entry.blockers
    )
    return dataclasses.replace(entry, blockers=blockers)


def keep_listing(
    folder: Path, repo: str, login: str | None, listing: item_list.Listing, started: dt.datetime
) -> str | None:
    """S-158-38 (D-217): keep a real gate tick's list read of repo, begun at started, as its listing
    in the cache of the gate's state folder, opened with login, the bot login the tick's reads use,
    through `Cache.keep`, with no GitHub call. None once the keep ran (the cache itself leaves the
    listing out after a newer tombstone); else why it kept nothing, which fails no tick"""
    try:
        cache = Cache(folder, NoReads(), login=lambda: login)
    except (OSError, sqlite3.Error, ReleaseError) as error:
        return f"the item cache kept no listing: {' '.join(str(error).split())}"
    try:
        if cache.mode is not Mode.WRITE:
            return f"the item cache kept no listing: {cache.why}"
        cache.keep(repo, listing, started, login)
    except (OSError, sqlite3.Error, ReleaseError) as error:
        return f"the item cache kept no listing: {' '.join(str(error).split())}"
    finally:
        cache.close()
    return None


def drop(db: sqlite3.Connection, item: str) -> None:
    """Delete an item's links, texts and marks rows"""
    db.execute("DELETE FROM links WHERE src = ?", (item,))
    db.execute("DELETE FROM texts WHERE item = ?", (item,))
    db.execute("DELETE FROM marks WHERE item = ?", (item,))


def older(new: str | None, stored: object) -> bool:
    """Whether a write's updated_at is older than the stored row's"""
    if new is None or not isinstance(stored, str):
        return False
    return dt.datetime.fromisoformat(new) < dt.datetime.fromisoformat(stored)


def moved(row: Mapping[str, Any], listed: item_list.Listed, since: dt.datetime | None) -> bool:
    """S-158-3, S-158-27: whether the list shows a row stale: its updatedAt differs, a pull
    request's head or check rollup differs, or an issue's blocker closed at or after since"""
    stored = row["updated_at"]
    if stored is None or dt.datetime.fromisoformat(stored) != listed.updated:
        return True
    if listed.head is not None:
        pull = json.loads(row["facts"])["pull"]
        rollup = None if listed.rollup is None else listed.rollup.value
        if pull is None or pull["head"] != listed.head or pull["rollup"] != rollup:
            return True
    return since is not None and listed.freed(since)


class NoReads:
    """Reads for a cache a writer opens only to write what it read itself: it reads nothing"""

    def listing(self, repo: str) -> item_list.Listing:
        raise ReleaseError(f"this item cache only writes: it lists no repo ({repo})")

    def items(self, refs: Sequence[ItemRef]) -> dict[ItemRef, ItemFacts | Unread]:
        return {ref: Unread(ref, f"this item cache only writes: it reads no item ({ref})") for ref in refs}


def record(
    folder: Path,
    facts: Iterable[ItemFacts],
    read_at: dt.datetime,
    refused: Iterable[ItemRef] = (),
    *,
    login: str | None,
) -> str | None:
    """Spec 158: a reader's full reads written to the cache in folder, each in its own short
    transaction, a write the cache refuses (S-158-29) left out, and the rows of the items whose
    facts the read refused dropped, so none is served stale (#2915); why it couldn't write, or None.
    login is the --bot-login the facts were extracted with, which each row records (S-158-31)"""
    cache = Cache(folder, NoReads(), login=lambda: login)
    try:
        if cache.mode is not Mode.WRITE:
            return cache.why
        dropped = list(refused)
        if dropped:
            cache.forget(dropped)
        for found in facts:
            cache.write(found, read_at)
        return None
    finally:
        cache.close()


@contextmanager
def verdict_store(folder: Path) -> Iterator[model.VerdictStore | None]:
    """Spec 159, section 4: the cache in folder as a writer's `model.VerdictStore`, closed after;
    None when it can't be opened for writing (S-158-12), and the writer then records nothing"""
    try:
        cache = Cache(folder, NoReads())
    except ReleaseError, OSError, sqlite3.Error:
        yield None
        return
    try:
        yield cache if cache.mode is Mode.WRITE else None
    finally:
        cache.close()


DEV_VERSION = re.compile(r"\.dev\d*|\+")  # a version's dev or local segment (PEP 440)


def source_checkout(version: str | None = None, direct_url: str | None = None) -> bool:
    """S-159-3: whether this shipmill runs from a source checkout, an editable install or a
    version with a dev or local segment, whose version doesn't name its rules, so it records and
    reuses no verdict; with no metadata at all it can't name them either. The arguments stand in
    for the installed metadata"""
    import importlib.metadata

    if version is None:
        try:
            found = importlib.metadata.distribution("shipmill")
        except importlib.metadata.PackageNotFoundError:
            return True
        version, direct_url = found.version, found.read_text("direct_url.json")
    try:
        direct = json.loads(direct_url) if direct_url else {}
    except ValueError:
        return True
    info = direct.get("dir_info") if isinstance(direct, dict) else None
    editable = isinstance(info, dict) and info.get("editable") is True
    return editable or DEV_VERSION.search(version) is not None


REPOSITORY = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
# #3095: items per batched query. An item's selection asks at most about 1,600 connection nodes (an
# issue's labels, assignees, comments, blockers and sub-issues, and its 50 timeline events' 10
# labels each; a pull request's), so a query asks about 40,000, well under GitHub's 500,000
BATCH = 25


def words(said: str) -> str:
    """A failure's message on one line, as an `Unread` carries its why"""
    return " ".join(said.split()) or "the read failed"


class GitHubReads:
    """Reads: the list read through item_list, and an item's full read, an issue's by the
    triage read's own fields and a pull request's by PULL_FACTS, each turned into facts by the
    triage read's extraction (spec 158), with the --bot-login whose App alone writes shipmill's
    own text (D-62) where it names one"""

    def __init__(
        self, graphql: item_list.GraphQL, marker: str = "Triage:", bot_login: Callable[[], str | None] = lambda: None
    ) -> None:
        self._graphql = graphql
        self._marker = marker
        self._bot_login = bot_login

    def listing(self, repo: str) -> item_list.Listing:
        return item_list.read(repo, self._graphql, self._bot_login())

    @staticmethod
    def selection(number: int) -> str:
        """An item's full read as a field of the repository: the triage read's issue fields, with
        its comments' pageInfo, or PULL_FACTS; the one selection a single read and a batched one ask"""
        # #2960: with its comments' pageInfo, so the older ones are paged back (complete_thread)
        newest = f"comments(last: {item_facts.COMMENTS_CAP}) {{ nodes {{"
        fields = item_facts.issue_fields(native=True)
        if newest not in fields:
            raise ReleaseError(f"the triage read's issue fields no longer ask for {newest!r}")
        fields = fields.replace(newest, newest.replace("{ nodes", "{ " + item_facts.WINDOW_INFO + " nodes"), 1)
        # #3173: with the sub-issues' totalCount, so a parent's child count is GitHub's
        subs = "subIssues(first: 50) { pageInfo"
        if subs not in fields:
            raise ReleaseError(f"the triage read's issue fields no longer ask for {subs!r}")
        fields = fields.replace(subs, subs.replace("{ pageInfo", "{ totalCount pageInfo"), 1)
        return (
            f"issueOrPullRequest(number: {number}) {{ __typename"
            f" ... on Issue {{ state stateReason closedAt {fields} }}"
            f" ... on PullRequest {{ {item_facts.PULL_FACTS} }} }}"
        )

    def item(self, ref: ItemRef) -> ItemFacts:
        query = f"{REPOSITORY} {self.selection(ref.number)} }} }}"
        node = self._node(ref, query)
        if node is None:
            raise ReleaseError(f"{ref} can't be read: GitHub has no such issue or pull request")
        return self._facts(ref, node)

    def _facts(self, ref: ItemRef, node: dict[str, Any]) -> ItemFacts:
        """An item's node as facts: its older comments paged back and an issue's later blockers
        and sub-issues paged forward where it shows more (#3173), then the triage read's
        extraction (item_facts)"""
        owner, _, name = ref.repo.partition("/")
        repo = (owner, name)
        item_facts.complete_thread(node, repo, self._graphql)
        if node.get("__typename") != "PullRequest":
            item_facts.complete_relations(node, repo, self._graphql)
        if node.get("__typename") == "PullRequest":
            return item_facts.pull_facts(node, repo, self._marker, self._bot_login())
        return item_facts.issue_facts(node, repo, self._marker, self._bot_login())

    def items(self, refs: Sequence[ItemRef]) -> dict[ItemRef, ItemFacts | Unread]:
        """#3095: each ref's full read, a repo's refs in aliased queries of BATCH items each, every
        item asked the selection item asks; no refs, no query"""
        by_repo: dict[str, dict[int, ItemRef]] = {}
        for ref in refs:
            by_repo.setdefault(ref.repo.casefold(), {}).setdefault(ref.number, ref)
        found: dict[ItemRef, ItemFacts | Unread] = {}
        for numbered in by_repo.values():
            batch = list(numbered.values())
            for at in range(0, len(batch), BATCH):
                found |= self._batch(batch[at : at + BATCH])
        return found

    def _batch(self, refs: Sequence[ItemRef]) -> dict[ItemRef, ItemFacts | Unread]:
        """One query's items, all of one repo: a query that fails, or an error GitHub ties to no
        item, leaves each `Unread` with why; an item GitHub answers null or with an error of its
        own is `Unread`, and the others are read"""
        repo = refs[0].repo
        owner, _, name = repo.partition("/")
        aliases = {f"i{ref.number}": ref for ref in refs}
        query = REPOSITORY + "".join(f" {alias}: {self.selection(r.number)}" for alias, r in aliases.items()) + " } }"
        try:
            answer = self._graphql(query, {"owner": owner, "name": name})
        except ReleaseError as error:
            return {ref: Unread(ref, words(str(error))) for ref in refs}
        errors = answer.get("errors") or []
        own: dict[str, list[object]] = {}
        loose: list[object] = []
        for said in errors:
            path = said.get("path") if isinstance(said, dict) else None
            alias = path[1] if isinstance(path, list) and len(path) > 1 and path[0] == "repository" else None
            if isinstance(alias, str) and alias in aliases:
                own.setdefault(alias, []).append(said)
            else:
                loose.append(said)
        data = (answer.get("data") or {}).get("repository")
        if loose or not isinstance(data, dict):
            why = json.dumps(loose)[:200] if loose else "GitHub gave no repository"
            return {ref: Unread(ref, words(f"{ref} can't be read: {why}")) for ref in refs}
        found: dict[ItemRef, ItemFacts | Unread] = {}
        for alias, ref in aliases.items():
            node = data.get(alias)
            if alias in own:
                found[ref] = Unread(ref, words(f"{ref} can't be read: {json.dumps(own[alias])[:200]}"))
            elif not isinstance(node, dict):
                found[ref] = Unread(ref, f"{ref} can't be read: GitHub has no such issue or pull request")
            else:
                try:
                    found[ref] = self._facts(ref, node)
                except ReleaseError as error:
                    found[ref] = Unread(ref, words(str(error)))
        return found

    def _node(self, ref: ItemRef, query: str) -> dict[str, Any] | None:
        """The item an answer to query holds, issueOrPullRequest; None for one GitHub doesn't have"""
        owner, _, name = ref.repo.partition("/")
        answer = self._graphql(query, {"owner": owner, "name": name})
        errors = answer.get("errors")
        if errors:
            raise ReleaseError(f"{ref} can't be read: {json.dumps(errors)[:200]}")
        node = ((answer.get("data") or {}).get("repository") or {}).get("issueOrPullRequest")
        return node if isinstance(node, dict) else None


# S-161-28: the default branch's commit and the blob SHA of each direction file, in one read:
# docs/product.md and the Markdown files under docs/product/, two levels down
DIRECTION_TREE = (
    "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
    ' commit: object(expression: "HEAD") { oid }'
    ' direction: object(expression: "HEAD:docs/product.md") { oid }'
    ' sections: object(expression: "HEAD:docs/product") { ... on Tree { entries { path type oid'
    " object { ... on Tree { entries { path type oid } } } } } } } }"
)
DIRECTION_TEXT = (
    "query($owner: String!, $name: String!, $at: String!) { repository(owner: $owner, name: $name) {"
    " object(expression: $at) { ... on Blob { text isBinary } } } }"
)


class GitHubDirection:
    """S-161-28: model.DirectionReads through GitHub's GraphQL API: one tree read of the default branch,
    and a file's text at that read's commit"""

    def __init__(self, graphql: item_list.GraphQL) -> None:
        self._graphql = graphql

    def _repository(self, repo: str, query: str, variables: Mapping[str, str], what: str) -> dict[str, Any]:
        owner, _, name = repo.partition("/")
        answer = self._graphql(query, {"owner": owner, "name": name, **variables})
        if answer.get("errors"):
            raise ReleaseError(f"{repo}'s {what} can't be read: {json.dumps(answer['errors'])[:200]}")
        found = (answer.get("data") or {}).get("repository")
        if not isinstance(found, dict):
            raise ReleaseError(f"{repo}'s {what} can't be read: GitHub gave no repository")
        return found

    def tree(self, repo: str) -> model.DirectionTree:
        found = self._repository(repo, DIRECTION_TREE, {}, "direction tree")
        commit = (found.get("commit") or {}).get("oid")
        if not isinstance(commit, str) or not commit:
            raise ReleaseError(f"{repo}'s direction tree can't be read: its default branch names no commit")
        shas: dict[str, str] = {}
        direction = found.get("direction")
        if isinstance(direction, dict):
            shas["docs/product.md"] = str(direction["oid"])
        entries = list((found.get("sections") or {}).get("entries") or [])
        while entries:
            entry = entries.pop(0)
            if entry.get("type") == "tree":
                entries += list((entry.get("object") or {}).get("entries") or [])
            elif entry.get("type") == "blob" and str(entry.get("path", "")).endswith(".md"):
                shas[str(entry["path"])] = str(entry["oid"])
        return model.DirectionTree(commit, shas)

    def text(self, repo: str, commit: str, path: str) -> str | None:
        found = self._repository(repo, DIRECTION_TEXT, {"at": f"{commit}:{path}"}, path)
        blob = found.get("object")
        if blob is None:
            return None
        if not isinstance(blob, dict) or blob.get("isBinary") or not isinstance(blob.get("text"), str):
            raise ReleaseError(f"{repo}:{path} can't be read: GitHub gave no text for it")
        return str(blob["text"])


ANSWER_AGE = dt.timedelta(hours=1)  # D-196: the longest an answer to a repo read is served


class StoredReads:
    """#2939, S-158-11, D-196: the runner and executor the triage rules' repo reads go through
    (`triage.rules_of`'s run and execute, with which triage.LiveReads reads the tags, the
    compares and the direction's history, the decided pull requests and the direction), each of
    GitHub's answers served from the cache while read no longer than max_age ago, at most
    ANSWER_AGE (a release, a veto or a direction change is seen within the hour), else read
    through ``run`` or ``execute`` and kept. A command other than `gh` (the direction's `shipmill
    product show`, a read of the checkout) runs each time and is never kept, so each worktree
    reads its own. Only a whole answer is kept: a GraphQL answer with errors, or a command that
    exited non-zero, is returned as it came and read again next time"""

    def __init__(
        self,
        cache: Cache,
        max_age: dt.timedelta = ANSWER_AGE,
        run: Callable[[str, dict[str, str | int]], dict[str, Any]] | None = None,
        execute: Callable[[list[str]], subprocess.CompletedProcess[str]] | None = None,
    ) -> None:
        from shipmill.state import triage  # the rules' own reads, as the triage read makes them

        # D-211: `model.AS_IS` serves a kept answer at any age, as items show reads by default
        if max_age != model.AS_IS and not dt.timedelta(0) <= max_age <= ANSWER_AGE:
            raise ValueError(f"an answer is served for at most {ANSWER_AGE} (D-196) or as it is (D-211), got {max_age}")
        self._cache = cache
        self._max_age = max_age
        self._run = run or triage.gh_graphql
        self._execute = execute or triage.capture

    def run(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        asked = json.dumps({"graphql": query, "variables": variables}, sort_keys=True)
        kept = self._cache.answer(asked, self._max_age)
        if kept is not None:
            found: dict[str, Any] = json.loads(kept)
            return found
        read_at = self._cache.clock()
        answer = self._run(query, variables)
        if not answer.get("errors"):
            self._cache.keep_answer(asked, json.dumps(answer, sort_keys=True), read_at)
        return answer

    def kept(self, name: str, read: Callable[[], str]) -> str:
        """#2913, S-158-11: a GitHub read the rules' setup makes outside run and execute, named
        name (the host's login, `gh api user`; the App's bot login, GET /app), served as run's
        answers are; a read that raises keeps nothing and raises as it came"""
        if not name:
            raise ValueError("a kept read is named")
        asked = json.dumps({"read": name})
        kept = self._cache.answer(asked, self._max_age)
        if kept is not None:
            said = json.loads(kept)
            if not isinstance(said, str):
                raise ValueError(f"the kept read {name!r} is no text: {kept[:80]!r}")
            return said
        read_at = self._cache.clock()
        answer = read()
        self._cache.keep_answer(asked, json.dumps(answer), read_at)
        return answer

    def execute(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if not cmd or cmd[0] != "gh":
            return self._execute(cmd)  # D-196: no read of GitHub, so none is kept
        asked = json.dumps({"command": cmd})
        kept = self._cache.answer(asked, self._max_age)
        if kept is not None:
            said = json.loads(kept)
            return subprocess.CompletedProcess(cmd, 0, str(said["stdout"]), str(said["stderr"]))
        read_at = self._cache.clock()
        proc = self._execute(cmd)
        if proc.returncode == 0:
            self._cache.keep_answer(asked, json.dumps({"stdout": proc.stdout, "stderr": proc.stderr}), read_at)
        return proc
