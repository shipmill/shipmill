"""Spec 158, section 5: `shipmill items show N`, why an open item is not done and who moves it,
from the cached facts alone (a Reader, `docs/foundation.md`).

It asks its `model.ItemSource` for N and every item N's links reach, derives their readings with
`model.derive` from those facts, the gate's own state (`tick.json`, `handed.json`) and the clock,
and places N's holder with `model.chain`. It never runs `pr_gate.py` and never walks
(S-158-11): a pull request's verdict is the one `pr_gate.py` kept whose key still matches, from
its `model.VerdictStore` alone, with the land window applied on read (spec 159, section 5). It
imports neither `item_cache` nor `sqlite3` (S-158-24, S-159-15): the CLI's entry point builds the
SQLite adapter and hands it in, and tests hand a fake.

D-211: by default the entry point asks for every read as it is (`model.AS_IS`): the kept rows and
the repo's kept listing answer at any age, and only what the cache doesn't have is read. D-217:
`--fresh` is a debugging read that asks for everything with `max_age` 0, N, its drill and the open
set, and for the list read of each repo they reach.
"""

import datetime as dt
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from shipmill import (
    cli_command,
    command_marks,
    gate_files,
    item_graph,
    item_list,
    item_marks,
    label_registry,
    land_window,
    model,
    plan_marks,
    product,
    readings,
    thread_marks,
)
from shipmill.domain import author as author_rules
from shipmill.errors import ReleaseError
from shipmill.item_records import note_waits
from shipmill.model import GateRecord, Holder, ItemFacts, ItemRef, Kind, Known, Unread, Walk, WalkReading
from shipmill.operations import Next, Refusal
from shipmill.ops.stored import refusals as stored_refusals

if TYPE_CHECKING:  # start reads claims, which read GitHub: imported at run time when answered
    from shipmill import start
    from shipmill.claim_lease import Claim

SCHEMA = 1  # S-158-15: `items show --json`'s schema
DEPTH = item_graph.DEPTH  # S-158-14: the drill's depth bound, the item graph's cap (spec 162 section 2)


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
    queued: tuple[str, ...] = ()  # spec 162 section 3: the `queued:` lines' texts, a QUEUED one's
    opens: dt.datetime | None = None  # the land window's next opening, a QUEUED one's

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
    facts: ItemFacts,
    source: ItemStore,
    inputs: VerdictInputs,
    max_age: dt.timedelta,
    known: Mapping[ItemRef, Known],
    in_hand: item_list.Listing | None = None,
) -> model.VerdictKey | None:
    """S-159-9, S-159-10: N's key as of now, from what the read path gives: its own facts (head,
    rollup, updatedAt), the facts of each item the stored key names as a thread, the base head,
    the policy commit, and the reader's rules and arguments; None when a part isn't there, and a
    ReleaseError naming what failed when a read of one fails (#3076 F-5). Spec 162 section 3:
    with in_hand, the kept listing of its repo, it reads nothing: its threads from the facts in
    hand alone and its base head from the listing's, a part not in hand giving None"""
    pull, updated = facts.pull, moment_of(facts.updated_at)
    if pull is None or updated is None or inputs.store is None:
        return None
    named = inputs.store.threads(facts.ref)
    missing = [r for r in named if r not in known]
    got = {} if in_hand is not None or not missing else source.read(missing, max_age=max_age)
    read = {**known, **{r: k for r, k in got.items() if isinstance(k, Known)}}
    threads: list[tuple[ItemRef, dt.datetime]] = []
    for ref in named:
        at = moment_of(read[ref].facts.updated_at) if ref in read else None
        if at is None:
            return None
        threads.append((ref, at))
    base = in_hand.default if in_hand is not None else inputs.base(facts.ref, pull.base)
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
    refusals: tuple[Mapping[str, str | None], ...] = tuple(r.as_dict() for r in stored_refusals(stored))
    seen = land_window.at(window, stored.last_held_merge, now) if window else None
    lines = model.queued(seen, stored.held, now) if seen is not None else ()
    number, word, rest = (stored.lines[0].split(" ", 2) + ["", ""])[:3]
    if stored.word != "READY" or not lines or word != "READY":
        return ShownVerdict(stored.word, stored.lines, refusals, stored.judged_at)
    first = f"{number} {model.QUEUED} {rest}"  # pr_gate.py's first line: `#N <word> state=...`
    held = tuple(Refusal(land_window.HOLD_CODES[line.hold], line.text, None, Next.GATE).as_dict() for line in lines)
    shown = (first, *stored.lines[1:], *(f"  queued: {line.text}" for line in lines))
    texts = tuple(line.text for line in lines)
    opens = None if seen is None else seen.opens if seen.opens is not None else seen.next_merge
    return ShownVerdict(model.QUEUED, shown, refusals + held, stored.judged_at, texts, opens)


def stored_verdict(
    facts: ItemFacts,
    source: ItemStore,
    inputs: VerdictInputs,
    max_age: dt.timedelta,
    known: Mapping[ItemRef, Known],
    now: dt.datetime,
    in_hand: item_list.Listing | None = None,
) -> ShownVerdict | None:
    """Section 5: N's stored verdict whose key matches its current key part for part, the window
    applied; None otherwise, never an old one, and a ReleaseError naming what failed when a read
    of the key or the store fails (#3076 F-5). It runs no `pr_gate.py` and writes no verdict"""
    key = current_key(facts, source, inputs, max_age, known, in_hand)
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
    """S-158-14, S-158-15: N's facts, its reading placed through its chain and the links the read
    path couldn't read; spec 162: what waits on N is the graph's (D-216: no cache ages)"""

    facts: ItemFacts
    reading: model.Reading | None  # None for a closed item
    placement: model.Placement | None
    unread: tuple[Unread, ...]
    now: dt.datetime
    bot_login: str | None = None  # D-62: the --bot-login, whose App alone writes shipmill's own text
    verdict: ShownVerdict | None = None  # S-159-9: the stored verdict whose key matches, the window applied
    verdicts: bool = False  # S-159-10: N is an open pull request whose verdict was looked up
    verdict_error: str | None = None  # S-161-5: why no verdict is shown, for a looked-up one (#3076 F-5)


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
        "sub_issues": [str(r) for r in facts.children],  # S-162-16: no `children` key anywhere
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


def root_facts(found: Drilled) -> ItemFacts:
    """The drill's root's facts; a failed read of it raises a ReleaseError naming why"""
    ref = found.root
    if ref not in found.known:
        why = found.unread[ref].why if ref in found.unread else "the read path gave nothing"
        raise ReleaseError(f"{ref} can't be read: {why}")
    return found.known[ref].facts


def root_verdict(
    source: ItemStore,
    facts: ItemFacts,
    verdicts: VerdictInputs | None,
    max_age: dt.timedelta,
    known: Mapping[ItemRef, Known],
    now: dt.datetime,
) -> tuple[ShownVerdict | None, str | None]:
    """Spec 159 section 5: an open pull request's stored verdict whose key matches, else why there
    is none (#3076 F-5: a failed read said, never read as no verdict); nothing for another item or
    without verdict inputs"""
    if verdicts is None or not facts.open or facts.kind is not Kind.PULL:
        return None, None
    sha7 = facts.pull.head[:7] if facts.pull is not None else "?"
    try:
        verdict = stored_verdict(facts, source, verdicts, max_age, known, now)
    except ReleaseError as exc:
        return None, UNREAD_VERDICT.format(sha7=sha7, why=exc)
    return verdict, None if verdict is not None else NOT_JUDGED.format(sha7=sha7)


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
    if found is None:
        found = drill(source, ref, max_age)
        found = Drilled(ref, *with_parents(source, found.known, found.unread, max_age))
    facts = root_facts(found)
    known = {r: k.facts for r, k in found.known.items()}
    reading: model.Reading | None = None
    placement: model.Placement | None = None
    if facts.open:
        readings, _ = model.derive(tuple(known.values()), gate, now, rules)
        home = [r for r in linked(readings) if r.item.facts.ref.repo.casefold() == ref.repo.casefold()]
        placed = model.chain(home, ref.repo)
        reading = next(r for r in home if r.number == ref.number)
        placement = placed[ref.number]
    unread = tuple(found.unread[r] for r in sorted(found.unread))
    looked = verdicts is not None and facts.open and facts.kind is Kind.PULL
    verdict, verdict_error = root_verdict(source, facts, verdicts, max_age, found.known, now)
    return Shown(
        facts,
        reading,
        placement,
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

    tick = gate_files.load_tick_seen(state / gate_files.TICK)
    walked: dict[ItemRef, WalkReading] = {}
    if tick is not None and tick.items is not None:
        records = tick.items.get(gate_files.ITEMS)
        if not isinstance(records, list):
            raise ReleaseError(f"{state / gate_files.TICK}: items is a list of records")
        for record in records:
            number = record.get("number") if isinstance(record, dict) else None
            if isinstance(number, bool) or not isinstance(number, int) or number < 1:
                raise ReleaseError(f"{state / gate_files.TICK}: an item record names its number, got {record!r}")
            found = walk_reading(record)
            if found is not None:
                walked[ItemRef(repo, number)] = found
    handed: dict[ItemRef, dt.datetime] = {}
    for key, hand in gate_files.load_hands(state / gate_files.HANDED).items():
        if gate_files.SUBJECT_KEY.fullmatch(key) is not None:
            number = ItemRef(repo, int(key.rsplit("#", 1)[1]))
            handed[number] = max(handed.get(number, hand.at), hand.at).astimezone(dt.UTC)
    return GateRecord(None if tick is None else tick.at.astimezone(dt.UTC), walked, handed)


# -- spec 161: `items show N`'s one typed answer (section 1) ----------------------------------------

type StartOf = Callable[[ItemFacts, Mapping[ItemRef, ItemFacts], dt.datetime], Mapping[str, object] | None]
type Listed = Callable[[str], item_list.Listing]


class ListedOnce:
    """S-161-40 (D-217): the `ItemStore` `items show --fresh` reads through, a debugging read that
    lists every repo its reads reach: a read at list_age 0 runs `listed` (the list read) for each
    repo it reaches that this call hasn't listed yet, once each, N's own repo included, then reads
    the refs with max_age as asked and no list read of the store's own. A repo whose list read
    fails gives each of its refs as `Unread`, with why, as `model.ItemSource.read` does"""

    def __init__(self, store: ItemStore, listed: Listed) -> None:
        self._store = store
        self._listed = listed
        self._done: dict[str, item_list.Listing] = {}

    def listing(self, repo: str) -> item_list.Listing:
        """repo's list read, made once in this call"""
        folded = repo.casefold()
        if folded not in self._done:
            self._done[folded] = self._listed(repo)
        return self._done[folded]

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        failed: dict[ItemRef, Known | Unread] = {}
        if (max_age if list_age is None else list_age) == dt.timedelta(0):
            for repo in dict.fromkeys(r.repo for r in refs):
                try:
                    self.listing(repo)
                except ReleaseError as error:
                    why = f"the list read of {repo} failed: {' '.join(str(error).split())}"
                    failed |= {r: Unread(r, why) for r in refs if r.repo.casefold() == repo.casefold()}
        rest = [r for r in refs if r not in failed]
        found = {**self._store.read(rest, max_age=max_age, list_age=model.AS_IS), **failed} if rest else failed
        return {r: found[r] for r in dict.fromkeys(refs)}

    def listed_at(self, repo: str) -> dt.datetime | None:
        return self._store.listed_at(repo)

    def forget(self, refs: Iterable[ItemRef]) -> None:
        self._store.forget(refs)

    def drill(self, ref: ItemRef, depth: int) -> tuple[ItemRef, ...]:
        return self._store.drill(ref, depth)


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


def persons(facts: ItemFacts) -> bool:
    """A person's item: labelled human or role:<name> (spec 017, spec 036); its work is never the
    agents', so the wip clause never counts it (S-130-9, `triage.wip_room`)"""
    return label_registry.HUMAN in facts.labels or bool(facts.labels.prefixed(label_registry.ROLE))


def held_of(listing: item_list.Listing) -> tuple[int, ...]:
    """Spec 161 section 3, D-15: the open shipmill-hold issues of the repo's listing: by default
    the cache's kept one, as it is, and under --fresh the list read made by this call (D-211)"""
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
        and (
            r.author.login.casefold() == bot or author_rules.trusted(r.author.association, r.author.login, r.author.bot)
        )
    ]
    if not found:
        return None
    hand = thread_marks.handoff_of(max(found, key=lambda r: r.at).opening)
    return None if hand is None else hand.step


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
    """S-161-30, section 8: the goal a plan names, by the one rule the item graph's `part_of`
    edge from a plan to its goal reads too (`item_graph.plan_goal`)"""
    return item_graph.plan_goal(facts, bot_login)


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


# -- spec 162 (D-213): `items show N` and `items show G-n` answer one `model.ItemGraph`

ROUNDS = 3  # the reads of the items a graph names that the facts in hand lack: a round each
type GraphFacts = ItemFacts | model.GoalFacts | Unread


@dataclass(frozen=True, slots=True)
class Context:
    """What a graph is built from beside the facts: the gate's own state, the rules, the clock, the
    start record of an open issue, the repo's kept listing, the [agents] limits, the --bot-login,
    the root's shown verdict and the verdict inputs and source for the others' in-hand keys, and
    a live claim by another holder that `claim N --build` read (spec 161 section 10), None for
    `items show`"""

    gate: GateRecord
    rules: model.Rules
    now: dt.datetime
    start_of: StartOf
    listing: item_list.Listing
    limits: Limits
    bot_login: str | None
    source: ItemStore
    verdicts: VerdictInputs | None = None
    root_verdict: tuple[ShownVerdict | None, str | None] | None = None
    root_ref: ItemRef | None = None
    claim: Claim | None = None


def moment(text: str | None) -> dt.datetime | None:
    """A reading's time (an ISO time, or an answer-by day) in UTC; None for none"""
    if text is None:
        return None
    found = dt.datetime.fromisoformat(text)
    return (found if found.tzinfo is not None else found.replace(tzinfo=dt.UTC)).astimezone(dt.UTC)


def start_facts(repo: str, readings: Sequence[model.Reading], ctx: Context) -> start.Facts:
    """Spec 161 section 1: the facts the start predicate's clauses read over the repo's open set:
    the agents' issues in progress against [agents] wip, the items waiting on the maintainer's
    answer against [agents] questions, the listing's blockers, its open pull requests with their
    head branches and the open shipmill-hold issues. The claim clause holds by the claim the
    context carries alone: `items show` reads no claim, as a claim is the gate's own lease, read
    by its walk, and `claim N --build` reads N's claim refs without its own holder's (D-217)"""
    from shipmill import start  # start reads claims, which read GitHub: imported when answered

    listing = ctx.listing
    here = repo.casefold()
    mine = [r for r in readings if r.item.facts.ref.repo.casefold() == here]
    pulls = tuple(start.OpenPull(n, i.branch, i.fork, i.asked) for n, i in listing.items.items() if i.kind is Kind.PULL)
    asked = tuple(n for n, i in listing.items.items() if i.asked)
    blockers = {n: i.blockers for n, i in listing.items.items() if i.kind is Kind.ISSUE}
    room = None
    if ctx.limits.wip is not None:
        # S-130-9, as triage.wip_room counts: agents' issues alone
        flying = sorted(
            r.number
            for r in mine
            if r.item.kind is Kind.ISSUE and r.item.state in IN_PROGRESS and not persons(r.item.facts)
        )
        room = start.Room(ctx.limits.wip, tuple(flying))
    # an issue waiting on the maintainer reads the state NEEDS_DECISION, a pull request the row
    waiting = sorted(r.number for r in mine if NEEDS_DECISION in (r.item.state, r.item.row))
    return start.gather(
        repo,
        pulls,
        asked,
        blockers=blockers,
        questions=ctx.limits.questions,
        waiting=waiting,
        wip=room,
        held=held_of(listing),
        claim=ctx.claim,
    )


def unread_relations(
    facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], unread: Mapping[ItemRef, Unread]
) -> tuple[tuple[ItemRef | None, str], ...]:
    """Spec 162 section 3: the relations an issue's start record reads (its blocked-by relations
    and sub-issues) that the read path couldn't give, each with why"""
    return tuple(
        (r, unread[r].why if r in unread else f"{r} is not among the facts in hand")
        for r in dict.fromkeys((*facts.blocked_by, *facts.children))
        if r not in known
    )


def pull_verdict(
    facts: ItemFacts, ctx: Context, known: Mapping[ItemRef, Known]
) -> tuple[ShownVerdict | None, str | None]:
    """Spec 162 section 3: a pull request node's stored verdict, or why there is none: the root's
    as `show` read it; another's from its key built of what is in hand alone (its row, its
    threads' rows, the kept listing's base head and the kept policy commit), never a read"""
    if facts.ref == ctx.root_ref and ctx.root_verdict is not None:
        return ctx.root_verdict
    sha7 = facts.pull.head[:7] if facts.pull is not None else "?"
    inputs = ctx.verdicts
    if inputs is None or inputs.store is None:
        return None, None
    try:
        key = current_key(facts, ctx.source, inputs, model.AS_IS, known, ctx.listing)
        if key is None:
            return None, UNREAD_VERDICT.format(sha7=sha7, why="a part of its key isn't in hand")
        stored = inputs.store.get(facts.ref, key)
        if stored is None:
            return None, None
        window = inputs.window(key.policy) if key.policy is not None else None
        shown = applied(stored, window, ctx.now)  # M-5: a stored code this shipmill doesn't know is unread
    except ReleaseError as exc:
        return None, UNREAD_VERDICT.format(sha7=sha7, why=exc)
    return shown, None


def take_verdict(shown: ShownVerdict | None) -> start.Verdict | None:
    """A shown verdict as `start.take` reads it"""
    from shipmill import start

    if shown is None:
        return None
    refusals = tuple(
        (str(r.get("code") or ""), str(r.get("message") or ""), r.get("fix"), str(r.get("next") or ""))
        for r in shown.refusals
    )
    return start.Verdict(shown.word, refusals, shown.queued, shown.opens)


def built(
    root: ItemRef,
    known: Mapping[ItemRef, Known],
    unread: Mapping[ItemRef, Unread],
    ctx: Context,
    *,
    goal: model.GoalFacts | None = None,
    goal_take: Callable[[Mapping[ItemRef, model.Node], Mapping[ItemRef, model.Node]], tuple[str, Holder | None, str]]
    | None = None,
    detail: Callable[[Mapping[ItemRef, model.Reading]], model.Detail],
) -> model.ItemGraph:
    """Spec 162 sections 1 to 4: root's graph from the facts in hand: their readings derived and
    placed through their chains (spec 149), each open issue's start record by the triage rules,
    the edges `item_graph.edges_of` reads off them, and each expanded node's take from
    `start.take`. A goal root's state comes from its first graph's member nodes (S-162-15). The
    root's detail is built from the same readings, by ref (#3192: one derivation per answer)"""
    from shipmill import start

    facts = {r: k.facts for r, k in known.items()}
    repo = root.repo
    readings: tuple[model.Reading, ...] = ()
    if any(f.open for f in facts.values()):
        readings, _ = model.derive(tuple(facts.values()), ctx.gate, ctx.now, ctx.rules)
    by_ref = {r.item.facts.ref: r for r in readings}
    home = [r for r in linked(readings) if r.item.facts.ref.repo.casefold() == repo.casefold()]
    chained = model.chain(home, repo)
    placed: dict[ItemRef, item_graph.Placed] = {}
    for ref, reading in by_ref.items():
        mine = ref.repo.casefold() == repo.casefold() and ref.number in chained
        holder = chained[ref.number].holder if mine else reading.own
        placed[ref] = (reading.item.state or reading.item.row, holder)
    clauses = start_facts(repo, readings, ctx)
    goal_needs: dict[ItemRef, str] = {}
    starts: dict[ItemRef, start.Start] = {}
    failed: dict[ItemRef, tuple[tuple[ItemRef | None, str], ...]] = {}
    for ref, row in sorted(facts.items()):
        if row.kind is not Kind.ISSUE or not row.open or ref.repo.casefold() != repo.casefold():
            continue
        missing = unread_relations(row, facts, unread)
        try:
            record = ctx.start_of(row, facts, ctx.now)
        except ReleaseError:
            if not missing:
                raise
            failed[ref] = missing
            continue
        if record is not None:  # read by the start predicate's own parser (#3065): a refusal raises
            ((_, starts[ref]),) = start.parse_start({str(ref.number): dict(record)})
    stacks = {r: [h.on for h in start.stack_bases(start.Candidate(r.number, s), clauses)] for r, s in starts.items()}
    edges = item_graph.edges_of(facts, starts, {repo: ctx.listing}, ctx.now, stacks=stacks, bot_login=ctx.bot_login)
    nodes_facts: dict[ItemRef, GraphFacts] = {**facts, **unread}
    if goal is not None:
        nodes_facts[goal.ref] = goal

    def holders() -> dict[ItemRef, Holder | None]:
        return {r: h for r, (_, h) in placed.items()}

    def take_of(ref: ItemRef) -> model.Take:
        found = nodes_facts.get(ref)
        if found is None:
            return start.unread_take(f"{ref} is not among the facts in hand")
        if isinstance(found, Unread):
            return start.unread_take(found.why)
        if isinstance(found, model.GoalFacts):
            state = placed.get(ref, (None, None))
            needs = goal_needs.get(ref, "its plans")
            return start.take(start.GoalTake(ref, needs, state[1]), ctx.now)
        reading = by_ref.get(ref)
        if found.kind is Kind.PULL:
            waits = tuple(
                e.dst for e in edges if e.src == ref and e.type.blocking and item_graph.is_open(nodes_facts.get(e.dst))
            )
            shown, error = pull_verdict(found, ctx, known) if found.open else (None, None)
            verdict = take_verdict(shown)
            subject: start.Subject = start.PullTake(
                ref,
                found.open,
                found.closed_as is model.Closed.MERGED,
                DECISION_LABEL in found.labels,
                waits,
                found.pull.head[:7] if found.pull is not None else None,
                verdict,
                error,
                None if reading is None else moment(reading.until),
            )
            return start.take(subject, ctx.now, holders())
        hand = None
        if reading is not None and reading.walk in (Walk.HANDED, Walk.RUNNING) and ref in ctx.gate.handed:
            hand = start.Hand(reading.session, ctx.gate.handed[ref] + ctx.rules.retry)
        record = starts.get(ref)
        subject = start.IssueTake(
            ref,
            found.open,
            None if reading is None else (reading.item.state or reading.item.row),
            Holder.NOBODY if reading is None else reading.own,
            None if reading is None else reading.reason,
            None if reading is None else reading.item.note,
            "" if reading is None else reading.item.why,
            found.closes,
            None if record is None else start.Candidate(ref.number, record),
            None if record is None else clauses,
            failed.get(ref, ()),
            hand,
            None if reading is None else moment(reading.item.answer_by),
            None if reading is None else moment(reading.until),
        )
        return start.take(subject, ctx.now, holders())

    found = item_graph.graph(nodes_facts, edges, root, take_of, as_of=ctx.now, placed=placed)
    if goal is not None and goal_take is not None:
        plans = {
            e.src: found.nodes[e.src]
            for e in found.edges
            if e.type is model.EdgeType.PART_OF and e.dst == goal.ref and found.nodes[e.src].open
        }
        every_plan = {e.src for e in found.edges if e.type is model.EdgeType.PART_OF and e.dst == goal.ref}
        projects = {
            e.src: found.nodes[e.src]
            for e in found.edges
            if e.type is model.EdgeType.PART_OF
            and e.dst in every_plan
            and found.nodes[e.src].open
            and label_registry.PROJECT in found.nodes[e.src].labels
        }
        goal_state, goal_holder, needs = goal_take(plans, projects)
        placed[goal.ref] = (goal_state, goal_holder)
        goal_needs[goal.ref] = needs
    return item_graph.graph(nodes_facts, edges, root, take_of, as_of=ctx.now, detail=detail(by_ref), placed=placed)


def graph_rounds(
    root: ItemRef,
    known: dict[ItemRef, Known],
    unread: dict[ItemRef, Unread],
    ctx: Context,
    read_age: dt.timedelta,
    later: dt.timedelta,
    build: Callable[[Mapping[ItemRef, Known], Mapping[ItemRef, Unread]], model.ItemGraph],
) -> model.ItemGraph:
    """Spec 162 section 2: the graph from the facts in hand, then, a round at a time, the rows of
    the nodes it names that the facts lack read through the source (with each open one's parents,
    which the triage rules read), until none is missing"""
    found = build(known, unread)
    for _ in range(ROUNDS):
        missing = [r for r in found.nodes if r.goal is None and r not in known and r not in unread]
        if not missing:
            break
        for r, got in ctx.source.read(missing, max_age=read_age, list_age=later).items():
            if isinstance(got, Unread):
                unread[r] = got
            else:
                known[r] = got
        more, missed = with_parents(ctx.source, known, unread, read_age, later)
        known.update(more)
        unread.update(missed)
        found = build(known, unread)
    return found


def open_set(
    source: ItemStore,
    repo: str,
    listing: item_list.Listing,
    known: dict[ItemRef, Known],
    unread: dict[ItemRef, Unread],
    *,
    read_age: dt.timedelta,
    later: dt.timedelta,
    strict: bool,
) -> None:
    """Spec 162 section 2: every open item of the repo's kept listing, read through the cache (no
    read per kept row), always; with strict (an [agents] wip or questions limit the start
    predicate counts against) an item of it that can't be read fails the answer rather than
    counting as absent"""
    opened = [ItemRef(repo, n) for n in sorted(listing.items)]
    missing = [r for r in opened if r not in known and r not in unread]
    for r, got in source.read(missing, max_age=read_age, list_age=later).items() if missing else ():
        if isinstance(got, Unread):
            if strict:
                raise ReleaseError(f"{repo}'s start predicate can't count the open {r}: {got.why}")
            unread[r] = got
        else:
            known[r] = got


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
    verdicts: VerdictInputs | None = None,
    claim: Claim | None = None,
) -> model.ItemGraph:
    """S-162-16, spec 162: N's `model.ItemGraph`, built here alone (D-201, D-213). N's repo's
    listing comes first (`listed`): by default the kept one as it is, read once when none is kept,
    and under --fresh the list read (D-211). Then N's drill, the open set of N's repo within
    `open_age`, always (section 2), and the rows of the nodes the graph names, each through the
    same source (no read per kept row), derived once, in the graph pass (#3192). Its detail carries N's hand-off's step,
    the last tick's walk reading or why there is none, and for an open pull request its stored
    verdict whose key matches (spec 159), else why there is none. It names no cache age
    (D-216). claim: another holder's live claim, which holds N's start by the claim clause
    (`claim N --build`, spec 161 section 10)"""
    try:
        listing = listed(ref.repo)
    except ReleaseError as exc:
        raise ReleaseError(f"{ref} can't be read: the list read of {ref.repo} failed: {exc}") from exc
    found = drill(source, ref, max_age, later)
    found = Drilled(ref, *with_parents(source, found.known, found.unread, open_age, later))
    facts = root_facts(found)
    verdict, verdict_error = root_verdict(source, facts, verdicts, max_age, found.known, now)
    known, unread = dict(found.known), dict(found.unread)
    strict = facts.open and facts.kind is Kind.ISSUE and (limits.wip is not None or limits.questions is not None)
    open_set(source, ref.repo, listing, known, unread, read_age=open_age, later=later, strict=strict)
    more, missed = with_parents(source, known, unread, open_age, later)  # #3062: the open set's
    known.update(more)
    unread.update(missed)
    read_error = None  # a failed read of the key or the store; not judged is no read error
    if facts.open and facts.kind is Kind.PULL and verdict is None:
        not_judged = NOT_JUDGED.format(sha7=facts.pull.head[:7] if facts.pull is not None else "?")
        verdict_error = verdict_error or not_judged
        read_error = None if verdict_error == not_judged else verdict_error
    ctx = Context(
        gate_state,
        rules,
        now,
        start_of,
        listing,
        limits,
        bot_login,
        source,
        verdicts,
        (verdict, read_error),
        ref,
        claim,
    )

    def detail(readings: Mapping[ItemRef, model.Reading]) -> model.Detail:
        """N's detail from the graph pass's readings (#3192), N's own when it is open"""
        reading = readings.get(ref) if facts.open else None
        walk_error = None
        until = None
        if reading is not None:
            if reading.walk is None:
                walk_error = (
                    "no tick recorded"
                    if gate_state.at is None
                    else f"not walked by the last tick ({stamp(gate_state.at)})"
                )
            until = moment(reading.until)
        return model.Detail(
            own=None if reading is None else reading.own,
            step=step_of(facts, bot_login),
            walk=None if reading is None else reading.walk,
            reason=None if reading is None else reading.reason,
            until=until,
            session=None if reading is None else reading.session,
            walk_error=walk_error,
            tier=None if reading is None else reading.item.tier,
            verdict=None if verdict is None else verdict.record(),
            verdict_error=verdict_error,
            unknown=unknown(facts, bot_login),
            facts=facts_record(facts, bot_login),
        )

    def build(have: Mapping[ItemRef, Known], missed: Mapping[ItemRef, Unread]) -> model.ItemGraph:
        return built(ref, have, missed, ctx, detail=detail)

    return graph_rounds(ref, known, unread, ctx, open_age, later, build)


def goal_root(
    goals: GoalStore,
    reads: model.DirectionReads,
    ref: ItemRef,
    now: dt.datetime,
    max_age: dt.timedelta,
    *,
    tagged: Tagged,
    reviewed: Reviewed,
) -> tuple[model.GoalFacts, bool, bool]:
    """S-161-28, spec 162 section 6: a goal's own reads, which build its node and detail: one tree
    read of the default branch gives each direction file's blob SHA; while they match the kept
    ones and the goal rows are no older than max_age, the rows answer and no direction file is
    read (D-211: as it is, kept rows that hold G-n answer with no tree read); else the direction is
    read again and every goal it has kept, a goal it no longer has deleted, and every row deleted
    when no direction file is left. A measure, or an id that is no goal, is refused (`NoGoal`).
    It gives the goal's facts, whether its release horizon is tagged and
    whether the App's goal review names it (read only where the horizon came, #3074)"""
    if ref.goal is None:
        raise ReleaseError(f"{ref} is no goal: `items show G-n` answers a goal of the direction")
    repo = ref.repo
    trees: list[model.DirectionTree] = []

    def tree_of() -> model.DirectionTree:
        if not trees:
            try:
                trees.append(reads.tree(repo))
            except ReleaseError as exc:
                raise ReleaseError(f"{ref} can't be read: the direction's tree read of {repo} failed: {exc}") from exc
        return trees[0]

    kept = goals.direction(repo)
    measures: set[str] | None = None
    fresh = max_age == dt.timedelta(0)  # --fresh reads the direction again, as it reads every row
    holds = kept is not None and any(g.ref == ref for g in kept.goals)
    if kept is not None and (
        (max_age == model.AS_IS and holds)
        or (
            max_age != model.AS_IS
            and not fresh
            and dict(kept.shas) == dict(tree_of().shas)
            and now - kept.read_at <= max_age
        )
    ):
        found, read_at = kept.goals, kept.read_at
    else:
        tree = tree_of()
        found, measures = read_goals(reads, repo, tree, now.date())
        read_at = now
        if tree.shas or kept is not None:  # #3074: a direction gone entirely clears what was kept
            goals.keep_direction(repo, tree.shas, found, read_at)
    goal = next((g for g in found if g.ref == ref), None)
    if goal is None:
        tree = tree_of()
        if measures is None:  # the kept rows hold goals alone: read the direction to name a measure
            _, measures = read_goals(reads, repo, tree, now.date())
        if ref.goal in measures:
            raise NoGoal(f"{ref} is a measure, no item: `{cli_command()} goals report` reads it (spec 105)")
        if not tree.shas:
            raise NoGoal(f"{ref} is no goal: {repo} has no {product.DIRECTION} on its default branch")
        raise NoGoal(f"{ref} is no goal of kind goal of {repo}'s direction")
    if goal.by is not None:  # a date horizon passes with the clock, not with the direction's text
        goal = replace(goal, past=product.Horizon.parse(goal.by).past(now.date()))
    is_tagged = goal.by is not None and goal.past is None and tagged(repo, goal.by)
    due = goal.past is True or is_tagged
    horizon = None if goal.by is None else (goal.by if goal.past is not None else plan_marks.RELEASE)
    is_reviewed = due and horizon is not None and reviewed(repo, ref.goal, horizon)
    return goal, is_tagged, is_reviewed


def goal_graph(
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
    open_age: dt.timedelta,
    tagged: Tagged,
    reviewed: Reviewed,
    start_of: StartOf | None = None,
    limits: Limits = NO_LIMITS,
    bot_login: str | None = None,
) -> model.ItemGraph:
    """S-161-28, S-162-5, S-162-15: G-n's graph, the goal the root and its plans, their projects
    and the projects' sub-issues its members. The goal's own reads are `goal_root`'s; the members
    come from the open set of its repo (its open plans, labelled goal-plan, whose plan pair names
    it, `plan_goal`; their open sub-issues labelled project) and each open item's parents (a
    project open under a closed plan, S-161-29). Its state and holder are `model.goal_state`'s,
    from the graph's member nodes, the release tags and the App's goal reviews. A member's take
    reads the [agents] limits as `answer`'s does, so an issue's take is the same whatever the root.
    The open set and the members' rows are read within `open_age`, as `answer` reads them (#3174)"""
    goal, is_tagged, is_reviewed = goal_root(goals, reads, ref, now, max_age, tagged=tagged, reviewed=reviewed)
    repo = ref.repo
    try:
        listing = listed(repo)
    except ReleaseError as exc:
        raise ReleaseError(f"{ref} can't be read: the list read of {repo} failed: {exc}") from exc
    known: dict[ItemRef, Known] = {}
    unread: dict[ItemRef, Unread] = {}
    strict = limits.wip is not None or limits.questions is not None
    open_set(source, repo, listing, known, unread, read_age=open_age, later=later, strict=strict)
    more, missed = with_parents(source, known, unread, open_age, later)
    known.update(more)
    unread.update(missed)
    ctx = Context(
        gate_state, rules, now, start_of or (lambda facts, known, now: None), listing, limits, bot_login, source
    )

    def state_of(
        plans: Mapping[ItemRef, model.Node], projects: Mapping[ItemRef, model.Node]
    ) -> tuple[str, Holder | None, str]:
        found = model.goal_state(goal, plans, projects, tagged=is_tagged, reviewed=is_reviewed)
        return found.state, found.holder, found.needs

    detail = model.Detail(by=goal.by, facts=goal)

    def build(have: Mapping[ItemRef, Known], missing: Mapping[ItemRef, Unread]) -> model.ItemGraph:
        return built(ref, have, missing, ctx, goal=goal, goal_take=state_of, detail=lambda readings: detail)

    return graph_rounds(ref, known, unread, ctx, open_age, later, build)
