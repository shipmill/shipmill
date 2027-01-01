"""#3843: everything a gate's state folder keeps that `shipmill status` answers from: the last full read and the
last walk's rows (`store.kept_report`), the sweep, tier 6's triage readings (spec 103) and the item cache's list
of the open items (D-211). It reads files alone, never GitHub.
"""

import dataclasses
from collections.abc import Callable, Iterable
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.item_identity import hand_subject
from shipmill.domain.gate.kept_report import IssueReadings, Kept, Open
from shipmill.domain.gate.taken_again import KeptItems
from shipmill.domain.gate.triage_line import issue_of
from shipmill.domain.gate.watch_feedback import with_named
from shipmill.domain.grammar import zoned as moment
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.triage_patch import KEPT
from shipmill.domain.items.triage_rows import printed_json
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.reference import ItemRef
from shipmill.store.cache import Cache, NoReads, kept_facts
from shipmill.store.files import NAME
from shipmill.store.gate_snapshot import SNAPSHOT, snapshot_of, snapshot_roles
from shipmill.store.kept_report import load_report, load_walk
from shipmill.store.walk_records import SWEEP, load_swept


def load_readings(state: Path) -> IssueReadings | None:
    """The triage readings snapshot.json keeps (spec 103, Part 3), as `state triage` prints them"""
    found = snapshot_of(state / SNAPSHOT)
    if found is None or found.at is None:
        return None
    roles = snapshot_roles(found)
    rows = [{k: v for k, v in row.items() if k not in KEPT} for row in found.triage.values()]
    flying = [bool(row.get("flight")) for row in found.triage.values()]
    try:
        issues = tuple(TriageRow.of(printed_json(r, roles, f)) for r, f in zip(rows, flying, strict=True))
        for issue in issues:
            issue_of(issue)  # as `status` reads it
    except TypeError, ValueError, ShipmillError:  # a key or a value of another release's row
        return None
    return IssueReadings(moment(found.at, "read"), issues, "--trusted-only" in found.flags)


def load_open(folder: Path, repo: str, mounts: Callable[[], str]) -> Open | None:
    """The item cache's list of repo's open items, whatever its age (D-211), with no GitHub call; None without
    a cache or a kept list"""
    if not (folder / NAME).is_file():
        return None
    cache = Cache(folder, NoReads(), listed_mounts=mounts())
    try:
        kept = cache.kept_listing(repo)
        if kept is None:
            return None
        listing, at = kept
        pulls = {}
        for number in (n for n, item in listing.items.items() if item.kind is Kind.PULL):
            known = cache.known(ItemRef(repo, number))
            if known is not None and known.facts.pull is not None:
                pulls[number] = (known.read_at, known.facts.pull)
        return Open(at, listing, pulls)
    finally:
        cache.close()


def kept_items(
    state: Path, repo: str, hands: Iterable[str], opened: Open | None, mounts: Callable[[], str]
) -> KeptItems:
    """#4028: what this host keeps of the items the gate handed out, by its hands' keys, for `status` and `factory` to
    say when it takes each again. opened: the open items' list. An item cache that can't be read leaves it unknown"""
    refs = [ItemRef(repo, found[1]) for found in map(hand_subject, hands) if found is not None]
    given = {ref.number: known.updated_at for ref, known in kept_facts(state, refs, mounts()).facts.items()}
    updated = {number: moment(at, "updated_at") for number, at in given.items() if at is not None}
    listing, at = (None, None) if opened is None else (opened.listing, opened.at)
    return KeptItems(listing, at, updated)


def load_kept(state: Path, repo: str, mounts: Callable[[], str]) -> Kept:
    """Everything the state folder keeps for `shipmill status`. A sweep.json or an item cache that can't be
    read is a part this host doesn't keep; the gate check says what is wrong with the first"""
    try:
        swept = load_swept(state / SWEEP)
        if swept is not None:
            swept = dataclasses.replace(swept, rows=tuple(with_named(row) for row in swept.rows))
    except ShipmillError, ValueError:  # a ValueError: a feedback row of another release's words
        swept = None
    try:
        listed = load_open(state, repo, mounts)
    except ShipmillError:
        listed = None
    return Kept(load_report(state), load_walk(state), swept, load_readings(state), listed)
