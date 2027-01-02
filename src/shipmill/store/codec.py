"""Spec 158, spec 166 section 7 (S-1): the item cache's tables and codec, lifted from
the old `item_cache.py`.

Only the store reads or writes a row: this codec turns a `model.ItemFacts` into an `items` row and
its `links`, `texts` and `marks` rows and back, parsing every column with its type's own parser,
and a kept listing (D-211) and a goal of the direction (spec 161 section 8) into their records and
back. It holds the tables' statements, `SCHEMA` and the drill's query, and follows shipmill's own
writes in a kept listing (S-158-35). It reads no file and no GitHub.
"""

import dataclasses
import datetime as dt
import itertools
import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import (
    Change,
    Commented,
    CommentEdited,
    Created,
    ItemClosed,
    Labelled,
    Linked,
    Reopened,
    Rewritten,
    Unlinked,
)
from shipmill.domain.items.command_marks import waits_on
from shipmill.domain.items.goal import GoalEnd, GoalFacts
from shipmill.domain.items.item import (
    Closed,
    CloseEvent,
    ItemFacts,
    LinkedPull,
    MergeState,
    PullFacts,
    PullLink,
    PullState,
    Remark,
    Rollup,
    TextFacts,
)
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName, Labels
from shipmill.domain.items.link import LinkKind
from shipmill.domain.items.listing import Blocker, Listed, Listing, RecordedWaits, Source
from shipmill.domain.items.source import Known
from shipmill.domain.items.verdict import BaseHead
from shipmill.domain.marks.codec import BODY, CommentRef, Malformed, Marker, MarkSpot, spelled, typed
from shipmill.domain.reference import ItemRef
from shipmill.store import verdict_row

# S-158-4: raised by any change to model.ItemFacts', model.Remark's or model.GoalFacts' fields, or a table's columns;
# 23 adds spec 159's verdicts table (S-159-7); 24 the item's comment count in its facts (#3041); 25 the
# login and extraction version an items row's facts were extracted with (#3098, S-158-31); 26 a goal
# row's end as its typed fields, its date and reason (spec 166 build 4, M-1); 27 an issue's +1 logins
# and what it blocks (spec 165, S-165-4, S-165-5); 28 a hash of each ask a question names (S-160-18, S-171-46);
# 29 drops an issue's +1 logins (D-262); 30 a pull request's goals, as its plan names them (#3992); 31 when
# shipmill's own write last changed a row, `written_at` (#4040)
SCHEMA = 31
# S-158-31: the version of how a read's facts are extracted (the triage read's issue_facts and
# pull_facts, the markers they keep), raised by a change to it SCHEMA's fingerprint can't see; a
# row of another version is read again, the file kept for the version that wrote it; 2 pages an
# issue's blockedBy and subIssues past 50 and counts its children from totalCount (#3173);
# 3 pages an issue's timelineItems past 50 (#3344); 4 counts an issue's waits-on comments among what it
# waits on, whatever its labels (D-242); 5 keeps the opening pairs of an issue the workflows' Bot opened (#4027);
# 6 fills an issue's close event from the item cache's read (#4076)
EXTRACTION = 6


# D-211: the shape of a kept listing's record, part of its key; 2 has when a pull request was opened and
# whether it conflicts (#3992); 3 has who opened an item (#4016)
LISTING_VERSION = 3


# The codec: one items row and its links rows per model.ItemFacts, and back. Every column is
# written from its model type and parsed back by that type's own parser, refusing what it refuses


def stamp(at: dt.datetime) -> str:
    """A time as a column holds it, ISO in UTC; a time without a zone is refused"""
    if at.utcoffset() is None:
        raise ShipmillError(f"the item cache writes times with a zone, got {at.isoformat()}")
    return at.astimezone(dt.UTC).isoformat()


def moment(text: object, what: str) -> dt.datetime:
    if not isinstance(text, str):
        raise ShipmillError(f"the item cache's {what} is no time: {text!r}")
    found = dt.datetime.fromisoformat(text)
    if found.utcoffset() != dt.timedelta(0):
        raise ShipmillError(f"the item cache's {what} is no time in UTC: {text!r}")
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


def author_record(author: Author) -> list[object]:
    return [author.login, author.association.value, author.bot]


def author_of(record: object) -> Author:
    if not isinstance(record, list) or len(record) != 3:
        raise ShipmillError(f"the item cache holds an author that is no [login, association, bot]: {record!r}")
    login, association, bot = record
    return Author(login, Association(association), bool_of(bot, "bot"))


def pull_record(pull: LinkedPull) -> dict[str, object]:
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


def pull_of(record: object) -> LinkedPull:
    if not isinstance(record, dict):
        raise ShipmillError(f"the item cache holds a linked pull request that is no record: {record!r}")
    link, author = record["link"], record["author"]
    return LinkedPull(
        record["number"],
        PullState(record["state"]),
        None if link is None else PullLink(link),
        bool_of(record["spec"], "spec"),
        None if author is None else author_of(author),
        bool_of(record["draft"], "draft"),
        Labels.of(LabelName(n) for n in record["labels"]),
        record["merged_at"],
        record["closed_at"],
    )


def close_record(close: CloseEvent) -> dict[str, object]:
    return {
        "at": None if close.at is None else stamp(close.at),
        "actor": close.actor,
        "pull": close.pull,
        "commit": close.commit,
    }


def close_of(record: object) -> CloseEvent | None:
    if record is None:
        return None
    if not isinstance(record, dict) or set(record) != {"at", "actor", "pull", "commit"}:
        raise ShipmillError(f"the item cache holds a close that is no record: {record!r}")
    at = None if record["at"] is None else moment(record["at"], "close time")
    return CloseEvent(at, record["actor"], record["pull"], record["commit"])


def bool_of(value: object, what: str) -> bool:
    if not isinstance(value, bool):
        raise ShipmillError(f"the item cache's {what} is no true or false: {value!r}")
    return value


# Spec 160 part 3: a body's or comment's place among its item's texts rows; the body's is 0, a
# comment's its place among the comments counted from 1, so the rows read back in order
BODY_SEQ = 0
MALFORMED = "malformed"  # a marks row's kind for a malformed line, which no marker kind is named


@dataclass(frozen=True, slots=True)
class Text:
    """Spec 160 part 3: one texts row with its marks rows: a comment's databaseId (None for the
    body, or where the read gave none), its native facts, whether it is shipmill's own, and its
    markers, malformed lines and a hash of each ask it names"""

    id: int | None
    author: Author
    at: dt.datetime
    edited: dt.datetime | None
    own: bool
    marks: tuple[Marker, ...]
    malformed: tuple[Malformed, ...]
    asks: tuple[str, ...] = ()

    @property
    def body(self) -> TextFacts:
        return TextFacts(CommentRef(None), self.author, self.at, self.edited, self.own, self.marks, self.malformed)

    @property
    def remark(self) -> Remark:
        return Remark(self.author, self.at, self.own, self.id, self.edited, self.marks, self.malformed, self.asks)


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
        places.append((n, Text(c.id, c.author, c.at, c.edited, c.agent, c.marks, c.malformed, c.asks)))
    for seq, text in places:
        name = BODY if seq == BODY_SEQ else None if text.id is None else str(text.id)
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
                json.dumps(text.asks),
            )
        )
        for mark in text.marks:
            if mark.spot is None:
                raise ShipmillError(f"{facts.ref}: a marker the cache stores was parsed from its text")
            keys = json.dumps(spelled(mark))  # in its line's order, as Marker.unknown keeps it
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
            raise ShipmillError(f"the item cache's marks row of {mark['item']} was read for {item}")
        by_text.setdefault(int(mark["seq"]), []).append(mark)
    for row in texts:
        if row["item"] != item:
            raise ShipmillError(f"the item cache's texts row of {row['item']} was read for {item}")
        seq = int(row["seq"])
        name = row["text"]
        body = seq == BODY_SEQ
        if body != (name == BODY):
            raise ShipmillError(f"the item cache's texts row {item} {seq} names {name!r}")
        comment = None if body or name is None else CommentRef.parse(str(name)).id
        author = Author(
            row["login"],
            Association(row["association"]),
            bool_of(bool(row["bot"]) if row["bot"] in (0, 1) else row["bot"], "bot"),
        )
        at = moment(row["at"], "text time")
        edited = None if row["edited"] is None else moment(row["edited"], "text edited time")
        own = bool_of(bool(row["shipmill"]) if row["shipmill"] in (0, 1) else row["shipmill"], "shipmill")
        asked = json.loads(row["asks"])
        if not isinstance(asked, list) or not all(isinstance(ask, str) for ask in asked):
            raise ShipmillError(f"the item cache's texts row {item} {seq} holds asks {asked!r}")
        asks = tuple(asked)
        if body and asks:
            raise ShipmillError(f"the item cache's texts row {item} {seq} is a body that names asks")
        markers: list[Marker] = []
        malformed: list[Malformed] = []
        for mark in sorted(by_text.pop(seq, []), key=lambda m: int(m["line"])):
            keys = json.loads(mark["keys"])
            if not isinstance(keys, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in keys.items()
            ):
                raise ShipmillError(f"the item cache's marks row {item} {seq} {mark['line']} holds keys {keys!r}")
            if mark["kind"] == MALFORMED:
                malformed.append(Malformed(int(mark["line"]), keys["why"]))
                continue
            spot = MarkSpot(int(mark["line"]), bool(mark["head"]), author, at)
            markers.append(typed(str(mark["kind"]), keys, repo, spot))
        found[seq] = Text(comment, author, at, edited, own, tuple(markers), tuple(malformed), asks)
    if by_text:
        raise ShipmillError(f"the item cache holds marks rows of {item} with no text: {sorted(by_text)}")
    return found


def encode(facts: ItemFacts, read_at: dt.datetime, written_at: dt.datetime | None = None) -> Encoded:
    """Spec 158: an item's facts as its rows (Encoded); written_at, #4040: when shipmill's own write changed them
    after read_at, None for facts as read"""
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
        "blocking": [str(r) for r in facts.blocking],  # S-165-4
        "pull": None
        if pull is None
        else {
            "head": pull.head,
            "base": pull.base,
            "draft": pull.draft,
            "merge": pull.merge.value,
            "rollup": None if pull.rollup is None else pull.rollup.value,
            "fork": pull.fork,
            "serves": list(pull.serves),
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
        "written_at": None if written_at is None else stamp(written_at),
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
        raise ShipmillError(f"the item cache's row {row.get('key')} doesn't parse: {error!r}") from error


def parsed(
    row: Mapping[str, Any],
    links: Sequence[Mapping[str, Any]],
    texts: Sequence[Mapping[str, Any]],
    marks: Sequence[Mapping[str, Any]],
) -> Known:
    rest = json.loads(row["facts"])
    ref = ItemRef.parse(rest["ref"])
    if key(ref) != row["key"]:
        raise ShipmillError(f"the item cache's row {row['key']} holds the facts of {ref}")
    by_kind: dict[LinkKind, list[tuple[int, ItemRef]]] = {k: [] for k in LinkKind}
    for link in links:
        target = ItemRef.parse(link["dst_ref"])
        if key(target) != link["dst"]:
            raise ShipmillError(f"the item cache's link to {link['dst']} names {target}")
        by_kind[LinkKind(link["kind"])].append((int(link["seq"]), target))
    ordered = {k: tuple(r for _, r in sorted(v, key=lambda p: p[0])) for k, v in by_kind.items()}
    if len(ordered[LinkKind.PARENT]) > 1:
        raise ShipmillError(f"the item cache holds two parents of {ref}")
    pull = rest["pull"]
    author = rest["author"]
    read = texts_of(row["key"], ref.repo, texts, marks)
    places = sorted(set(read) - {BODY_SEQ})
    if places != list(range(1, len(places) + 1)):
        raise ShipmillError(
            f"the item cache's row {row['key']} holds texts rows {sorted(read)}, its comments out of order"
        )
    comments = tuple(read[n].remark for n in places)
    if len(comments) != rest["comment_count"]:
        raise ShipmillError(
            f"the item cache's row {row['key']} holds {len(comments)} comments' texts rows,"
            f" its facts say {rest['comment_count']}"
        )
    body = read.get(BODY_SEQ)
    facts = ItemFacts(
        ref,
        Kind(row["kind"]),
        open=bool_of(bool(row["open"]) if row["open"] in (0, 1) else row["open"], "open"),
        title=row["title"],
        updated_at=row["updated_at"],
        closed_at=row["closed_at"],
        project=None if row["project"] is None else ItemRef.parse(row["project"]),
        waits_on=ordered[LinkKind.WAITS_ON],
        parent=ordered[LinkKind.PARENT][0] if ordered[LinkKind.PARENT] else None,
        children=ordered[LinkKind.CHILD],
        closes=ordered[LinkKind.CLOSES],
        labels=Labels.of(LabelName(n) for n in rest["labels"]),
        author=None if author is None else author_of(author),
        comments=comments,
        pull=None
        if pull is None
        else PullFacts(
            pull["head"],
            pull["base"],
            bool_of(pull["draft"], "draft"),
            MergeState(pull["merge"]),
            None if pull["rollup"] is None else Rollup(pull["rollup"]),
            bool_of(pull["fork"], "fork"),
            tuple(text_of(goal, "a pull request's goal") for goal in pull["serves"]),
        ),
        blocked_by=tuple(ItemRef.parse(r) for r in rest["blocked_by"]),
        pulls=tuple(pull_of(p) for p in rest["pulls"]),
        assignees=tuple(rest["assignees"]),
        milestone=rest["milestone"],
        closed_as=None if rest["closed_as"] is None else Closed(rest["closed_as"]),
        close=close_of(rest["close"]),
        child_count=rest["child_count"],
        body=None if body is None else body.body,
        blocking=tuple(ItemRef.parse(r) for r in rest["blocking"]),
    )
    # #4040: a row with no written_at, one a read wrote or one of a record without the column, is as read
    written = dict(row).get("written_at")  # a sqlite3.Row's `in` reads its values, not its columns
    return Known(facts, moment(row["read_at"], "read_at"), None if written is None else moment(written, "written_at"))


TABLES = (
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS items (key TEXT PRIMARY KEY, repo TEXT NOT NULL, kind TEXT NOT NULL,"
    " open INTEGER NOT NULL, title TEXT, updated_at TEXT, closed_at TEXT, project TEXT,"
    " read_at TEXT NOT NULL, written_at TEXT, facts TEXT NOT NULL, login TEXT, extraction INTEGER NOT NULL)",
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
    # text, a hash of each ask a question names (S-160-18), and their markers, typed on
    # read through model.MARKS; seq orders an item's texts (the body 0, its comments from 1), and text is
    # a comment's databaseId or body
    "CREATE TABLE IF NOT EXISTS texts (item TEXT NOT NULL, seq INTEGER NOT NULL, text TEXT, login TEXT NOT NULL,"
    " association TEXT NOT NULL, bot INTEGER NOT NULL, at TEXT NOT NULL, edited TEXT, shipmill INTEGER NOT NULL,"
    " asks TEXT NOT NULL,"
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


def listing_key(repo: str) -> str:
    """D-211: the `answers` key of a repo's kept listing; a new shape of the record takes a new
    version, so a cache never decodes a record of another shape"""
    return json.dumps({"listing": repo.casefold(), "v": LISTING_VERSION}, sort_keys=True)


def listing_record(listing: Listing) -> str:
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
                    "opened": None if i.opened is None else i.opened.isoformat(),
                    "conflicts": i.conflicts,
                    "author": None
                    if i.author is None
                    else {"login": i.author.login, "association": i.author.association.value, "bot": i.author.bot},
                }
                for _, i in sorted(listing.items.items())
            ],
        },
        sort_keys=True,
    )


def text_of(value: object, what: str) -> str:
    """A kept record's text field, refused when it is no text"""
    if not isinstance(value, str):
        raise ShipmillError(f"{what} is text, got {value!r}")
    return value


def whole_of(value: object, what: str) -> int:
    """A kept record's whole number, refused when it is no int (a bool included)"""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ShipmillError(f"{what} is a whole number, got {value!r}")
    return value


def fields_of(record: object, names: frozenset[str], what: str) -> dict[str, object]:
    """A kept record's object holding exactly the named keys"""
    if not isinstance(record, dict) or set(record) != names:
        raise ShipmillError(f"{what} holds the keys {sorted(names)}, got {record!r}"[:200])
    return record


LISTING_KEYS = frozenset({"default", "items"})
HEAD_KEYS = frozenset({"branch", "commit", "rollup"})
LISTED_KEYS = frozenset(
    {"number", "kind", "title", "updated", "labels", "blockers", "head", "rollup", "branch", "fork"}
    | {"opened", "conflicts", "author"}
)
AUTHOR_KEYS = frozenset({"login", "association", "bot"})
BLOCKER_KEYS = frozenset({"repo", "number", "closed", "closed_at", "source"})


def listing_of(text: str) -> Listing:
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
            default = BaseHead(
                text_of(h["branch"], "a kept default head's branch"),
                text_of(h["commit"], "a kept default head's commit"),
                None if rollup is None else Rollup(rollup),
            )
        rows = found["items"]
        if not isinstance(rows, list):
            raise ShipmillError(f"a kept listing's items are a list, got {rows!r}"[:200])
        items: dict[int, Listed] = {}
        for row in rows:
            i = fields_of(row, LISTED_KEYS, "a kept listed item")
            kept_blockers, labels = i["blockers"], i["labels"]
            if not isinstance(kept_blockers, list) or not isinstance(labels, list):
                raise ShipmillError(f"a kept listed item's blockers and labels are lists, got {row!r}"[:200])
            blockers = []
            for record in kept_blockers:
                b = fields_of(record, BLOCKER_KEYS, "a kept blocker")
                blockers.append(
                    Blocker(
                        text_of(b["repo"], "a kept blocker's repo"),
                        whole_of(b["number"], "a kept blocker's number"),
                        bool_of(b["closed"], "a kept blocker's closed"),
                        None if b["closed_at"] is None else moment(b["closed_at"], "a kept blocker's closed_at"),
                        Source(text_of(b["source"], "a kept blocker's source")),
                    )
                )
            rollup = optional(i["rollup"], "a kept listed item's rollup")
            author = None
            if i["author"] is not None:
                a = fields_of(i["author"], AUTHOR_KEYS, "a kept listed item's author")
                author = Author(
                    text_of(a["login"], "a kept author's login"),
                    Association(text_of(a["association"], "a kept author's association")),
                    bool_of(a["bot"], "whether a kept author is a bot"),
                )
            listed = Listed(
                whole_of(i["number"], "a kept listed item's number"),
                Kind(text_of(i["kind"], "a kept listed item's kind")),
                text_of(i["title"], "a kept listed item's title"),
                moment(i["updated"], "a kept listing's updated"),
                Labels.of([text_of(n, "a kept label") for n in labels]),
                tuple(blockers),
                optional(i["head"], "a kept listed item's head"),
                None if rollup is None else Rollup(rollup),
                optional(i["branch"], "a kept listed item's branch"),
                bool_of(i["fork"], "a kept listing's fork"),
                None if i["opened"] is None else moment(i["opened"], "a kept listed item's opened"),
                None if i["conflicts"] is None else bool_of(i["conflicts"], "a kept listed item's conflicts"),
                author,
            )
            items[listed.number] = listed
    except (ValueError, ShipmillError) as error:
        raise ShipmillError(f"the item cache's kept listing doesn't parse: {error}") from error
    return Listing(items, default)


def goal_key(ref: ItemRef) -> str:
    """A goal row's key: its ref's one string form, the repo folded as ItemRef compares it"""
    if ref.goal is None:
        raise ShipmillError(f"{ref} is no goal: a goal row is keyed by owner/name G-n")
    return f"{ref.key[0]} {ref.goal}"


def goal_record(goal: GoalFacts) -> dict[str, object]:
    end = None if goal.end is None else {"on": goal.end.on.isoformat(), "reason": goal.end.reason}
    return {"ref": str(goal.ref), "text": goal.text, "end": end, "by": goal.by, "past": goal.past}


def goal_end_of(record: object) -> GoalEnd | None:
    """A goal row's end, its typed fields as `goal_record` wrote them: its date and its reason
    (null for met)"""
    if record is None:
        return None
    if not isinstance(record, dict) or set(record) != {"on", "reason"}:
        raise ValueError(f"a goal's end is its on and reason, got {record!r}")
    on, reason = record["on"], record["reason"]
    if not isinstance(on, str) or not (reason is None or isinstance(reason, str)):
        raise ValueError(f"a goal's end is a date and a reason or null, got {record!r}")
    return GoalEnd(dt.date.fromisoformat(on), reason)


def goal_of(text: str) -> GoalFacts:
    """A goal row's facts, strictly: a row this schema didn't write is refused"""
    record = json.loads(text)
    if not isinstance(record, dict) or set(record) != {"ref", "text", "end", "by", "past"}:
        raise ShipmillError(f"a goal row's facts are its ref, text, end, by and past, got {text[:80]!r}")
    try:
        ref, end = ItemRef.parse(str(record["ref"]), goals=True), goal_end_of(record["end"])
        return GoalFacts(ref, record["text"], end, record["by"], record["past"])
    except (ValueError, ShipmillError) as exc:
        raise ShipmillError(f"a goal row's facts are malformed: {exc}") from None


def insert(db: sqlite3.Connection, encoded: Encoded, identity: Mapping[str, object]) -> None:
    """An item's rows, its links, texts and marks, written as `Cache.write` writes them"""
    row = {**encoded.row, **identity}
    columns = ", ".join(row)
    db.execute(f"INSERT OR REPLACE INTO items ({columns}) VALUES ({', '.join('?' for _ in row)})", tuple(row.values()))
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


def follow(listing: Listing, repo: str, changes: Sequence[Change]) -> Listing | None:
    """S-158-35: a repo's kept listing once shipmill's own writes moved it: a close takes the item
    out of the open set and marks it closed in every entry whose blockers name it, labels move with
    the item's entry, a filed issue enters the open set, a blocked-by link or unlink moves its
    waiting entry's blockers; None, so the listing is dropped and listed again, where a change
    lacks a fact the listing needs: a close with no time, a reopen, a filed item with no
    `updatedAt`, a pull request, a comment that records a wait or any text written on an
    issue with a blocker its marks give, which may move them, a link of such an issue, and a
    link to a blocker the listing doesn't hold open, whose state it can't say"""
    items = dict(listing.items)
    for change in changes:
        own = change.ref.repo.casefold() == repo
        if isinstance(change, Reopened):
            if own:
                return None
        elif isinstance(change, ItemClosed):
            if change.at is None:
                return None
            if own:
                items.pop(change.ref.number, None)
            items = {n: closed_blocker(i, change.ref, change.at) for n, i in items.items()}
        elif isinstance(change, (Commented, CommentEdited, Rewritten)) and own:
            waiting = items.get(change.ref.number)
            said = None if isinstance(change, Rewritten) else waits_on(change.body, change.ref.repo)
            if waiting is not None and waiting.kind is Kind.ISSUE and (waiting.recorded or said is not None):
                return None  # its marks give a blocker, which a comment or its body may move
        elif isinstance(change, Labelled) and own and change.ref.number in items:
            entry = items[change.ref.number]
            items[change.ref.number] = dataclasses.replace(entry, labels=change.on(entry.labels))
        elif isinstance(change, Created) and own:
            if change.kind is not Kind.ISSUE or change.updated is None:
                return None
            items[change.ref.number] = Listed(
                change.ref.number, Kind.ISSUE, change.title, change.updated, change.labels
            )
        elif isinstance(change, (Linked, Unlinked)) and own and change.kind is LinkKind.WAITS_ON:
            waiting = items.get(change.ref.number)
            if waiting is None:
                continue
            if waiting.kind is not Kind.ISSUE or waiting.recorded:
                return None  # a wait that a comment or the body records, which the link may stand in for
            other = (change.other.repo.casefold(), change.other.number)
            kept = tuple(b for b in waiting.blockers if (b.repo.casefold(), b.number) != other)
            if isinstance(change, Linked):
                if other[0] != repo or other[1] not in items:
                    return None  # the listing can't say whether the blocker is open (review F-4)
                kept = (*kept, Blocker(change.other.repo, change.other.number, False, None))
            items[change.ref.number] = dataclasses.replace(waiting, blockers=kept)
    return Listing(items, listing.default)


def recorded(db: sqlite3.Connection, repo: str, identity: Mapping[str, object]) -> dict[int, RecordedWaits]:
    """D-242: by number, each open issue of repo that a row of identity (S-158-31) says waits on an item no
    blocked-by relation holds"""
    found: dict[int, RecordedWaits] = {}
    rows = db.execute(
        "SELECT i.key, i.updated_at, i.facts, l.dst_ref FROM items i JOIN links l ON l.src = i.key AND l.kind = :waits"
        " WHERE i.repo = :repo AND i.open = 1 AND i.kind = :issue AND i.updated_at IS NOT NULL"
        " AND i.login IS :login AND i.extraction = :extraction ORDER BY i.key, l.seq",
        {"waits": LinkKind.WAITS_ON.value, "repo": repo.casefold(), "issue": Kind.ISSUE.value, **identity},
    )
    for item, of in itertools.groupby(rows, key=lambda row: str(row["key"])):
        links = list(of)
        blocked = {ItemRef.parse(ref) for ref in json.loads(links[0]["facts"])["blocked_by"]}
        named = (ItemRef.parse(str(row["dst_ref"])) for row in links)
        if waits := tuple(ref for ref in named if ref not in blocked):
            updated = dt.datetime.fromisoformat(str(links[0]["updated_at"]))
            found[ItemRef.parse(item).number] = RecordedWaits(updated, waits)
    return found


def closed_blocker(entry: Listed, closed: ItemRef, at: dt.datetime) -> Listed:
    """entry with each of its blockers that names closed marked closed at at"""
    name = (closed.repo.casefold(), closed.number)
    if not any((b.repo.casefold(), b.number) == name for b in entry.blockers):
        return entry
    blockers = tuple(
        dataclasses.replace(b, closed=True, closed_at=at) if (b.repo.casefold(), b.number) == name else b
        for b in entry.blockers
    )
    return dataclasses.replace(entry, blockers=blockers)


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


def moved(row: Mapping[str, Any], listed: Listed, since: dt.datetime | None) -> bool:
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
