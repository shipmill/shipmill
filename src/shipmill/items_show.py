"""Spec 158, section 5: `shipmill items show N`, why an open item is not done and who moves it,
from the cached facts alone (a Reader, `docs/foundation.md`).

It asks its `model.ItemSource` for N and every item N's links reach, derives their readings with
`model.derive` from those facts, the gate's own state (`tick.json`, `handed.json`) and the clock,
and places N's holder with `model.chain`. It never runs `pr_gate.py` and never walks
(S-158-11): a pull request's verdict is the one `pr_gate.py` kept whose key still matches, from
its `model.VerdictStore` alone, with the land window applied on read (spec 159, section 5). It
imports neither `item_cache` nor `sqlite3` (S-158-24, S-159-15): the CLI's entry point builds the
SQLite adapter and hands it in, and tests hand a fake.

`--compare` runs `status --item N --json` beside it and prints where the two disagree (section 6).
"""

import datetime as dt
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from shipmill import gate, land_window, model, walk
from shipmill.errors import ReleaseError
from shipmill.item_records import note_waits
from shipmill.model import GateRecord, Holder, ItemFacts, ItemRef, Kind, Known, Unread, Walk, WalkReading
from shipmill.operations import Code, Next, Refusal

SCHEMA = 1  # S-158-15: `items show --json`'s schema
DEPTH = 20  # S-158-14: the drill's depth bound
COMPARED = ("holder", "own", "chain", "root", "clears", "walk")  # S-158-18


class ItemStore(model.ItemSource, Protocol):
    """A `model.ItemSource` that also drills: the items its stored links reach from ref (what it
    waits on, its sub-issues and the pull requests that close it, transitively, to depth), its
    parent, and the items whose links say they wait on it, one level; ref itself not among them.
    A closed item is named but not drilled through: its links keep nothing open.
    `item_cache.Cache` drills with one recursive query over its `links` (S-158-14)"""

    def drill(self, ref: ItemRef, depth: int) -> tuple[ItemRef, ...]: ...


@dataclass(frozen=True, slots=True)
class Drilled:
    """What the read path gave for N and its drill: each item's facts and read time, and each
    item it couldn't read with why"""

    root: ItemRef
    known: Mapping[ItemRef, Known]
    unread: Mapping[ItemRef, Unread]


def reached(facts: ItemFacts) -> tuple[ItemRef, ...]:
    """The items an item's own relations reach, as the drill follows them: what it waits on, its
    sub-issues, the pull requests that close it, and the items its comments' hold sentences name
    (#2947: the triage rule reads a trusted one's state among the facts it is given)"""
    holds = (r for remark in facts.comments for r in remark.holds if r != facts.ref)
    return tuple(dict.fromkeys((*facts.waits_on, *facts.children, *facts.closes, *holds)))


def drill(source: ItemStore, root: ItemRef, max_age: dt.timedelta) -> Drilled:
    """S-158-14, S-158-16: N read through the read path, then each round the items the store's
    drill reaches from N, and those the facts in hand reach that the store didn't (a read the cache
    couldn't write), read too, until a round finds none new; an item is read once"""
    known: dict[ItemRef, Known] = {}
    unread: dict[ItemRef, Unread] = {}
    asked: list[ItemRef] = [root]
    lifted: set[ItemRef] = set()  # read only as an open item's parent: its own parent isn't read
    for _ in range(DEPTH + 2):  # N, then at most DEPTH levels, then the one level that waits on it
        fresh = [r for r in dict.fromkeys(asked) if r not in known and r not in unread]
        if not fresh:
            break
        for ref, found in source.read(fresh, max_age=max_age).items():
            if isinstance(found, Unread):
                unread[ref] = found
            else:
                known[ref] = found
        if root not in known:
            break  # N itself unread: nothing to drill from
        stored = source.drill(root, DEPTH)
        # each open item's parent, one level and not drilled through: N's for its blocks line, and
        # every other's for the triage rule, which reads an issue's parent among the facts it is given
        parents = [
            k.facts.parent
            for r, k in known.items()
            if (r == root or (k.facts.open and r not in lifted)) and k.facts.parent
        ]
        reach = {root, *(r for k in known.values() if k.facts.open for r in reached(k.facts))}
        lifted.update(p for p in parents if p not in reach)
        asked = [*stored, *parents, *down(known, root, stored)]
    return Drilled(root, known, unread)


def down(known: Mapping[ItemRef, Known], root: ItemRef, stored: Sequence[ItemRef]) -> list[ItemRef]:
    """The items the facts in hand reach down from N (what it waits on, its sub-issues, the pull
    requests that close it, transitively to DEPTH through open items) that the store's drill didn't
    name, as when the cache couldn't write a read; never what N's parent or a waiter of N links to"""
    found: list[ItemRef] = []
    level, seen = [root], {root}
    for _ in range(DEPTH):
        level = [
            r for f in level if f in known and known[f].facts.open for r in reached(known[f].facts) if r not in seen
        ]
        seen.update(level)
        found += level
    named = set(stored)
    return [r for r in dict.fromkeys(found) if r not in named]


NONE_STORED = "none stored for this head and inputs"  # S-159-10


@dataclass(frozen=True, slots=True)
class ShownVerdict:
    """S-159-9, S-159-11: a stored verdict as items show gives it: its word, lines and refusals
    with the land window applied at the reader's clock, and when it was judged"""

    word: str
    lines: tuple[str, ...]
    refusals: tuple[Mapping[str, str | None], ...]
    judged_at: dt.datetime

    def record(self) -> dict[str, object]:
        return {
            "word": self.word,
            "lines": list(self.lines),
            "refusals": [dict(r) for r in self.refusals],
            "judged_at": self.judged_at.isoformat(),
        }


@dataclass(frozen=True, slots=True)
class VerdictInputs:
    """Spec 159, section 5: what items show builds a pull request's current key from beyond its
    facts and their threads' facts, each the entry point's: the store, the base branch's head with
    its rollup (the list read's for the default branch, one read for another), the policy commit
    `pr_gate.py` reads its files at for a base branch, the reader's own rules and arguments, and the
    `[land.window]` at a policy commit"""

    store: model.VerdictStore | None  # None: a source checkout, which reuses nothing (S-159-3)
    base: Callable[[ItemRef, str], model.BaseHead | None]
    policy: Callable[[str], str | None]
    rules: tuple[str, ...]
    args: tuple[str, ...]
    window: Callable[[str], land_window.LandWindow | None]


def moment_of(text: str | None) -> dt.datetime | None:
    try:
        return None if text is None else dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def current_key(
    facts: ItemFacts, source: ItemStore, inputs: VerdictInputs, max_age: dt.timedelta, known: Mapping[ItemRef, Known]
) -> model.VerdictKey | None:
    """S-159-9, S-159-10: N's key as of now, from what the read path gives: its own facts (head,
    rollup, updatedAt), the facts of each item the stored key names as a thread, the base head,
    the policy commit, and the reader's rules and arguments; None when a part can't be read"""
    pull, updated = facts.pull, moment_of(facts.updated_at)
    if pull is None or updated is None or inputs.store is None:
        return None
    named = inputs.store.threads(facts.ref)
    missing = [r for r in named if r not in known]
    read = {**known, **{r: k for r, k in source.read(missing, max_age=max_age).items() if isinstance(k, Known)}}
    threads: list[tuple[ItemRef, dt.datetime]] = []
    for ref in named:
        at = moment_of(read[ref].facts.updated_at) if ref in read else None
        if at is None:
            return None
        threads.append((ref, at))
    base = inputs.base(facts.ref, pull.base)
    if base is None or base.branch != pull.base:
        return None
    try:
        return model.VerdictKey(
            facts.ref,
            pull.head,
            pull.rollup,
            updated,
            tuple(threads),
            base,
            inputs.policy(pull.base),
            inputs.rules,
            inputs.args,
        )
    except ReleaseError:
        return None


def applied(stored: model.StoredVerdict, window: land_window.LandWindow | None, now: dt.datetime) -> ShownVerdict:
    """S-159-8: a stored verdict with the land window applied at now by `model.queued`, no GitHub
    read: a held READY reads QUEUED with the `queued:` line `pr_gate.py` would print, and READY
    once the window lets it through"""
    refusals: tuple[Mapping[str, str | None], ...] = tuple(
        {"code": r.code, "rule": r.rule, "message": r.message, "fix": r.fix, "next": r.next} for r in stored.refusals
    )
    lines = model.queued(land_window.at(window, stored.last_held_merge, now), stored.held, now) if window else ()
    if stored.word != "READY" or not lines:
        return ShownVerdict(stored.word, stored.lines, refusals, stored.judged_at)
    first = stored.lines[0].replace(" READY ", f" {model.QUEUED} ", 1)
    codes = {model.Hold.CLOSED: Code.WINDOW_CLOSED, model.Hold.SPACING: Code.WINDOW_SPACING}
    held = tuple(Refusal(codes[line.hold], line.text, None, Next.GATE).as_dict() for line in lines)
    shown = (first, *stored.lines[1:], *(f"  queued: {line.text}" for line in lines))
    return ShownVerdict(model.QUEUED, shown, refusals + held, stored.judged_at)


def stored_verdict(
    facts: ItemFacts,
    source: ItemStore,
    inputs: VerdictInputs,
    max_age: dt.timedelta,
    known: Mapping[ItemRef, Known],
    now: dt.datetime,
) -> ShownVerdict | None:
    """Section 5: N's stored verdict whose key matches its current key part for part, the window
    applied; None otherwise, never an old one. It runs no `pr_gate.py` and writes no verdict"""
    key = current_key(facts, source, inputs, max_age, known)
    found = None if key is None or inputs.store is None else inputs.store.get(facts.ref, key)
    if found is None or key is None:
        return None
    try:
        window = inputs.window(key.policy) if key.policy is not None else None
    except ReleaseError:  # a window pr_gate.py couldn't read either gave no verdict there
        return None
    return applied(found, window, now)


@dataclass(frozen=True, slots=True)
class Shown:
    """S-158-14, S-158-15: N's answer: its facts, its reading placed through its chain, the open
    items that wait on it, the links the read path couldn't read, and the cache's ages"""

    facts: ItemFacts
    read_at: dt.datetime
    reading: model.Reading | None  # None for a closed item
    placement: model.Placement | None
    walked_at: dt.datetime | None  # the last tick's time, when it walked N
    listed_at: dt.datetime | None
    fresh: bool
    waiters: tuple[ItemRef, ...]
    unread: tuple[Unread, ...]
    now: dt.datetime
    read_only: str | None = None  # S-158-12: why the cache opened read-only; None when it writes
    verdict: ShownVerdict | None = None  # S-159-9: the stored verdict whose key matches, the window applied
    verdicts: bool = False  # S-159-10: N is an open pull request whose verdict was looked up

    def record(self) -> dict[str, object]:
        """`--json`: schema, the item (its facts and what was derived), and the cache's ages"""
        facts, reading, placement = self.facts, self.reading, self.placement
        derived: dict[str, object] = {
            "state": None if reading is None else reading.item.state,
            "note": None if reading is None else reading.item.note,
            "row": None if reading is None else reading.item.row,
            "holder": None if placement is None else placement.holder.value,
            "own": None if reading is None else reading.own.value,
            "chain": [] if placement is None else list(placement.chain),
            "root": None if placement is None else f"#{placement.root}",
            "clears": None if placement is None else placement.clears,
            "walk": None if reading is None or reading.walk is None else reading.walk.value,
            "reason": None if reading is None else reading.reason,
            "until": None if reading is None else reading.until,
            "session": None if reading is None else reading.session,
            "blocks": [str(r) for r in self.waiters],
            "unread": [{"ref": str(u.ref), "why": u.why} for u in self.unread],
            "unknown": list(unknown(facts)),
            "verdict": None if self.verdict is None else self.verdict.record(),  # S-159-11
        }
        return {
            "schema": SCHEMA,
            "item": {"facts": facts_record(facts), **derived},
            "cache": {
                "read_at": self.read_at.isoformat(),
                "walked_at": None if self.walked_at is None else self.walked_at.isoformat(),
                "listed_at": None if self.listed_at is None else self.listed_at.isoformat(),
                "fresh": self.fresh,
                "read_only": self.read_only,
            },
        }

    def lines(self) -> list[str]:
        """The text: N's heading, state, holder and own, chain and root with what clears it, what
        waits on it, each unread link, its walk reading of the last tick, then `cache:`"""
        facts, reading, placement = self.facts, self.reading, self.placement
        home = facts.ref.repo
        title = f" {facts.title}" if facts.title else ""
        lines = [f"#{facts.number}{title} ({facts.kind.value}, {'open' if facts.open else 'closed'})"]
        if reading is None or placement is None:
            lines.append(f"  state:   closed {facts.closed_at or ''}".rstrip())
        else:
            state = reading.item.state or reading.item.row or "no row"
            lines.append(f"  state:   {state}")
            lines.append(f"  holder:  {placement.holder.value} (own {reading.own.value})")
            if placement.chain:
                chain = " -> ".join(f"#{n}" for n in placement.chain)
                clears = f": {placement.clears}" if placement.clears else ""
                lines.append(f"  chain:   {chain}; root #{placement.root}{clears}")
            else:
                lines.append(f"  clears:  {placement.clears or 'nothing named'}")
        if self.waiters:
            lines.append(f"  blocks:  {', '.join(r.shown(home) for r in self.waiters)}")
        lines.extend(f"  link:    {u.ref.shown(home)}: unread: {u.why}" for u in self.unread)
        lines.extend(f"  unknown: {said}" for said in unknown(facts))
        if self.verdict is not None:  # S-159-9: as pr_gate.py printed it, the window applied now
            judged = ago(self.now - self.verdict.judged_at)
            lines.append(f"  verdict: {self.verdict.word} (stored, judged {judged})")
            lines.extend(f"    {line}" for line in self.verdict.lines)
        elif self.verdicts:  # S-159-10: never an old one
            lines.append(f"  verdict: {NONE_STORED}")
        lines.append(f"  walk:    {self.walk_text()}")
        lines.append(f"  cache:   {self.cache_text()}")
        return lines

    def walk_text(self) -> str:
        reading = self.reading
        if reading is None or reading.walk is None:
            why = "" if reading is None or reading.reason is None else f" ({reading.reason})"
            return f"not walked: no tick read it since {stamp(self.read_at)}{why}"
        reason = "" if reading.reason is None else f": {reading.reason}"
        return f"{reading.walk.value}{reason}"

    def cache_text(self) -> str:
        """`read 4 min ago; walked 4 min ago (tick 12:03 UTC)`, or `not walked`, and `fresh`"""
        read = "read now (--fresh)" if self.fresh else f"read {ago(self.now - self.read_at)}"
        if self.walked_at is None:
            walked = "not walked"
        else:
            walked = f"walked {ago(self.now - self.walked_at)} (tick {self.walked_at.strftime('%H:%M')} UTC)"
        held = "" if self.read_only is None else f"; read-only: {self.read_only}"
        return f"{read}; {walked}{held}"


def unknown(facts: ItemFacts) -> tuple[str, ...]:
    """S-160-2: each marker of the item's texts that a newer shipmill wrote, a kind or keys this
    registry doesn't know, named by its text and line: the readers leave it out"""
    texts: list[tuple[str, tuple[model.Marker, ...]]] = []
    if facts.body is not None:
        texts.append(("body", facts.body.marks))
    texts += [
        (f"comment {c.id}" if c.id is not None else f"comment {n}", c.marks) for n, c in enumerate(facts.comments, 1)
    ]
    return tuple(
        f"{where} line {mark.spot.line if mark.spot else '?'}: {mark.shown}"
        for where, marks in texts
        for mark in marks
        if not mark.known or mark.unknown
    )


def stamp(at: dt.datetime) -> str:
    return at.strftime("%Y-%m-%d %H:%M UTC")


def ago(age: dt.timedelta) -> str:
    """An age in its largest whole unit: `now`, `4 min ago`, `3 h ago`, `2 d ago`"""
    seconds = max(0, int(age.total_seconds()))
    if seconds < 60:
        return "now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} d ago"


def facts_record(facts: ItemFacts) -> dict[str, object]:
    """An item's facts in `--json`: its references and fields, never a comment's record"""
    return {
        "ref": str(facts.ref),
        "kind": facts.kind.value,
        "open": facts.open,
        "title": facts.title,
        "updated_at": facts.updated_at,
        "closed_at": facts.closed_at,
        "goal": None if facts.goal is None else facts.goal.goal,
        "project": None if facts.project is None else str(facts.project),
        "waits_on": [str(r) for r in facts.waits_on],
        "parent": None if facts.parent is None else str(facts.parent),
        "children": [str(r) for r in facts.children],
        "closes": [str(r) for r in facts.closes],
        "labels": [str(n) for n in facts.labels.names],
    }


def linked(readings: Sequence[model.Reading]) -> tuple[model.Reading, ...]:
    """The readings `model.chain` places: an issue counts with what its state's note says it waits
    on, as `status --item` reads it (`item_records.note_waits`): an IN_PROGRESS or AGENT_DRAFT
    one its open pull requests, a BLOCKED one its targets not closed (#2947: a hold a comment
    names, an open pull request among them). A pull request in a waiting row clears by that row,
    the row's own text being the watch's and no fact; every other reading as derived"""
    found = []
    for reading in readings:
        item = reading.item
        if item.kind is Kind.PULL and item.row is not None and not item.why:
            found.append(replace(reading, item=replace(item, why=item.row)))  # what moves it: its row
            continue
        if item.kind is not Kind.ISSUE or item.state is None:
            found.append(reading)
            continue
        named = note_waits(item.facts.ref.repo, item.state, item.note or "")
        more = tuple(r for r in named if r not in item.facts.waits_on and r != item.facts.ref)
        if not more:
            found.append(reading)
            continue
        facts = replace(item.facts, waits_on=(*item.facts.waits_on, *more))
        found.append(replace(reading, item=replace(item, facts=facts)))
    return tuple(found)


def show(
    source: ItemStore,
    ref: ItemRef,
    gate: GateRecord,
    rules: model.Rules,
    now: dt.datetime,
    max_age: dt.timedelta,
    verdicts: VerdictInputs | None = None,
) -> Shown:
    """S-158-14 to S-158-17: N's answer through the read path; a failed read of N itself raises
    a ReleaseError naming why, a failed read of a link is kept as unread. With verdicts, an open
    pull request's stored verdict whose key matches (spec 159, section 5)"""
    fresh = max_age == dt.timedelta(0)
    found = drill(source, ref, max_age)
    if ref not in found.known:
        why = found.unread[ref].why if ref in found.unread else "the read path gave nothing"
        raise ReleaseError(f"{ref} can't be read: {why}")
    known = {r: k.facts for r, k in found.known.items()}
    facts = known[ref]
    waiters = tuple(sorted(r for r, f in known.items() if f.open and r != ref and ref in f.waits_on))
    if facts.parent is not None and facts.parent in known and known[facts.parent].open:
        waiters = tuple(dict.fromkeys((*waiters, facts.parent)))  # a parent that also waits on it, once
    reading: model.Reading | None = None
    placement: model.Placement | None = None
    if facts.open:
        readings, _ = model.derive(tuple(known.values()), gate, now, rules)
        home = [r for r in linked(readings) if r.item.facts.ref.repo.casefold() == ref.repo.casefold()]
        placed = model.chain(home, ref.repo)
        reading = next(r for r in home if r.number == ref.number)
        placement = placed[ref.number]
    walked_at = gate.at if gate.at is not None and reading is not None and reading.walk is not None else None
    unread = tuple(found.unread[r] for r in sorted(found.unread))
    looked = verdicts is not None and facts.open and facts.kind is Kind.PULL
    verdict = stored_verdict(facts, source, verdicts, max_age, found.known, now) if looked and verdicts else None
    return Shown(
        facts,
        found.known[ref].read_at,
        reading,
        placement,
        walked_at,
        source.listed_at(ref.repo),
        fresh,
        waiters,
        unread,
        now,
        verdict=verdict,
        verdicts=looked,
    )


# -- the gate's own state: tick.json's walk readings, handed.json's hands (S-158-8) ----------------


def walk_reading(record: Mapping[str, object]) -> WalkReading | None:
    """A tick record's walk reading of one item (spec 149's `items`), None for one that tick didn't
    walk; a record this release can't read is refused"""
    from shipmill.start import Clause  # model types it by name alone

    walk = record.get("walk")
    if walk is None:
        return None
    if not isinstance(walk, str) or walk not in set(Walk):
        raise ReleaseError(f"tick.json: an item's walk is one of the walk's statuses, got {walk!r}")
    own, reason, until, session = (record.get(k) for k in ("own", "reason", "until", "session"))
    if not isinstance(own, str) or own not in set(Holder):
        raise ReleaseError(f"tick.json: an item's own holder is a holder, got {own!r}")
    for name, value in (("reason", reason), ("until", until), ("session", session)):
        if value is not None and not isinstance(value, str):
            raise ReleaseError(f"tick.json: an item's {name} is text or null, got {value!r}")
    clause = None
    if Walk(walk) is Walk.HELD:
        said = record.get("clause")
        if not isinstance(said, str) or said not in set(Clause):
            raise ReleaseError(f"tick.json: a held item names its clause, got {said!r}")
        clause = model.ClauseHold(Clause(said))
    try:
        at = None if until is None else dt.datetime.fromisoformat(str(until))
    except ValueError:
        raise ReleaseError(f"tick.json: an item's until is an ISO time, got {until!r}") from None
    if at is not None and at.tzinfo is None:
        raise ReleaseError(f"tick.json: an item's until carries its offset, got {until!r}")
    at = None if at is None else at.astimezone(dt.UTC)
    return WalkReading(
        Walk(walk),
        reason if isinstance(reason, str) else None,
        Holder(own),
        at,
        session if isinstance(session, str) else None,
        clause,
    )


def gate_record(state: Path, repo: str, own_repo: bool) -> GateRecord:
    """S-158-8: the gate's own state of repo from its state folder: the last tick's time and walk
    readings (tick.json's `items`) and its hands (handed.json's subjects); empty for a repo the
    folder's gate doesn't tick (own_repo false) and before any tick"""
    if not own_repo:
        return GateRecord()

    tick = gate.load_tick(state / gate.TICK)
    walked: dict[ItemRef, WalkReading] = {}
    if tick is not None and tick.items is not None:
        records = tick.items.get(walk.ITEMS)
        if not isinstance(records, list):
            raise ReleaseError(f"{state / gate.TICK}: items is a list of records")
        for record in records:
            number = record.get("number") if isinstance(record, dict) else None
            if isinstance(number, bool) or not isinstance(number, int) or number < 1:
                raise ReleaseError(f"{state / gate.TICK}: an item record names its number, got {record!r}")
            found = walk_reading(record)
            if found is not None:
                walked[ItemRef(repo, number)] = found
    handed: dict[ItemRef, dt.datetime] = {}
    for key, hand in walk.Handed.load(state / walk.HANDED).hands.items():
        if walk.SUBJECT_KEY.fullmatch(key) is not None:
            number = ItemRef(repo, int(key.rsplit("#", 1)[1]))
            handed[number] = max(handed.get(number, hand.at), hand.at).astimezone(dt.UTC)
    return GateRecord(None if tick is None else tick.at.astimezone(dt.UTC), walked, handed)


# -- --compare: `status --item N --json` beside it (section 6) -------------------------------------

type StatusRun = Callable[[ItemRef], Mapping[str, object]]  # status --item N --json's object


# status --item's clears of a waiting item: its state or row, then `: ` and the text, if any
HEADED = re.compile(r"(?P<head>[A-Z][A-Z_]*(?: [A-Z][A-Z_]*)?)(?:: (?P<text>.*))?", re.DOTALL)


def same_clears(mine: object, theirs: object) -> bool:
    """#2947: whether items show's clears says what status --item's does. status --item heads a
    waiting item's with its state or row (`WITH_PERSON: with @a since ...`); items show gives an
    issue's note alone and a pull request's row alone, as its facts hold no row's text. So they
    agree when equal, or when items show's is the head or the text of status --item's"""
    if mine == theirs:
        return True
    if not isinstance(mine, str) or not isinstance(theirs, str):
        return False
    headed = HEADED.fullmatch(theirs)
    return headed is not None and mine in (headed["head"], headed["text"] or "")


def compared(shown: Mapping[str, object], status: Mapping[str, object]) -> list[str]:
    """S-158-18: one `compare:` line per field of COMPARED where items show and status --item
    disagree on N, or `compare: same`; their clears agree as same_clears reads them (#2947)"""
    lines = []
    for name in COMPARED:
        mine, theirs = shown.get(name), status.get(name)
        if mine != theirs and not (name == "clears" and same_clears(mine, theirs)):
            lines.append(f"compare: {name}: items show {json.dumps(mine)}, status --item {json.dumps(theirs)}")
    return lines or ["compare: same"]
