"""How a new release's answer to a probe differs from the previous release's (spec 084), and the probes a pull
request's body says it changes the answers of"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from shipmill.domain.release.health import HttpResponse


class Verdict(StrEnum):
    """What one probe found, comparing the new release's answer with the previous one's"""

    SAME = "same"
    DIFFERENT = "different"
    UNSTABLE = "unstable"  # the previous release's own answers differ beyond what the compare removes
    UNCHECKED = "unchecked"  # the previous release gave no HTTP answer


type JsonPath = tuple[str, ...]  # a JSON pointer's segments, unescaped
_NOT_JSON = object()
_GONE = object()  # an array element removed from both sides, so the indices after it still line up
_MAX_DEPTH = 64  # nesting deeper than this is compared as text


class Pointer(Protocol):
    """A JSON pointer a probe's `ignore` names"""

    def matches(self, path: JsonPath) -> bool: ...


def _json(body: str) -> object:
    """The body's JSON value, or _NOT_JSON"""
    try:
        value: object = json.loads(body)
    except ValueError, RecursionError:  # JSONDecodeError, or an integer past Python's digit limit
        return _NOT_JSON
    level = [value]
    for _ in range(_MAX_DEPTH):
        level = [v for x in level for v in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else ())]
        if not level:
            return value
    return _NOT_JSON


def _differing(
    a: object, b: object, at: JsonPath, found: set[JsonPath], lengths: dict[JsonPath, tuple[int, int]] | None = None
) -> None:
    """Add each pointer at which two JSON values differ: a key one side lacks, an array whose
    length differs (its two lengths into lengths), or a scalar of another type or value"""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(a.keys() | b.keys()):
            if key in a and key in b:
                _differing(a[key], b[key], (*at, key), found, lengths)
            else:
                found.add((*at, key))
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            _differing(x, y, (*at, str(i)), found, lengths)
    elif type(a) is not type(b) or a != b:
        found.add(at)
        if lengths is not None and isinstance(a, list) and isinstance(b, list):
            lengths[at] = (len(a), len(b))


def _strip(value: object, ignore: Sequence[Pointer], noise: set[JsonPath], at: JsonPath) -> object:
    """The value without what an ignore pointer or a noise pointer names"""

    def gone(path: JsonPath) -> bool:
        return path in noise or any(p.matches(path) for p in ignore)

    if isinstance(value, dict):
        return {k: _strip(v, ignore, noise, (*at, k)) for k, v in value.items() if not gone((*at, k))}
    if isinstance(value, list):
        return [_GONE if gone((*at, str(i))) else _strip(v, ignore, noise, (*at, str(i))) for i, v in enumerate(value)]
    return value


@dataclass(frozen=True, slots=True)
class Difference:
    """How a probe's new answer differs from the previous release's, in what a public incident
    may show: the HTTP statuses, the pointers, an array's lengths, a fixed note; never a value"""

    before: int  # the previous release's HTTP status
    after: int | None  # the new release's; None: no HTTP answer
    pointers: tuple[JsonPath, ...] = ()  # where two JSON answers differ, sorted
    lengths: tuple[tuple[JsonPath, int, int], ...] = ()  # an array's length on each side, by pointer
    note: str = ""  # shipmill's own words for a difference no pointer names


def judged(
    previous: Sequence[HttpResponse], new: HttpResponse | None, ignore: Sequence[Pointer]
) -> tuple[Verdict, Difference | None]:
    """The new release's answer against the previous release's, the first of them the one
    compared with, the others telling the previous release's own noise; how it differs, when
    it does"""
    reference = previous[0]
    if any(p.status != reference.status for p in previous):
        return Verdict.UNSTABLE, None
    if new is None:
        return Verdict.DIFFERENT, Difference(reference.status, None, note="no HTTP answer")
    if new.status != reference.status:
        return Verdict.DIFFERENT, Difference(reference.status, new.status)
    parsed = [_json(p.body) for p in previous]
    if all(v is not _NOT_JSON for v in parsed):
        noise: set[JsonPath] = set()
        for other in parsed[1:]:
            _differing(parsed[0], other, (), noise)
        if () in noise:  # the whole answer changes by itself
            return Verdict.UNSTABLE, None
        theirs = _json(new.body)
        if theirs is _NOT_JSON:
            return Verdict.DIFFERENT, Difference(reference.status, new.status, note="the answer is no longer JSON")
        found: set[JsonPath] = set()
        lengths: dict[JsonPath, tuple[int, int]] = {}
        _differing(_strip(parsed[0], ignore, noise, ()), _strip(theirs, ignore, noise, ()), (), found, lengths)
        if not found:
            return Verdict.SAME, None
        pointers = tuple(sorted(found))
        sized = tuple((p, *lengths[p]) for p in pointers if p in lengths)
        return Verdict.DIFFERENT, Difference(reference.status, new.status, pointers, sized)
    if any(p.body != reference.body for p in previous):
        return Verdict.UNSTABLE, None
    if new.body == reference.body:
        return Verdict.SAME, None
    return Verdict.DIFFERENT, Difference(reference.status, new.status, note="the text differs")


_CHANGES = re.compile(r"^[ \t]*Changes answers:(?P<names>.*)$", re.MULTILINE)


def changes_answers(body: str) -> frozenset[str]:
    """The probes a pull request body's `Changes answers: <name>, <name>` lines name"""
    named = (n.strip().strip("`").strip() for found in _CHANGES.finditer(body) for n in found["names"].split(","))
    return frozenset(n for n in named if n)
