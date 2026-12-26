"""Spec 087, Per item (S-087-22 to S-087-25): which kinds of [agents.sandbox.grant] a trusted
person granted one launch's item, read at that launch from the item's `sandbox:<kind>` labels as
they stand and the newest `labeled` or `unlabeled` event of each.

A label grants its kind only when [agents.sandbox.grant] declares that kind and its newest
`labeled` or `unlabeled` event is a `labeled` one whose actor is a user, not a bot (the gate's App
included), with write access or above to the repo. A label whose newest event is a removal (a label
renamed onto the item after a trusted person took it off), whose event can't be read, or whose
actor's access can't be read, grants nothing: the read fails closed. Nothing here is written
anywhere: the next launch reads the labels again, so a removed label, or a launch handed another
item, opens nothing (S-087-25).

The reads are what one launch needs: the item's labels, then only when one of them is a declared
`sandbox:<kind>`, one read of the item's events, and one access read per distinct user actor"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.credit import Actor
from shipmill.domain.items.label import LabelName
from shipmill.policy.sandbox import GrantKind, SandboxConfig

PREFIX = "sandbox:"
WRITE_OR_ABOVE = frozenset({"admin", "maintain", "write"})  # GitHub's permission names (D-16's trusted person)
UNKNOWN = "unknown"  # the actor of an event the gate couldn't read


# One `labeled` or `unlabeled` event of an item: the label's name, its actor (None when GitHub
# names no actor, a deleted account), and whether it added the label (True) or removed it (False)
type LabelEvent = tuple[str, Actor | None, bool]


class GrantReads(Protocol):
    """The GitHub reads a grant needs; each raises ShipmillError when it can't read"""

    def item_labels(self, number: int) -> tuple[str, ...]:
        """The names of the labels the issue or pull request carries now"""
        ...

    def label_events(self, number: int) -> tuple[LabelEvent, ...]:
        """Every `labeled` and `unlabeled` event of the issue or pull request, oldest first, as
        GitHub lists them"""
        ...

    def credit_permission(self, login: str) -> str:
        """The login's permission on the repo: admin, maintain, write, triage, read, or none"""
        ...


class Deferred:
    """GrantReads made at its first read, so a tick that launches nothing makes none"""

    __slots__ = ("_made", "_make")

    def __init__(self, make: Callable[[], GrantReads]) -> None:
        self._make = make
        self._made: GrantReads | None = None

    def _reads(self) -> GrantReads:
        if self._made is None:
            self._made = self._make()
        return self._made

    def item_labels(self, number: int) -> tuple[str, ...]:
        return self._reads().item_labels(number)

    def label_events(self, number: int) -> tuple[LabelEvent, ...]:
        return self._reads().label_events(number)

    def credit_permission(self, login: str) -> str:
        return self._reads().credit_permission(login)


@dataclass(frozen=True, slots=True)
class Grant:
    """What one launch's item granted: the kinds it opens, and the tick's line part for each
    label (`sandbox grant #<n>: <kinds> by @<login>`, `sandbox grant refused: <label> by
    <actor>`, `sandbox grant: <label> declares nothing`)"""

    number: int
    kinds: tuple[GrantKind, ...] = ()
    lines: tuple[str, ...] = ()


def kind_of(label: str) -> GrantKind | None:
    """The kind a `sandbox:<kind>` label names, None for any other label or kind"""
    if not is_grant_label(label):
        return None
    name = LabelName(label)
    return next((k for k in GrantKind if LabelName(PREFIX + k.value) == name), None)


def is_grant_label(label: str) -> bool:
    return bool(label) and LabelName(label).starts(PREFIX)


def declares(table: SandboxConfig | None, kind: GrantKind) -> bool:
    """Whether [agents.sandbox.grant] declares kind: an entry of its key, or local_ports true"""
    if table is None:
        return False
    match kind:
        case GrantKind.DOMAINS:
            return bool(table.domains)
        case GrantKind.READ:
            return bool(table.read)
        case GrantKind.WRITE:
            return bool(table.write)
        case GrantKind.TUNNELS:
            return bool(table.tunnels)
        case GrantKind.LOCAL_PORTS:
            return table.local_ports


def labeler(events: Sequence[LabelEvent], label: str) -> Actor | None:
    """The actor of label's newest `labeled` or `unlabeled` event (GitHub's label names ignore
    case) when that event added it; None without one, when it removed the label, or when it
    names no actor"""
    wanted = LabelName(label)
    found = [(actor, added) for name, actor, added in events if name and LabelName(name) == wanted]
    if not found:
        return None
    actor, added = found[-1]
    return actor if added else None


def granted(number: int, table: SandboxConfig | None, reads: GrantReads, app_login: str | None = None) -> Grant:
    """The grant of item number's labels as they stand now, against table, [agents.sandbox.grant]
    as origin's default branch declares it (None without it). A label of a kind table doesn't
    declare reads no event; the item's events are read once, only when a declared one is there.
    An events read that fails, or a label whose newest event removed it, refuses that label
    `by unknown`; an actor whose access
    can't be read is refused. app_login, the gate's App bot, is refused as any bot is. The labels
    read itself fails the tick (ShipmillError): which labels the item carries is not known"""
    labels = [label for label in reads.item_labels(number) if is_grant_label(label)]
    lines: list[str] = []
    asked: list[tuple[str, GrantKind]] = []
    for label in labels:
        kind = kind_of(label)
        if kind is None or not declares(table, kind):
            lines.append(f"sandbox grant: {label} declares nothing")
        else:
            asked.append((label, kind))
    if not asked:
        return Grant(number, (), tuple(lines))
    try:
        events: tuple[LabelEvent, ...] | None = reads.label_events(number)
    except ShipmillError:
        events = None
    access: dict[str, bool] = {}
    by: dict[str, list[GrantKind]] = {}
    for label, kind in asked:
        actor = None if events is None else labeler(events, label)
        if actor is None:
            lines.append(f"sandbox grant refused: {label} by {UNKNOWN}")
            continue
        if actor.bot or actor.login == app_login or not trusted(actor.login, reads, access):
            lines.append(f"sandbox grant refused: {label} by @{actor.login}")
            continue
        kinds = by.setdefault(actor.login, [])
        if kind not in kinds:
            kinds.append(kind)
    given = [
        f"sandbox grant #{number}: {', '.join(k.value for k in GrantKind if k in ks)} by @{login}"
        for login, ks in by.items()
    ]
    opened = tuple(k for k in GrantKind if any(k in ks for ks in by.values()))
    return Grant(number, opened, (*given, *lines))


def trusted(login: str, reads: GrantReads, access: dict[str, bool]) -> bool:
    """Whether login has write access or above to the repo, read once per login; an access read
    that fails is no access"""
    if login not in access:
        try:
            access[login] = reads.credit_permission(login) in WRITE_OR_ABOVE
        except ShipmillError:
            access[login] = False
    return access[login]
