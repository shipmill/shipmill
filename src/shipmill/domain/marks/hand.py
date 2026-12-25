"""A marker pair in a text a session gives: which kinds a session never writes, and the command that
writes each. `held` is asked of every text that goes to GitHub as an agent's (S-160-3, S-160-7)"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks.codec import (
    AGENT_KIND,
    FILED_KIND,
    MARKS,
    Malformed,
    Marker,
    Writer,
    opening_lines,
    signed,
    spelled,
    written,
)

OPERATION_WRITES: Mapping[str, str] = MappingProxyType(
    {
        "needs-decision": "decision ask",
        "relay-refused": "decision ask --relay-refused <reason>",
        "decided": "decision decide",
        "answers": "decision answer",
        "relay": "decision answer",
        "decision-note": "decision note",
        "status": "progress",
        "reverted": "revert open",
        "waits-on": "wait",
        "review": "review record",
        "findings": "review record --findings",
        "writer": "review record --writer",
        "propose": "propose",
        "tag": "propose",
        "incident": "operate",
        "pool-review": "pool review",
        "pool-run": "pool review",
        "pool-state": "pool review",
        "upgrade": "upgrade --propose",
        "permission": "gate",
        "readings": "readings record",
        "read": "readings record",
        FILED_KIND: "gh issue create",  # from the session's environment, never the body
    }
)
"""The command that writes each kind no session writes. A kind left out fails at import"""

_GUARDED = {kind.name for kind in MARKS.values() if Writer.SESSION not in kind.writers}
if set(OPERATION_WRITES) != _GUARDED:
    raise ShipmillError(f"OPERATION_WRITES and the registry differ on {sorted(_GUARDED ^ set(OPERATION_WRITES))}")

ANY = "shipmill/shipmill"
"""A reference's repo only spells it, so any repo reads whether a pair is well formed"""


def held(text: str, composed: Collection[str] = ()) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """The pairs of a text that a session may not send, each with its line's number: the kinds an
    operation alone writes, less those `composed` by the operation that sends it, and why each
    malformed pair of a known kind is none"""
    hand, broken = [], []
    for line, kind, found in written(text, ANY):
        if kind is None or kind not in MARKS or kind == AGENT_KIND:
            continue
        if isinstance(found, Malformed):
            broken.append((line, found.why))
        elif found.unknown:
            broken.append((line, f"kind {kind} has no keys {', '.join(found.unknown)}"))
        elif kind in OPERATION_WRITES and kind not in composed:
            hand.append((line, kind))
    return hand, broken


@dataclass(frozen=True, slots=True)
class _Pair:
    line: int
    kind: str
    keys: frozenset[tuple[str, str]]
    opens: bool  # among the pairs that open the text, where alone a pair counts


def _pairs(text: str) -> list[_Pair]:
    opens = opening_lines(text)
    return [
        _Pair(line, found.kind, frozenset(spelled(found).items()), line in opens)
        for line, _, found in written(text, ANY)
        if isinstance(found, Marker)
    ]


def added(text: str, was: str, composed: Collection[str] = ()) -> list[tuple[int, str]]:
    """The pairs an edit of `was` into `text` writes by hand, each with its line's number: a kind an
    operation alone writes, with keys `was` doesn't hold in the same place. One quoted further down
    and moved among the opening pairs is written, since a pair counts only there"""
    held = {(one.kind, one.keys, opens) for one in _pairs(was) for opens in {one.opens, False}}
    return [
        (one.line, one.kind)
        for one in _pairs(text)
        if one.kind in OPERATION_WRITES and one.kind not in composed and (one.kind, one.keys, one.opens) not in held
    ]


def dropped(text: str, was: str) -> list[tuple[str, str]]:
    """The pairs that open shipmill's own text `was` and that an edit into `text` drops or changes,
    each as its kind and its two lines: a kind an operation alone writes, an item's `spec_for`, and a
    verdict, whose word a session may change unless `triage verdict` wrote it"""
    kept = {fact for one in _pairs(text) if one.opens for fact in _facts(one)}
    lines = was.splitlines()
    return [
        (one.kind, "\n".join(lines[one.line - 2 : one.line]))
        for one in (_pairs(was) if signed(was) else [])
        if one.opens and (facts := _facts(one)) and facts[-1] not in kept
    ]


def _facts(pair: _Pair) -> list[tuple[str, frozenset[tuple[str, str]]]]:
    """What a pair records that an edit has to keep, the narrowest last; none for one a session may drop"""
    if pair.kind in OPERATION_WRITES:
        return [(pair.kind, pair.keys)]
    if pair.kind == "verdict":
        by_operation = pair.keys & {("word", "implement")}
        return [(pair.kind, frozenset()), *([(pair.kind, by_operation)] if by_operation else [])]
    spec_for = frozenset(key for key in pair.keys if key[0] == "spec_for") if pair.kind == "item" else None
    return [(pair.kind, spec_for)] if spec_for else []
