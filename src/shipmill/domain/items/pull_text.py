"""What a pull request's body names: the issue a spec is for, the one a build is part of and the failed run
it repairs, by the `item` pair that opens shipmill's own body, or by the reading bound to a person's (spec
160). A `Spec for`, `Part of` or `Repairs` line counts for nothing"""

from shipmill.domain.items import item_marks
from shipmill.domain.marks.codec import Marker, Token
from shipmill.domain.reference import ItemRef


def spec_refs(body: str, reading: Marker | None = None) -> list[tuple[str | None, int]]:
    """The issue a spec pull request is for: its owner/repo, None for a plain `#N`, and its number"""
    if item_marks.signed(body):
        own = item_marks.spec_for(body)
        return [] if own is None else [own]
    ref = _read(reading, "spec_for")
    return [] if ref is None else [(None if ref.repo == item_marks.HOME else ref.repo, ref.number)]


def part_of(body: str, reading: Marker | None) -> int | None:
    """The issue of its own repo a pull request builds part of (spec 160 E1)"""
    if item_marks.signed(body):
        return item_marks.part_of(body)
    ref = _read(reading, "part_of")
    return ref.number if ref is not None and ref.repo == item_marks.HOME else None


def repairs_of(body: str, reading: Marker | None = None) -> list[str]:
    """The failed run's URL a pull request repairs: shipmill's own body (D-62) by the `item repairs=` pair
    that opens it (spec 160); a person's by the `read repairs=` of the reading bound to it. A `Repairs:`
    line counts for nothing"""
    if item_marks.signed(body):
        found = item_marks.read(body, item_marks.HOME)
        return [] if found is None or found.repairs is None else [found.repairs]
    named = None if reading is None else reading.values.get("repairs")
    return [] if not isinstance(named, Token) else [named.text]


def _read(reading: Marker | None, key: str) -> ItemRef | None:
    ref = None if reading is None else reading.values.get(key)
    return ref if isinstance(ref, ItemRef) else None
