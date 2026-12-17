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

from shipmill import (
    cli_command,
    command_marks,
    gate,
    item_list,
    item_marks,
    label_registry,
    land_window,
    model,
    plan_marks,
    product,
    readings,
    thread_marks,
    walk,
)
from shipmill.errors import ReleaseError
from shipmill.item_records import note_waits
from shipmill.model import GateRecord, Holder, ItemFacts, ItemRef, Kind, Known, Unread, Walk, WalkReading
from shipmill.operations import Next, Refusal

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
    holds = (r for refs in command_marks.remark_holds(facts.comments).values() for r in refs if r != facts.ref)
    return tuple(dict.fromkeys((*facts.waits_on, *facts.children, *facts.closes, *holds)))


def drill(source: ItemStore, root: ItemRef, max_age: dt.timedelta, list_age: dt.timedelta | None = None) -> Drilled:
    """S-158-14, S-158-16: N read through the read path, then each round the items the store's
    drill reaches from N, and those the facts in hand reach that the store didn't (a read the cache
    couldn't write), read too, until a round finds none new; an item is read once. S-161 section
    4: with list_age, a repo the drill reaches is list-read when its last list read is older (N's
    own repo was list-read by this call first); without it `list_age` is `max_age`, as spec 158
    read"""
    known: dict[ItemRef, Known] = {}
    unread: dict[ItemRef, Unread] = {}
    asked: list[ItemRef] = [root]
    lifted: set[ItemRef] = set()  # read only as an open item's parent: its own parent isn't read
    for _ in range(DEPTH + 2):  # N, then at most DEPTH levels, then the one level that waits on it
        fresh = [r for r in dict.fromkeys(asked) if r not in known and r not in unread]
        if not fresh:
            break
        ages = {} if list_age is None else {"list_age": list_age}
        for ref, found in source.read(fresh, max_age=max_age, **ages).items():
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


def with_parents(
    source: model.ItemSource,
    known: Mapping[ItemRef, Known],
    unread: Mapping[ItemRef, Unread],
    max_age: dt.timedelta,
    list_age: dt.timedelta | None = None,
) -> tuple[dict[ItemRef, Known], dict[ItemRef, Unread]]:
    """#3062: the facts in hand with the parent of each open item among them read too, and that
    parent's parent in turn, to DEPTH: the triage rules derive every open issue given them and
    read its parent among the facts, so a parent the drill read only as a parent (a project head
    above N, whose own parent is its goal's issue) brings its own. A parent is read, never drilled
    through: its waits, sub-issues and closers are not followed"""
    found, missed = dict(known), dict(unread)
    ages = {} if list_age is None else {"list_age": list_age}
    for _ in range(DEPTH):
        asked = [
            p
            for p in dict.fromkeys(k.facts.parent for k in found.values() if k.facts.open and k.facts.parent)
            if p is not None and p not in found and p not in missed
        ]
        if not asked:
            break
        for ref, got in source.read(asked, max_age=max_age, **ages).items():
            if isinstance(got, Unread):
                missed[ref] = got
            else:
                found[ref] = got
    return found, missed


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
    """A fact's time; None when the fact has none, and a text that is no time refused (#3076 F-5)"""
    try:
        return None if text is None else dt.datetime.fromisoformat(text)
    except ValueError:
        raise ReleaseError(f"the item cache holds the time {text!r}, which doesn't parse") from None


def current_key(
    facts: ItemFacts, source: ItemStore, inputs: VerdictInputs, max_age: dt.timedelta, known: Mapping[ItemRef, Known]
) -> model.VerdictKey | None:
    """S-159-9, S-159-10: N's key as of now, from what the read path gives: its own facts (head,
    rollup, updatedAt), the facts of each item the stored key names as a thread, the base head,
    the policy commit, and the reader's rules and arguments; None when a part isn't there, and a
    ReleaseError naming what failed when a read of one fails (#3076 F-5)"""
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
    number, word, rest = (stored.lines[0].split(" ", 2) + ["", ""])[:3]
    if stored.word != "READY" or not lines or word != "READY":
        return ShownVerdict(stored.word, stored.lines, refusals, stored.judged_at)
    first = f"{number} {model.QUEUED} {rest}"  # pr_gate.py's first line: `#N <word> state=...`
    held = tuple(Refusal(land_window.HOLD_CODES[line.hold], line.text, None, Next.GATE).as_dict() for line in lines)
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
    applied; None otherwise, never an old one, and a ReleaseError naming what failed when a read
    of the key or the store fails (#3076 F-5). It runs no `pr_gate.py` and writes no verdict"""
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
    bot_login: str | None = None  # D-62: the --bot-login, whose App alone writes shipmill's own text
    verdict: ShownVerdict | None = None  # S-159-9: the stored verdict whose key matches, the window applied
    verdicts: bool = False  # S-159-10: N is an open pull request whose verdict was looked up
    verdict_error: str | None = None  # S-161-5: why no verdict is shown, for a looked-up one (#3076 F-5)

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
            "unknown": list(unknown(facts, self.bot_login)),
            "verdict": None if self.verdict is None else self.verdict.record(),  # S-159-11
        }
        return {
            "schema": SCHEMA,
            "item": {"facts": facts_record(facts, self.bot_login), **derived},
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
        lines.extend(f"  unknown: {said}" for said in unknown(facts, self.bot_login))
        if self.verdict is not None:  # S-159-9: as pr_gate.py printed it, the window applied now
            judged = ago(self.now - self.verdict.judged_at)
            lines.append(f"  verdict: {self.verdict.word} (stored, judged {judged})")
            lines.extend(f"    {line}" for line in self.verdict.lines)
        elif self.verdicts:  # S-159-10: never an old one; spec 161's line, why there is none (#3076 F-6)
            lines.append(f"  verdict: {self.verdict_error}")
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


def unknown(facts: ItemFacts, bot_login: str | None = None) -> tuple[str, ...]:
    """S-160-2: each marker of the item's texts that a newer shipmill wrote, a kind or keys this
    registry doesn't know, named by its text and line: the readers leave it out. D-62: only a text
    shipmill's own by its author counts (readings.checked): where the --bot-login names the App,
    the App's, so a person who pastes the agent line and a pair of an unknown kind names none.
    Without a --bot-login the facts are named as their read extracted them"""
    app, person = readings.app_of(bot_login), readings.person_of(bot_login)

    def kept(text: model.TextFacts) -> tuple[model.Marker, ...]:
        return text.marks if bot_login is None else readings.checked(text, app, person).marks

    texts: list[tuple[str, tuple[model.Marker, ...]]] = []
    if facts.body is not None:
        texts.append(("body", kept(facts.body)))
    for n, c in enumerate(facts.comments, 1):
        text = model.TextFacts(model.CommentRef(c.id), c.author, c.at, c.edited, c.agent, c.marks, c.malformed)
        texts.append((f"comment {c.id}" if c.id is not None else f"comment {n}", kept(text)))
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


def facts_record(facts: ItemFacts, bot_login: str | None = None) -> dict[str, object]:
    """An item's facts in `--json`: its references and fields, never a comment's record; its goal
    what its body's item pair or reading says (S-160-18)"""
    goal = item_marks.goal_of(facts, bot_login)
    return {
        "ref": str(facts.ref),
        "kind": facts.kind.value,
        "open": facts.open,
        "title": facts.title,
        "updated_at": facts.updated_at,
        "closed_at": facts.closed_at,
        "goal": None if goal is None else goal.goal,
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
    bot_login: str | None = None,
    found: Drilled | None = None,
    verdicts: VerdictInputs | None = None,
) -> Shown:
    """S-158-14 to S-158-17: N's answer through the read path, or from a drill already made (with
    its parents read, `with_parents`); a failed read of N itself raises a ReleaseError naming why, a
    failed read of a link is kept as unread. With verdicts, an open pull request's stored verdict
    whose key matches (spec 159, section 5)"""
    fresh = max_age == dt.timedelta(0)
    if found is None:
        found = drill(source, ref, max_age)
        found = Drilled(ref, *with_parents(source, found.known, found.unread, max_age))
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
    verdict: ShownVerdict | None = None
    verdict_error: str | None = None
    if looked and verdicts:
        sha7 = facts.pull.head[:7] if facts.pull is not None else "?"
        try:
            verdict = stored_verdict(facts, source, verdicts, max_age, found.known, now)
        except ReleaseError as exc:  # #3076 F-5: said, never read as no verdict
            verdict_error = UNREAD_VERDICT.format(sha7=sha7, why=exc)
        if verdict is None and verdict_error is None:
            verdict_error = NOT_JUDGED.format(sha7=sha7)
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
        bot_login=bot_login,
        verdict=verdict,
        verdicts=looked,
        verdict_error=verdict_error,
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


# -- spec 161: `items show N`'s one typed answer (section 1) ----------------------------------------

type StartOf = Callable[[ItemFacts, Mapping[ItemRef, ItemFacts], dt.datetime], Mapping[str, object] | None]
type Listed = Callable[[str], item_list.Listing]

# S-130-9: the states triage_state.py --wip counts among the agents' issues in progress
IN_PROGRESS = frozenset({"IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"})
NEEDS_DECISION = "NEEDS_DECISION"  # the watch row of an item waiting on the maintainer's answer
NOT_JUDGED = "not judged at {sha7}: the gate hasn't judged it yet"  # S-161-5: no stored verdict's key matches
UNREAD_VERDICT = "unread at {sha7}: {why}"  # #3076 F-5: a read of the key or the store failed, and why
DECISION_LABEL = label_registry.NEEDS_DECISION


HOLD_LABEL = label_registry.HOLD  # D-15: an open issue so labelled holds the release and build work


@dataclass(frozen=True, slots=True)
class Limits:
    """What the start predicate reads beside the item cache: [agents] wip and questions (None:
    no key)"""

    wip: int | None = None
    questions: int | None = None


NO_LIMITS = Limits()  # no [agents] wip or questions


def held_items(record: Mapping[str, object] | None, listing: item_list.Listing, repo: str) -> tuple[ItemRef, ...]:
    """Spec 161 section 1 (#3058): the item of each clause that holds a build candidate: what each
    open hold of its start record is on (a blocker, a stack base, its spec, a revert, a vetoed pull
    request) and each open shipmill-hold issue; none for an issue that is no candidate"""
    if record is None:
        return ()
    holds = record.get("holds")
    if not isinstance(holds, list):
        raise ReleaseError(f"a start record's holds are a list, got {holds!r}")
    found = [ItemRef.parse(str(h["on"])) for h in holds if isinstance(h, dict) and h.get("state") == "open"]
    return tuple(dict.fromkeys((*found, *(ItemRef(repo, n) for n in held_of(listing)))))


def persons(facts: ItemFacts) -> bool:
    """A person's item: labelled human or role:<name> (spec 017, spec 036); its work is never the
    agents', so the wip clause never counts it (S-130-9, `triage.wip_room`)"""
    return label_registry.HUMAN in facts.labels or bool(facts.labels.prefixed(label_registry.ROLE))


def line_of(reading: model.Reading) -> model.ItemLine:
    """S-161-30, S-161-31: an item on a line of another's answer, from its own derived reading"""
    facts = reading.item.facts
    state = reading.item.state or reading.item.row
    return model.ItemLine(facts.ref, facts.kind, facts.title, state, reading.own, reading.clears or None)


def children_of(
    facts: ItemFacts, known: Mapping[ItemRef, Known], others: Mapping[ItemRef, model.Reading]
) -> tuple[model.ItemLine, ...]:
    """S-161-31: one line per open sub-issue of the issue, from its own derived reading; a closed
    one is none, and an unread one is in the answer's `unread` alone"""
    return tuple(
        line_of(others[r]) for r in dict.fromkeys(facts.children) if r in known and known[r].facts.open and r in others
    )


def held_of(listing: item_list.Listing) -> tuple[int, ...]:
    """Spec 161 section 3, D-15: the open shipmill-hold issues, live: from the repo's list read,
    which `items show` runs on every call (`list_age` 0) and which no kept answer serves"""
    return tuple(sorted(n for n, i in listing.items.items() if i.kind is Kind.ISSUE and HOLD_LABEL in i.labels))


def step_of(facts: ItemFacts, bot_login: str | None) -> str | None:
    """S-161 section 1: the step the newest hand-off pair by shipmill's own App or a D-16-trusted
    author hands over (spec 017's `step=`), None when it names none or there is no such pair"""
    bot = None if bot_login is None else bot_login.casefold()
    found = [
        r
        for r in facts.comments
        if r.opening is not None
        and r.opening.kind == thread_marks.HANDOFF
        and (r.author.association in model.TRUSTED or r.author.login.casefold() == bot)
    ]
    if not found:
        return None
    hand = thread_marks.handoff_of(max(found, key=lambda r: r.at).opening)
    return None if hand is None else hand.step


def conditions_of(
    reading: model.Reading,
    known: Mapping[ItemRef, Known],
    unread: Mapping[ItemRef, Unread],
    others: Mapping[ItemRef, model.Reading],
    held: Sequence[ItemRef] = (),
) -> tuple[model.KeptOpen, ...]:
    """S-161-24, spec 161 section 1: what keeps an open issue open: each item it waits on (its
    `waits_on` and the holds its comments name), its sub-issues and each held clause's item
    (`held`) that is open, with its own derived state, holder and what clears it, or unread with
    why; a closed one is none, and the pull requests that close it are no condition (#3058).
    It reads the issue's own facts as read: a derived reading may add the pull request an issue
    in progress waits on, for its chain"""
    read = known.get(reading.item.facts.ref)
    facts = reading.item.facts if read is None else read.facts
    if facts.kind is not Kind.ISSUE:
        return ()
    found: list[model.KeptOpen] = []
    holds = (r for refs in command_marks.remark_holds(facts.comments).values() for r in refs)
    for ref in dict.fromkeys((*facts.waits_on, *holds, *facts.children, *held)):
        if ref == facts.ref:
            continue
        if ref in unread:
            found.append(model.KeptOpen(ref, unread=unread[ref].why))
        elif ref in others:
            other = others[ref]
            state = other.item.state or other.item.row
            found.append(model.KeptOpen(ref, state, other.own, other.clears or None))
        elif ref in known and not known[ref].facts.open:
            continue
    return tuple(found)


def due_of(
    reading: model.Reading, gate_state: GateRecord, retry: dt.timedelta, start: Mapping[str, object] | None
) -> dt.datetime | None:
    """S-161 section 1: when the item's next step is due, from its derived reading alone: a
    question's answer-by, a veto window's close, a hand's retry, the walk reading's `until`, the
    earliest that applies; None when none does"""
    found: list[dt.datetime] = []
    if reading.item.answer_by is not None:
        found.append(dt.datetime.fromisoformat(reading.item.answer_by).replace(tzinfo=dt.UTC))
    if reading.until is not None:
        found.append(dt.datetime.fromisoformat(reading.until).astimezone(dt.UTC))
    handed = gate_state.handed.get(reading.item.facts.ref)
    if handed is not None and reading.walk in (Walk.HANDED, Walk.RUNNING):
        found.append(handed + retry)
    holds = start.get("holds") if start is not None else None
    for hold in holds if isinstance(holds, list) else ():
        until = hold.get("until") if isinstance(hold, dict) and hold.get("kind") == "veto" else None
        if isinstance(until, str):
            found.append(dt.datetime.fromisoformat(until).astimezone(dt.UTC))
    return min(found) if found else None


def start_answer(
    facts: ItemFacts,
    record: Mapping[str, object] | None,
    readings: Sequence[model.Reading],
    listing: item_list.Listing,
    limits: Limits,
    now: dt.datetime,
) -> model.StartAnswer:
    """S-161-4: the start predicate's answer, computed by `start.py`'s clauses alone over the
    derived readings of the repo's open set: the agents' issues in progress against [agents]
    wip, the items waiting on the maintainer's answer against [agents] questions, the list read's
    blockers, its open pull requests with their head branches and the open shipmill-hold issues.
    The claim clause holds nothing here: a claim is the gate's own lease, read by its walk"""
    from shipmill import start  # start reads claims, which read GitHub: imported when answered

    if record is None:
        return model.StartAnswer(False)
    ((_, found),) = start.parse_start({str(facts.number): dict(record)})
    here = facts.ref.repo.casefold()
    mine = [r for r in readings if r.item.facts.ref.repo.casefold() == here]
    pulls = tuple(start.OpenPull(n, i.branch, i.fork, i.asked) for n, i in listing.items.items() if i.kind is Kind.PULL)
    asked = tuple(n for n, i in listing.items.items() if i.asked)
    blockers = {n: i.blockers for n, i in listing.items.items() if i.kind is Kind.ISSUE}
    room = None
    if limits.wip is not None:
        # S-130-9, as triage.wip_room counts: agents' issues alone. The facts read no milestone, so
        # an issue OFF_MILESTONE would hide reads its IN_PROGRESS here and counts, as busy does there
        flying = sorted(
            r.number
            for r in mine
            if r.item.kind is Kind.ISSUE and r.item.state in IN_PROGRESS and not persons(r.item.facts)
        )
        room = start.Room(limits.wip, tuple(flying))
    # an issue waiting on the maintainer reads the state NEEDS_DECISION, a pull request the row
    waiting = sorted(r.number for r in mine if NEEDS_DECISION in (r.item.state, r.item.row))
    facts_read = start.gather(
        facts.ref.repo,
        pulls,
        asked,
        blockers=blockers,
        questions=limits.questions,
        waiting=waiting,
        wip=room,
        held=held_of(listing),
    )
    return model.StartAnswer(True, start.holds(start.Candidate(facts.number, found), facts_read, now))


def answer(
    source: ItemStore,
    ref: ItemRef,
    gate_state: GateRecord,
    rules: model.Rules,
    now: dt.datetime,
    max_age: dt.timedelta,
    *,
    start_of: StartOf,
    listed: Listed,
    later: dt.timedelta,
    open_age: dt.timedelta,
    limits: Limits = NO_LIMITS,
    bot_login: str | None = None,
    read_only: str | None = None,
    verdicts: VerdictInputs | None = None,
) -> model.ItemAnswer:
    """S-161-1 to S-161-8, S-161-24: N's `model.ItemAnswer`, built here alone (D-201): N's drill
    and derivation (`show`), the conditions that keep it open, its hand-off's step and the start
    predicate's answer over the repo's open set, read through the same source (no read per open
    item once their rows are kept), the last tick's walk reading or why there is none, and for an
    open pull request the stored verdict whose key matches its current key (spec 159, S-161-5),
    else why there is none. N's repo is list-read first,
    on every call (`listed`, S-161-1, S-161-6 and S-161-23); every other repo the drill reaches
    when its list read is older than `later`. The open set the start predicate counts is read
    within `open_age` ([agents] cache_days), even under --fresh, and an item of it that can't
    be read fails the answer rather than counting as absent"""
    try:
        listing = listed(ref.repo)
    except ReleaseError as exc:
        raise ReleaseError(f"{ref} can't be read: the list read of {ref.repo} failed: {exc}") from exc
    found = drill(source, ref, max_age, later)
    # #3062: each open item's parents within open_age, as the open set is read, so the rules
    # derive a parent the drill read as a parent alone with its own parent in hand
    found = Drilled(ref, *with_parents(source, found.known, found.unread, open_age, later))
    shown = show(source, ref, gate_state, rules, now, max_age, bot_login, found, verdicts)
    facts = shown.facts
    known = dict(found.known)
    reading, placement = shown.reading, shown.placement
    record = None
    readings: tuple[model.Reading, ...] = ()
    if facts.open and facts.kind is Kind.ISSUE:
        record = start_of(facts, {r: k.facts for r, k in known.items()}, now)
    if record is not None and (limits.wip is not None or limits.questions is not None):
        opened = [ItemRef(ref.repo, n) for n in sorted(listing.items)]
        for r, got in source.read(opened, max_age=open_age, list_age=later).items():
            if isinstance(got, Unread):
                raise ReleaseError(f"{ref}'s start predicate can't count the open {r}: {got.why}")
            known.setdefault(r, got)
    held = held_items(record, listing, ref.repo)
    unread = dict(found.unread)
    missing = [r for r in held if r not in known and r not in unread]
    for r, got in source.read(missing, max_age=open_age, list_age=later).items() if missing else ():
        if isinstance(got, Unread):
            unread[r] = got
        else:
            known.setdefault(r, got)
    known, unread = with_parents(source, known, unread, open_age, later)  # #3062: the open set's and held's
    all_facts = {r: k.facts for r, k in known.items()}
    if facts.open or any(r in known and known[r].facts.open for r in facts.children):
        readings, _ = model.derive(tuple(all_facts.values()), gate_state, now, rules)
    others = {r.item.facts.ref: r for r in readings}
    start = start_answer(facts, record, readings, listing, limits, now)
    walk_error = None
    until = None
    if reading is not None:
        if reading.walk is None:
            walk_error = (
                "no tick recorded" if gate_state.at is None else f"not walked by the last tick ({stamp(gate_state.at)})"
            )
        until = None if reading.until is None else dt.datetime.fromisoformat(reading.until).astimezone(dt.UTC)
    verdict_error = None
    if facts.open and facts.kind is Kind.PULL and shown.verdict is None:
        verdict_error = shown.verdict_error or NOT_JUDGED.format(
            sha7=facts.pull.head[:7] if facts.pull is not None else "?"
        )
    return model.ItemAnswer(
        ref=facts.ref,
        kind=facts.kind,
        title=facts.title,
        open=facts.open,
        state=None if reading is None else (reading.item.state or reading.item.row),
        holder=None if placement is None else placement.holder,
        needs=None if placement is None else (placement.clears or None),
        due=None if reading is None else due_of(reading, gate_state, rules.retry, record),
        own=None if reading is None else reading.own,
        chain=() if placement is None else tuple(placement.chain),
        root=None if placement is None else placement.root,
        clears=None if placement is None else (placement.clears or None),
        conditions=() if reading is None else conditions_of(reading, known, unread, others, held),
        children=children_of(facts, known, others),
        step=step_of(facts, bot_login),
        start=start,
        walk=None if reading is None else reading.walk,
        reason=None if reading is None else reading.reason,
        until=until,
        session=None if reading is None else reading.session,
        walk_error=walk_error,
        tier=None if reading is None else reading.item.tier,
        verdict=None if shown.verdict is None else shown.verdict.record(),
        verdict_error=verdict_error,
        blocks=shown.waiters,
        unread=shown.unread,
        unknown=unknown(facts, bot_login),
        facts=facts_record(facts, bot_login),
        cache=model.CacheAge(shown.read_at, shown.walked_at, shown.listed_at, shown.fresh, read_only),
    )


# -- Spec 161 section 8: `items show G-n`, a goal of the direction as an item


class NoGoal(ReleaseError):
    """S-161-28: `items show G-n` of an id that is no goal of kind goal of the repo's direction
    (a measure, an id the direction doesn't have, or a repo with no direction): exits 2"""


class GoalStore(Protocol):
    """S-161 section 8: where a repo's goal rows and the direction SHAs they were read from are
    kept; `item_cache.Cache` keeps them in its `goals` and `direction` tables. `keep_direction`
    with no SHAs (no direction file left) and no goals clears the repo's rows"""

    def direction(self, repo: str) -> model.KeptDirection | None: ...

    def keep_direction(
        self, repo: str, shas: Mapping[str, str], goals: Sequence[model.GoalFacts], read_at: dt.datetime
    ) -> None: ...


type Tagged = Callable[[str, str], bool]  # repo, release -> a tag of that release is on the forge
type Reviewed = Callable[[str, str, str], bool]  # repo, goal, horizon -> the App's goal review names them


def plan_goal(facts: ItemFacts, bot_login: str | None) -> str | None:
    """S-161-30, section 8: the goal a plan names, as product intake counts a plan
    (`intake.is_plan`): an issue labelled goal-plan whose body opens with the plan pair,
    `plan goal=G-n`, in a body of shipmill's own by an author who may write it (D-62,
    `readings.checked`, as `intake.own_body` reads it since #3067): where the --bot-login names
    the App, the App's; else the --bot-login's or a D-16-trusted author's. None for any other: an
    unlabelled issue's pair, an accepted opportunity's relay (`answer=accept goal=G-n`), a plan
    opened with no pair, or a pair an outsider pasted with the agent line"""
    if label_registry.GOAL_PLAN not in facts.labels or facts.body is None:
        return None
    body = readings.checked(facts.body, readings.app_of(bot_login), readings.person_of(bot_login))
    opening = [m for m in body.marks if m.spot is not None and m.spot.head]
    if not opening or opening[0].kind != plan_marks.PLAN:
        return None
    goal = opening[0].values.get("goal")
    return goal.goal if isinstance(goal, model.GoalRef) else None


def goal_facts(direction: product.Direction, repo: str, today: dt.date) -> tuple[tuple[model.GoalFacts, ...], set[str]]:
    """Each goal of kind goal of the direction as `model.GoalFacts`, and the ids of its measures;
    a goal of neither kind is neither"""
    goals: list[model.GoalFacts] = []
    measures: set[str] = set()
    for item in direction.goals:
        form = item.form
        if isinstance(form, product.GoalForm):
            end = None if form.end is None else str(form.end).removeprefix(". ")
            ref = ItemRef(repo, goal=str(item.id))
            goals.append(model.GoalFacts(ref, item.text, end, form.by.text, form.by.past(today)))
        elif isinstance(form, product.MeasureForm):
            measures.add(str(item.id))
    return tuple(goals), measures


def read_goals(
    reads: model.DirectionReads, repo: str, tree: model.DirectionTree, today: dt.date
) -> tuple[tuple[model.GoalFacts, ...], set[str]]:
    """The direction at the tree's commit, read file by file, as goal facts and measure ids; a
    repo whose default branch has no docs/product.md has neither"""
    found = product.read_direction(repo, lambda path: reads.text(repo, tree.commit, path))
    return ((), set()) if found is None else goal_facts(found, repo, today)


def goal_answer(
    source: ItemStore,
    goals: GoalStore,
    reads: model.DirectionReads,
    ref: ItemRef,
    gate_state: GateRecord,
    rules: model.Rules,
    now: dt.datetime,
    max_age: dt.timedelta,
    *,
    listed: Listed,
    later: dt.timedelta,
    tagged: Tagged,
    reviewed: Reviewed,
    read_only: str | None = None,
    bot_login: str | None = None,
) -> model.GoalAnswer:
    """S-161-28, S-161-30: G-n's `model.GoalAnswer`, built here alone (D-201). One tree read of
    the default branch gives each direction file's blob SHA: while they match the kept ones and
    the goal rows are no older than max_age, the rows answer and no direction file is read; else
    the direction is read again and every goal it has kept, a goal it no longer has deleted, and
    every row deleted when no direction file is left. A measure, or an id that is no goal, is
    refused (`NoGoal`). Its plans are the repo's open goal-plan issues whose plan pair, in a
    body the --bot-login's rule lets count (`plan_goal`), names it, its projects the open issues
    labelled project
    whose parent is one of its plans, open or closed; each is a line from its own derived
    reading, and `model.goal_state` gives its state from them, the release tags and the App's
    goal reviews (repo reads the caller serves from the cache's answers, section 4)"""
    if ref.goal is None:
        raise ReleaseError(f"{ref} is no goal: `items show G-n` answers a goal of the direction")
    repo = ref.repo
    try:
        tree = reads.tree(repo)
    except ReleaseError as exc:
        raise ReleaseError(f"{ref} can't be read: the direction's tree read of {repo} failed: {exc}") from exc
    kept = goals.direction(repo)
    measures: set[str] | None = None
    fresh = max_age == dt.timedelta(0)  # --fresh reads the direction again, as it reads every row
    if kept is not None and not fresh and dict(kept.shas) == dict(tree.shas) and now - kept.read_at <= max_age:
        found, read_at = kept.goals, kept.read_at
    else:
        found, measures = read_goals(reads, repo, tree, now.date())
        read_at = now
        if tree.shas or kept is not None:  # #3074: a direction gone entirely clears what was kept
            goals.keep_direction(repo, tree.shas, found, read_at)
    goal = next((g for g in found if g.ref == ref), None)
    if goal is None:
        if measures is None:  # the kept rows hold goals alone: read the direction to name a measure
            _, measures = read_goals(reads, repo, tree, now.date())
        if ref.goal in measures:
            raise NoGoal(f"{ref} is a measure, no item: `{cli_command()} goals report` reads it (spec 105)")
        if not tree.shas:
            raise NoGoal(f"{ref} is no goal: {repo} has no {product.DIRECTION} on its default branch")
        raise NoGoal(f"{ref} is no goal of kind goal of {repo}'s direction")
    if goal.by is not None:  # a date horizon passes with the clock, not with the direction's text
        goal = replace(goal, past=product.Horizon.parse(goal.by).past(now.date()))
    try:
        listing = listed(repo)
    except ReleaseError as exc:
        raise ReleaseError(f"{ref} can't be read: the list read of {repo} failed: {exc}") from exc
    linked = (label_registry.GOAL_PLAN, label_registry.PROJECT)
    candidates = [
        ItemRef(repo, n)
        for n, row in sorted(listing.items.items())
        if row.kind is Kind.ISSUE and any(label in row.labels for label in linked)
    ]
    known: dict[ItemRef, ItemFacts] = {}
    unread: dict[ItemRef, Unread] = {}

    def take(refs: Sequence[ItemRef]) -> None:
        for r, got in source.read(refs, max_age=max_age, list_age=later).items() if refs else ():
            if isinstance(got, Unread):
                unread[r] = got
            else:
                known[r] = got.facts

    take(candidates)
    parents = [f.parent for f in known.values() if label_registry.PROJECT in f.labels and f.parent is not None]
    take([p for p in dict.fromkeys(parents) if p not in known and p not in unread])
    plans = [f.ref for f in known.values() if f.open and plan_goal(f, bot_login) == ref.goal]
    projects = [
        f.ref
        for f in known.values()
        if f.open
        and label_registry.PROJECT in f.labels
        and f.parent in known
        and plan_goal(known[f.parent], bot_login) == ref.goal
    ]
    readings, _ = model.derive(tuple(known.values()), gate_state, now, rules) if known else ((), None)
    others = {r.item.facts.ref: r for r in readings}
    plan_lines = tuple(line_of(others[r]) for r in sorted(plans))
    project_lines = tuple(line_of(others[r]) for r in sorted(projects))
    is_tagged = goal.by is not None and goal.past is None and tagged(repo, goal.by)
    # #3074: the goal review is read only where the horizon came (a passed date, a tagged release):
    # before it the goal reads no overdue, so no review can change the answer
    due = goal.past is True or is_tagged
    horizon = None if goal.by is None else (goal.by if goal.past is not None else plan_marks.RELEASE)
    is_reviewed = due and horizon is not None and reviewed(repo, ref.goal, horizon)
    state = model.goal_state(goal, plan_lines, project_lines, tagged=is_tagged, reviewed=is_reviewed)
    return model.GoalAnswer(
        ref=ref,
        title=goal.text,
        open=goal.state is None,
        state=state.state,
        holder=state.holder,
        needs=state.needs,
        by=goal.by,
        plans=plan_lines,
        projects=project_lines,
        unread=tuple(unread[r] for r in sorted(unread)),
        facts=goal,
        cache=model.CacheAge(read_at, None, source.listed_at(repo), fresh, read_only),
    )
