"""Spec 117: an open item's state labels, and `shipmill labels`, which sets them.

An open issue or pull request carries its state on GitHub as labels of three groups:
`holder:<holder>`, who holds it in `queue`'s terms (spec 094), always one; `step:<kind>`, the
kind of its next step, when its record has one; and `zone:<id>`, the zone of its open
needs-decision question (D-130). They are output only: shipmill writes them from the record
`queue` and `status --item` build, nobody sets one by hand, and nothing reads a state from one.
No other label is read or changed here.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.app_gh import DECISION_LABEL
from shipmill.errors import ReleaseError
from shipmill.item_status import Holder, Kind, Step
from shipmill.label_reconcile import HOLDER as HOLDER  # the names, where the walk reads them too
from shipmill.label_reconcile import PREFIXES as PREFIXES
from shipmill.label_reconcile import STEP as STEP
from shipmill.label_reconcile import ZONE as ZONE
from shipmill.label_reconcile import is_state as is_state
from shipmill.queue import Item

KEY = "state_labels"  # the [agents] key that switches the writes on (S-117-10)
SCHEMA = 1
# every page of the open issues and pull requests, one JSON line each: number, whether it is a
# pull request, and its labels (GitHub's issues list holds the pull requests too)
OPEN_JQ = '.[] | [.number, has("pull_request"), [.labels[].name]] | @json'
LABELS_JQ = ".[].name"  # every page of the repo's label names
WRITTEN = "written by shipmill"  # S-117-9: each description says whose the label is
COLORS = {HOLDER: "1d76db", STEP: "5319e7", ZONE: "fbca04"}
HOLDER_SAYS = {
    Holder.MAINTAINER: "Waits on the maintainer",
    Holder.AGENT: "An agent takes it",
    Holder.ATTENTION: "Needs attention: the gate's record holds it",
    Holder.PEOPLE: "Waits on people",
    Holder.ELSEWHERE: "Waits elsewhere",
    Holder.POSTPONED: "Postponed",
    Holder.NOBODY: "Waits on nobody: an event moves it",
}
STEP_SAYS = {
    Step.DECIDE: "Next step: the maintainer answers a question or settles it",
    Step.ACCEPT: "Next step: the maintainer accepts, declines or edits a proposal",
    Step.LAND: "Next step: its pull request moves to its merge",
    Step.BUILD: "Next step: an agent builds it",
    Step.INTAKE: "Next step: a product intake pass",
    Step.TRIAGE: "Next step: a triage pass",
    Step.PERSON: "Next step: a person's step",
}


def labels(item: Item, zone: str | None) -> tuple[str, ...]:
    """S-117-4: the item's state labels from its queue record and the zone of its open
    question: its holder always, its step kind when it has one, the zone when one is given"""
    found = [HOLDER + item.holder.value]
    if item.step is not None:
        found.append(STEP + item.step.value)
    if zone is not None:
        found.append(ZONE + zone)
    return tuple(found)


def group(name: str) -> str:
    """The prefix of a state label's group"""
    found = next((prefix for prefix in PREFIXES if name.startswith(prefix)), None)
    if found is None:
        raise ValueError(f"{name!r} is no state label")
    return found


def description(name: str) -> str:
    """S-117-9: what a state label says, and that shipmill writes it"""
    prefix = group(name)
    value = name.removeprefix(prefix)
    if prefix == HOLDER:
        said = HOLDER_SAYS[Holder(value)]
    elif prefix == STEP:
        said = STEP_SAYS[Step(value)]
    else:
        said = f"Its open question's zone: {value}"
    return f"{said} ({WRITTEN})"


@dataclass(frozen=True, slots=True)
class Open:
    """One open issue or pull request as the labels read gives it"""

    number: int
    kind: Kind
    labels: frozenset[str]

    @property
    def asked(self) -> bool:
        """S-117-5: it carries the needs-decision label, so its question's zone is read"""
        return DECISION_LABEL in self.labels


def parse_open(out: str) -> dict[int, Open]:
    """The open items by number, from OPEN_JQ's lines; anything else is refused"""
    found: dict[int, Open] = {}
    for line in out.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise ReleaseError(f"the open items' labels can't be read: gh printed {line[:80]!r}, not JSON") from None
        if (
            not isinstance(row, list)
            or len(row) != 3
            or isinstance(row[0], bool)
            or not isinstance(row[0], int)
            or not isinstance(row[1], bool)
            or not isinstance(row[2], list)
            or not all(isinstance(name, str) for name in row[2])
        ):
            raise ReleaseError(f"the open items' labels can't be read: gh printed {line[:80]!r}, not an item")
        found[row[0]] = Open(row[0], Kind.PULL if row[1] else Kind.ISSUE, frozenset(row[2]))
    return found


@dataclass(frozen=True, slots=True)
class Change:
    """One item the command sets: the labels the function gives, and what differs on GitHub"""

    number: int
    kind: Kind
    labels: tuple[str, ...]
    add: tuple[str, ...]
    remove: tuple[str, ...]

    @property
    def changed(self) -> bool:
        return bool(self.add or self.remove)

    @property
    def line(self) -> str:
        """S-117-6: `#N <kind>: +holder:agent -holder:maintainer`"""
        edits = [*(f"+{name}" for name in self.add), *(f"-{name}" for name in self.remove)]
        return f"#{self.number} {self.kind.value}: {' '.join(edits)}"

    def record(self) -> dict[str, object]:
        return {
            "number": self.number,
            "kind": self.kind.value,
            "labels": list(self.labels),
            "add": list(self.add),
            "remove": list(self.remove),
        }


def change(item: Open, wanted: Sequence[str]) -> Change:
    """S-117-7, S-117-8: the wanted state labels the item lacks, and each state label it
    carries that isn't wanted; no other label is counted"""
    add = tuple(name for name in wanted if name not in item.labels)
    remove = tuple(sorted(name for name in item.labels if is_state(name) and name not in wanted))
    return Change(item.number, item.kind, tuple(wanted), add, remove)


@dataclass(frozen=True, slots=True)
class Plan:
    """What one run sets: each item's change, ascending, and the labels the repo lacks"""

    repo: str
    changes: tuple[Change, ...]
    create: tuple[str, ...]

    def text(self) -> str:
        changed = [c for c in self.changes if c.changed]
        lines = [c.line for c in changed]
        lines.append(f"{len(changed)} changed, {len(self.changes) - len(changed)} unchanged")
        return "\n".join(lines) + "\n"

    def record(self) -> dict[str, object]:
        return {
            "schema": SCHEMA,
            "repo": self.repo,
            "created": list(self.create),
            "items": [c.record() for c in self.changes],
        }


class Hub(Protocol):
    """The command's GitHub calls: the reads as the reading commands read, the writes as
    `shipmill gh` writes (S-117-12)"""

    def open_items(self) -> dict[int, Open]:
        """S-117-13: every open issue and pull request with its labels, one paged read"""

    def repo_labels(self) -> frozenset[str]:
        """The repo's label names, read only when an item gets a state label no open item carries"""

    def create(self, name: str, description: str, color: str) -> None: ...

    def add(self, number: int, names: Sequence[str]) -> None:
        """S-117-7: the missing state labels, in one call"""

    def remove(self, number: int, name: str) -> None: ...


@dataclass(frozen=True, slots=True)
class Request:
    items: tuple[int, ...]  # --item, repeatable; empty: every open item
    dry_run: bool = False
    clear: bool = False
    as_json: bool = False


def refuse_off(request: Request, enabled: bool, config: str) -> None:
    """S-117-10: without the key the command writes nothing; --dry-run and --clear run"""
    if not enabled and not request.dry_run and not request.clear:
        raise ReleaseError(
            f"labels writes only with [agents] {KEY} = true in {config}; without it shipmill writes no state "
            "label. `labels --dry-run` shows what it would set, and `labels --clear` takes the state labels down"
        )


def plan(
    request: Request,
    repo: str,
    opened: Mapping[int, Open],
    records: Callable[[], Mapping[int, Item]],
    zone: Callable[[int], str | None],
    hub: Hub,
) -> Plan:
    """S-117-6 to S-117-9, S-117-11, S-117-13: each item's change, from one read of the facts
    (none with --clear, which wants no label), the zone read only for an item labelled
    needs-decision, and the repo's labels only when an item gets one no open item carries"""
    missing = [n for n in request.items if n not in opened]
    if missing:
        raise ReleaseError(
            f"--item {missing[0]}: #{missing[0]} is no open issue or pull request of {repo}; nothing was written"
        )
    numbers = sorted(set(request.items) if request.items else opened)
    wanted: dict[int, tuple[str, ...]] = {}
    if request.clear:
        wanted = dict.fromkeys(numbers, ())
    else:
        found = records()
        for n in numbers:
            item = found.get(n)
            if item is None:  # opened between the two reads: the next run sets it
                if n in request.items:
                    raise ReleaseError(f"--item {n}: #{n} opened while the repo was read; run labels again")
                continue
            wanted[n] = labels(item, zone(n) if opened[n].asked else None)
    changes = tuple(change(opened[n], wanted[n]) for n in sorted(wanted))
    carried = frozenset(name for item in opened.values() for name in item.labels)
    return Plan(repo, changes, lacking(changes, carried, hub))


def lacking(changes: Sequence[Change], carried: frozenset[str], hub: Hub) -> tuple[str, ...]:
    """S-117-9: the labels the changes add that the repo lacks, its labels read only when one
    of them is on no item read (carried)"""
    unseen = sorted({name for c in changes for name in c.add if name not in carried})
    known = hub.repo_labels() if unseen else frozenset()
    return tuple(name for name in unseen if name not in known)


def item_plan(repo: str, item: Open, wanted: Sequence[str], hub: Hub) -> Plan:
    """S-117-19: one item set to the labels its `status --item --json` record names, with no
    read of the repo's facts; a name outside the three groups is refused before any write"""
    strange = [name for name in wanted if not is_state(name)]
    if strange:
        raise ReleaseError(f"{strange[0]!r} is no state label, so #{item.number}'s labels stay as they are")
    found = change(item, tuple(wanted))
    return Plan(repo, (found,), lacking((found,), item.labels, hub))


def apply(found: Plan, hub: Hub) -> None:
    """S-117-7, S-117-9: create the labels the repo lacks, then each item's adds in one call and
    its removes one by one; a failed write stops there, and what is written stays written"""
    for name in found.create:
        hub.create(name, description(name), COLORS[group(name)])
    for c in found.changes:
        if c.add:
            hub.add(c.number, c.add)
        for name in c.remove:
            hub.remove(c.number, name)


def reconcile(
    numbers: Sequence[int],
    repo: str,
    records: Callable[[], Mapping[int, Item]],
    zone: Callable[[int], str | None],
    hub: Hub,
) -> tuple[int, ...]:
    """S-117-16: a gate tick's set of these items, as `labels --item` sets them, and the items
    it wrote on. An item no longer open is left out, and with none left the repo's facts aren't
    read; one opened while they were read is left to the tick that lists it next"""
    opened = hub.open_items()
    still = tuple(n for n in numbers if n in opened)
    if not still:
        return ()
    found = records()
    still = tuple(n for n in still if n in found)
    if not still:
        return ()
    planned = plan(Request(still), repo, opened, lambda: found, zone, hub)
    apply(planned, hub)
    return tuple(c.number for c in planned.changes if c.changed)


def run(
    request: Request,
    repo: str,
    records: Callable[[], Mapping[int, Item]],
    zone: Callable[[int], str | None],
    hub: Hub,
    say: Callable[[str], object],
) -> int:
    """`shipmill labels`: read, print what differs, and unless --dry-run write it"""
    found = plan(request, repo, hub.open_items(), records, zone, hub)
    if not request.dry_run:
        apply(found, hub)
    say(json.dumps(found.record()) + "\n" if request.as_json else found.text())
    return 0
