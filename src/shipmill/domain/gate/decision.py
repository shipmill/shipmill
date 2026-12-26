"""What a tick decided (spec 173, slice 16), and the words a walk's decision says (specs 046, 061, 102, 120,
130 and 137). A part is there as a whole or not at all: a handing with its item, a walk with how far it went"""

import datetime as dt
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.checkout import Detached
from shipmill.domain.gate.credential import ClaudeAuth, CredentialKind
from shipmill.domain.gate.depends import pulls_known
from shipmill.domain.gate.gate_records import HOLDS_ON_MAINTAINER, Action, Hand, Handed, InFlight, Running, WalkRun
from shipmill.domain.gate.item_identity import hand_subject, subject_key
from shipmill.domain.gate.item_identity import subjects as subjects_of
from shipmill.domain.gate.launch_preflight import GitHubVerdict, HookVerdict, LoadedPlugin
from shipmill.domain.gate.listing import Listed
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import Dead
from shipmill.domain.gate.session_waits import Asked
from shipmill.domain.gate.start import Room, clauses
from shipmill.domain.gate.tick_items import TickItems
from shipmill.domain.gate.walk_order import span, tier_of
from shipmill.domain.gate.walk_records import Questions, StartHeld
from shipmill.domain.gate.walked import Picked, Walked
from shipmill.domain.gate.watch_row import PRS_OPEN, WatchRow
from shipmill.domain.items.item_text import HUMAN_LABEL, MAINTAINER, ROLE_PREFIX
from shipmill.domain.items.label import Labels


@dataclass(frozen=True, slots=True)
class Handing:
    """An item a launch hands: its tier, the subjects it was cut to, () for the whole item (spec 061), those
    whose idle hand was due with its days (spec 092), and the items after it, a session each (S-116-8).
    finished: the sessions to stop first"""

    item: WatchRow
    tier: int
    subjects: tuple[int, ...] = ()
    idle: tuple[tuple[int, int], ...] = ()
    more: tuple[Picked, ...] = ()
    finished: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class WalkSaid:
    """How far a tick's walk went, or that it didn't walk, and what it said beside its item: the [agents]
    questions limit reached (spec 120), the wip room (S-130-13), the candidates held (S-130-14), and what the
    proposal and the notice did (S-047-10, S-060-8)"""

    run: WalkRun
    questions: Questions | None = None
    wip: Room | None = None
    held: StartHeld | None = None
    upgrades: str | None = None
    permissions: str | None = None


@dataclass(frozen=True, slots=True)
class WalkDecision:
    """A tick's decision as its change check and walk leave it. taken: the first item of an UNCHANGED walk"""

    action: Action
    reason: str
    said: WalkSaid
    handing: Handing | None = None
    taken: WatchRow | None = None


def unlanded(rows: Iterable[WatchRow]) -> tuple[int, ...]:
    """The pull requests PRS_OPEN lists; refused when unreadable"""
    numbers: set[int] = set()
    for row in rows:
        if row.state != PRS_OPEN:
            continue
        named = [token.removeprefix("#") for token in row.detail.split(" ") if token.startswith("#")]
        if len(named) != len(row.detail.split(" ")) or not all(n.isdecimal() for n in named):
            raise ShipmillError(f"watch_state.py's PRS_OPEN row is unreadable: {row.detail[:200]!r}")
        numbers.update(int(n) for n in named)
    return tuple(sorted(numbers))


def walk_decided(
    found: Walked, run: WalkRun, sessions: Sequence[Session], retry: dt.timedelta, lands: bool
) -> WalkDecision:
    """LAUNCH for the item the walk found, UNCHANGED naming the first when every one was taken, else QUIET. The
    line ends with how far the walk went (S-046-18), what the questions limit holds (S-120-4) and what the start
    predicate held (S-130-14)"""
    held = StartHeld.of((n, clauses(h)) for n, h in found.held)
    limit = found.questions
    read = [f"read tiers {span(found.tiers)}"]
    read += [] if limit is None else [limit.line()]
    read += [] if held is None else [held.line()]
    said = WalkSaid(run, limit, found.wip, held)
    if found.item is not None:
        if found.tier is None:
            raise ValueError("a walk's item has a tier")
        finished = tuple(s.id for s in sessions if s.finished)
        handing = Handing(found.item, found.tier, found.cut, found.idle, found.more, finished)
        return WalkDecision(Action.LAUNCH, "; ".join([_needs(found.item, found.tier), *read]), said, handing)
    if (line := _taken(found, retry)) is not None:
        return WalkDecision(Action.UNCHANGED, "; ".join([line, *read]), said, taken=found.taken)
    waiting = () if lands else unlanded(found.rows)
    off = "pull request(s) wait to land, landing off ([autonomy] land = observe)"
    landing = [f"{len(waiting)} {off}"] if waiting else []
    return WalkDecision(Action.QUIET, "; ".join(["nothing needs an agent", *landing, *read]), said)


def _needs(item: WatchRow, tier: int) -> str:
    first = item.first_by_impact  # spec 086: why it came first, from the digits parsed (D-16)
    impact = "" if first is None else f", first by impact: #{first[0]} holds {first[1]} open issue(s)"
    return f"{item.brief()} needs an agent (tier {tier}){impact}"


def _taken(found: Walked, retry: dt.timedelta) -> str | None:
    """Who has the first item of a walk that found every one taken: a claim (S-102-4), a session that wrote
    nothing on it (S-061-10), or one it is retried after"""
    if found.taken is None:
        return None
    if found.claim is not None and found.subject is not None:
        claim = found.claim
        return f"every item was taken; the first, {found.subject}, is claimed by {claim.holder} until {claim.until}"
    if found.hand is None:
        return None
    if found.subject is not None and found.hand.idle:
        subject, hand = newest_idle(found.taken, found.handed, found.subject, found.hand)
        wrote = "which wrote nothing on it; it waits for a change"
        return f"every item was handed; the first, {subject}, went to session {hand.session}, {wrote}"
    again = found.hand.retried(retry).isoformat(timespec="minutes")
    # S-137-11: after the time, so status's parse of the word after `retried after` still reads it
    sooner = "" if found.checks is None else f" (or once the checks on {found.checks} finish)"
    first = f"{found.taken.brief()} (tier {tier_of(found.taken)})"
    went = f"went to session {found.hand.session}; retried after {again}{sooner}"
    return f"every item was handed; the first, {first}, {went}"


def newest_idle(item: WatchRow, handed: Handed, subject: str, hand: Hand) -> tuple[str, Hand]:
    """#2602: of the item's subjects whose hand is idle, the one handed last, so the line names the session that
    last had the item; subject and hand when none is newer"""
    for number in subjects_of(item) or ():
        key = subject_key(item, number)
        other = handed.hands.get(key)
        if other is not None and other.idle and other.at > hand.at:
            subject, hand = key, other
    return subject, hand


MAINTAINER_LABELS = frozenset({HUMAN_LABEL, f"{ROLE_PREFIX}{MAINTAINER}"})  # D-153: human counts as it


def maintainer_holds(handed: Handed, changes: Changes, maintainers: Collection[str]) -> str | None:
    """#2602: how an UNCHANGED walk's line ends when every hand it keeps holds on the maintainer: an idle hand
    whose item waits on another (spec 092), a pull request with a question, or a merge only the maintainer makes
    (D-153). None when one holds on nobody, or there is none. It reads nothing more"""
    nodes = {int(p["number"]): p for p in pulls_known(changes)}
    mine = {m.lower() for m in maintainers}
    found: dict[int, str] = {}
    for key, hand in handed.hands.items():
        named = hand_subject(key)
        waits = None if named is None else _waits_on(named[1], hand, changes, nodes, mine)
        if named is None or waits is None:
            return None
        found[named[1]] = f"#{named[1]} waits on {waits}"
    return f"{HOLDS_ON_MAINTAINER}: {', '.join(found[n] for n in sorted(found))}" if found else None


def _waits_on(
    number: int, hand: Hand, changes: Changes, nodes: Mapping[int, Mapping[str, Any]], mine: Collection[str]
) -> str | None:
    if hand.idle and hand.waits is not None:
        return str(hand.waits)
    if (pull := changes.pulls.get(number)) is not None and pull.asked:
        return "a decision"
    merger = maintainer_merge(nodes[number], mine) if number in nodes else None
    return None if merger is None else f"its merge by @{merger}"


def maintainer_merge(pull: Mapping[str, Any], maintainers: Collection[str]) -> str | None:
    """D-153: the maintainer a pull request labelled role:maintainer or human is assigned to; None for any other"""
    labels = Labels.of(str(label["name"]) for label in pull["labels"])
    if not any(name in labels for name in MAINTAINER_LABELS):
        return None
    logins = (str(assignee["login"]) for assignee in pull["assignees"])
    return next((login for login in logins if login.lower() in maintainers), None)


class PluginRead(Protocol):
    """The plugin a session here would load, as `plugin list` shows it (spec 031)"""

    def loads(self) -> LoadedPlugin | None:
        """None when no install applies or the read failed"""
        ...


@dataclass(frozen=True, slots=True)
class Checks:
    """What the checks before a launch found, each None when it wasn't asked"""

    login: ClaudeAuth | None = None
    github: GitHubVerdict | None = None
    plugin: PluginRead | None = None
    hooks: HookVerdict | None = None


@dataclass(frozen=True, slots=True)
class Facts:
    """What a tick knew beside its walk, whatever it decided. headless: the mode it settled by, None before it
    read the config for that"""

    credential: CredentialKind = CredentialKind.LOGIN
    headless: bool | None = None
    detached: Detached | None = None
    dead: Dead | None = None


@dataclass(frozen=True, slots=True)
class Walk:
    """What a tick's walk adds to its decision (S-046-4), beside what it said of itself"""

    said: WalkSaid
    taken: WatchRow | None = None  # the first item of an UNCHANGED walk
    asked: tuple[Asked, ...] = ()  # the items waiting on a decision (spec 005)
    rows: tuple[WatchRow, ...] = ()  # every row it read (#2486)
    items: TickItems | None = None  # S-149-10
    listing: Listed | None = None  # S-141-1
    unkept: str | None = None  # why the item cache kept no listing (S-158-38)


@dataclass(frozen=True, slots=True)
class TickDecision:
    """What a tick decided: its action and reason, and the parts that led there"""

    action: Action
    reason: str
    facts: Facts = Facts()
    running: Running | None = None
    walk: Walk | None = None
    handing: Handing | None = None
    in_flight: InFlight | None = None
    checks: Checks = Checks()
    writes_as: str | None = None  # the App's bot a launch writes as (spec 004)
    asks_as: str | None = None  # the host's login a headless launch without an App asks as (spec 005)

    def stopped(self, action: Action, reason: str, checks: Checks) -> TickDecision:
        """A launch a check stopped: no session is stopped or started, and the item stays named"""
        kept = None if self.handing is None else replace(self.handing, finished=())
        return replace(self, action=action, reason=reason, checks=checks, handing=kept, writes_as=None, asks_as=None)
