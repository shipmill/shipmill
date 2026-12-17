"""Spec 160: the text of shipmill's markers, the one codec between a `model.Marker` and the
lines that spell it on GitHub.

A marker is one line, `<!-- shipmill:<kind>( <key>=<value>)* -->`, right under its visible line,
which says the same in words. `render` writes the pair and `parse` reads a text's pairs back. The
kinds, their keys' types and the visible lines' templates are `model.MARKS`'s; this module holds
the grammar alone and no rule, as `item_cache` holds the facts codec.
"""

import datetime as dt
import re
from collections.abc import Callable, Mapping, Sequence

from shipmill.errors import ReleaseError
from shipmill.model import (
    AGENT_KIND,
    MARKS,
    Author,
    ItemRef,
    Malformed,
    Marker,
    MarkKey,
    MarkScalar,
    MarkSpot,
    MarkValue,
)

OPEN = "<!-- shipmill"  # every marker line opens so; a line holding it elsewhere is malformed
_PREFIX = OPEN + ":"
_CLOSE = " -->"
_KIND = re.compile(r"[a-z][a-z0-9-]*")
# spec 050's agent marker line, any attributes after a space (`<!-- shipmill:agent via=gh -->`)
AGENT_LINE = re.compile(rf"{OPEN}:{AGENT_KIND}(?:\s[^>]*)?-->")
_MARKER_LINE = re.compile(rf"^\s*{OPEN}:[^>]*-->\s*$")
# A line that looks like any shipmill marker, in the grammar or not, a legacy `shipmill-` spelling
# or loose spaces included: what a writer refuses in text handed to it (S-150-11)
_MARKER_LIKE = re.compile(r"\s*<!--\s*shipmill[:-].*-->\s*")
_KEY = re.compile(r"[a-z][a-z0-9_]*")
# A value's characters: none of space, > and %, but as a %XX escape of one of them or of the comma
# that separates a list's values; no control character
_ESCAPES = {" ": "%20", ">": "%3E", "%": "%25", ",": "%2C"}
_UNESCAPES = {code: char for char, code in _ESCAPES.items()}
_RAW = re.compile(r"(?:[^\s\x00-\x1f\x7f>%,]|%(?:20|3E|25|2C))+")
_ESCAPE = re.compile(r"%(?:20|3E|25|2C)")


def _escape(text: str) -> str:
    return "".join(_ESCAPES.get(char, char) for char in text)


def _unescape(text: str) -> str:
    return _ESCAPE.sub(lambda found: _UNESCAPES[found[0]], text)


def _spell(key: MarkKey, value: MarkValue, repo: str) -> str:
    many: tuple[MarkScalar, ...] = value if isinstance(value, tuple) else (value,)
    return ",".join(_escape(one.shown(repo) if isinstance(one, ItemRef) else key.text(one)) for one in many)


def render(marker: Marker) -> tuple[str, str]:
    """S-160-3, S-160-8: the visible line and the marker line of a marker, refusing a kind or a
    key the registry doesn't list and a value its key's type refuses, so the parser takes back
    every pair it writes"""
    kind = MARKS.get(marker.kind)
    if kind is None:
        raise ReleaseError(f"{marker.kind!r} is no marker kind model.MARKS lists")
    if marker.unknown:
        raise ReleaseError(f"kind {marker.kind} has no keys {', '.join(marker.unknown)}")
    parts = [f"{_PREFIX}{kind.name}"]
    for key in kind.keys:  # the registry's order, so one marker is always spelled alike
        if key.name in marker.values:
            parts.append(f"{key.name}={_spell(key, marker.values[key.name], marker.repo)}")
    return kind.visible(marker.values, marker.repo), " ".join(parts) + _CLOSE


def _signed(lines: Sequence[str]) -> bool:
    """Whether a text's lines carry the agent marker on a line of its own (D-62)"""
    agent = f"{_PREFIX}{AGENT_KIND}{_CLOSE}"
    return any(line.strip(" ") == agent for line in lines)


def marker_like(line: str) -> bool:
    """Whether a whole line looks like a shipmill marker line, in the grammar or not (S-150-11): a
    writer refuses one in text it is handed, so no hand-written marker reaches GitHub"""
    return _MARKER_LIKE.fullmatch(line) is not None


def marker_line(line: str) -> bool:
    """Whether a line is a marker line of the grammar's shape, whole, past spaces: what a reader
    that shows a text's prose leaves out (the retro's report, pr_gate.py's first line)"""
    return _MARKER_LINE.match(line) is not None


def signed(text: str) -> bool:
    """Whether a text carries the agent marker on a line of its own (D-62), as `opening` reads it:
    a text without it is a person's prose"""
    return _signed(text.splitlines())


def _own(lines: Sequence[str], author: Author, app: str | None) -> bool:
    """S-160-6: whether a text is shipmill's own (D-62): it carries the agent marker on a line
    of its own, and where the App is set, the App wrote it"""
    return _signed(lines) and (app is None or author.login == app)


def own(text: str, author: Author, app: str | None) -> bool:
    """S-160-6: whether a text is shipmill's own (D-62), so its markers count"""
    return _own(text.splitlines(), author, app)


class _Refused(Exception):
    """One marker line that breaks the grammar, and why"""


def _read(line: str, repo: str, above: str | None, spot: MarkSpot | None) -> Marker:
    body = line.lstrip(" ")
    if not body.startswith(OPEN):
        raise _Refused("text before the marker")
    if not body.startswith(_PREFIX):
        raise _Refused(f"{body.split()[0]!r} is no shipmill: spelling")
    if not body.endswith(_CLOSE):
        raise _Refused("text after the marker" if "-->" in body else "no closing -->")
    inner = body[len(_PREFIX) : -len(_CLOSE)]
    tokens = inner.split(" ")
    if any(not token for token in tokens):
        raise _Refused("more than one space between parts")
    name, pairs = tokens[0], tokens[1:]
    if ":" in name:
        raise _Refused(f"{name!r}: a shipmill:<kind>: spelling")
    if _KIND.fullmatch(name) is None:
        raise _Refused(f"{name!r} is no kind")
    seen: dict[str, str] = {}
    for pair in pairs:
        word, equals, value = pair.partition("=")
        if not equals:
            raise _Refused(f"positional token {pair!r}")
        if _KEY.fullmatch(word) is None:
            raise _Refused(f"{word!r} is no key")
        if word in seen:
            raise _Refused(f"key {word} given twice")
        if any(_RAW.fullmatch(part) is None for part in value.split(",")):
            raise _Refused(f"key {word}'s value {value!r} holds a character the grammar escapes, or none")
        seen[word] = value
    try:
        marker = typed(name, seen, repo, spot)
    except ReleaseError as error:
        raise _Refused(str(error)) from error
    kind = MARKS.get(name)
    # A newer shipmill's kind or key may show in its visible line, so only a marker of a kind and
    # keys this registry knows is held to the line its template renders
    _visible_above(above, None if kind is None or marker.unknown else kind.visible(marker.values, repo))
    return marker


def typed(name: str, keys: Mapping[str, str], repo: str, spot: MarkSpot | None = None) -> Marker:
    """S-160-1, S-160-20: a marker from its kind and its keys as its line spells them, each value
    typed through `model.MARKS`; a kind or a key the registry doesn't know is kept by name and
    spelling, unknown. A value its key's type refuses, or a required key missing, is refused as
    a ReleaseError naming why. The item cache decodes its rows through it, so a row written
    before the registry knew a kind or a key decodes after it does"""
    kind = MARKS.get(name)
    if kind is None:
        return Marker(name, {}, repo, spot, tuple(keys), keys)
    values: dict[str, MarkValue] = {}
    unknown: dict[str, str] = {}
    for key_name, raw in keys.items():
        key = kind.key(key_name)
        if key is None:
            unknown[key_name] = raw
            continue
        texts = raw.split(",")
        if len(texts) > 1 and not key.many:
            raise ReleaseError(f"key {key_name} holds one value, got a list")
        try:
            read = tuple(key.read(_unescape(text), repo) for text in texts)
            values[key_name] = read if key.many else read[0]
            key.check(values[key_name])
        except ReleaseError as error:
            raise ReleaseError(f"key {key_name}: {error}") from error
    missing = [k.name for k in kind.keys if k.required and k.name not in values]
    if missing:
        raise ReleaseError(f"kind {name} misses its required keys {', '.join(missing)}")
    return Marker(name, values, repo, spot, tuple(unknown), unknown)


def spelled(marker: Marker) -> dict[str, str]:
    """S-160-19: a marker's keys as its line spells them, an unknown key's as it was read, so
    `typed` gives the same marker back"""
    kind = MARKS.get(marker.kind)
    found: dict[str, str] = {}
    if kind is not None:
        for key in kind.keys:
            if key.name in marker.values:
                found[key.name] = _spell(key, marker.values[key.name], marker.repo)
    missing = [name for name in marker.unknown if name not in marker.raw]
    if missing:
        raise ReleaseError(f"kind {marker.kind}'s unknown keys {', '.join(missing)} were read with no spelling")
    return found | dict(marker.raw)


def _visible_above(above: str | None, expected: str | None) -> None:
    if above is None or not above.strip() or OPEN in above:
        raise _Refused("no visible line above the marker")
    if expected is not None and above.strip() != expected:
        raise _Refused(f"its visible line says {above.strip()!r}, its keys say {expected!r}")


def _markers(
    lines: Sequence[str], repo: str, spot: Callable[[int, bool], MarkSpot | None]
) -> tuple[Marker | Malformed, ...]:
    """The markers of a text's lines in line order, as `parse` and `marks` read them: the one
    loop over the grammar. spot gives a marker's spot from its line, counted from 1, and whether
    its pair opened the text"""
    first = next((n for n, line in enumerate(lines) if line.strip()), None)
    found: list[Marker | Malformed] = []
    for index, line in enumerate(lines):
        if OPEN not in line:
            continue
        above = lines[index - 1] if index else None
        try:
            found.append(_read(line, repo, above, spot(index + 1, index - 1 == first)))
        except _Refused as refused:
            found.append(Malformed(index + 1, str(refused)))
    return tuple(found)


def parse(
    text: str, author: Author, at: dt.datetime, repo: str, *, app: str | None = None
) -> tuple[Marker | Malformed, ...]:
    """S-160-1, S-160-6, S-160-8: the markers of a text in line order, each a `model.Marker`
    with typed values, and a `model.Malformed` for each line holding `<!-- shipmill` that breaks
    the grammar or disagrees with its visible line. A text that is not shipmill's own (D-62) is
    a person's prose and holds none. `app` is the App's login where the App is set"""
    lines = text.splitlines()
    if not _own(lines, author, app):
        return ()
    return _markers(lines, repo, lambda line, head: MarkSpot(line, head, author, at))


def written(text: str, repo: str) -> tuple[tuple[int, str | None, Marker | Malformed], ...]:
    """Spec 160 section 2: each line of a text about to be written as shipmill's own that opens
    `<!-- shipmill`, past leading spaces, as `parse` will read it once posted, each marker with no
    spot, beside its line's number, counted from 1, and the kind the line claims: the name right
    after `<!-- shipmill:`, up to a space, a colon or the close, when it is a kind's spelling; and
    a registered kind's legacy `<!-- shipmill-<kind>` spelling claims that kind, malformed, so the
    write check refuses it (D17: `shipmill-upgrade:`, `shipmill-direction`, `shipmill-permission:`).
    None for a line that claims none, such as a `shipmill-` spelling of no registered kind. A line
    holding `<!-- shipmill` after other text opens none and is left out. `shipmill gh`'s write
    check reads it"""
    lines = text.splitlines()
    found: list[tuple[int, str | None, Marker | Malformed]] = []
    for index, line in enumerate(lines):
        body = line.lstrip(" ")
        if not body.startswith(OPEN):
            continue
        legacy = _legacy(body)
        if legacy is not None:
            why = f"`{OPEN}-{legacy}` is the legacy spelling of kind {legacy}, which no reader reads"
            found.append((index + 1, legacy, Malformed(index + 1, why)))
            continue
        name = body[len(_PREFIX) :].split(" ", 1)[0].split(":", 1)[0] if body.startswith(_PREFIX) else ""
        name = name.removesuffix("-->")
        claimed = name if _KIND.fullmatch(name) else None
        above = lines[index - 1] if index else None
        try:
            found.append((index + 1, claimed, _read(line, repo, above, None)))
        except _Refused as refused:
            found.append((index + 1, claimed, Malformed(index + 1, str(refused))))
    return tuple(found)


def _legacy(body: str) -> str | None:
    """The registered kind a line's legacy `<!-- shipmill-<kind>` spelling names, up to a space, a
    colon or the close; None for any other line"""
    if not body.startswith(f"{OPEN}-"):
        return None
    name = body[len(OPEN) + 1 :].split(" ", 1)[0].split(":", 1)[0].removesuffix("-->")
    return name if name in MARKS else None


def opening(text: str, repo: str) -> tuple[Marker | Malformed, ...]:
    """S-160-1, S-160-6: the markers of the pairs that open a text carrying the agent marker on a
    line of its own, in order: from its first line that isn't blank, each visible line with its
    marker line right under it, up to the first line that is neither, each marker with no spot.
    A pair further down, such as one a comment quotes, is not among them: the opening pair says
    what the text is. A text without the agent marker is a person's prose and holds none. It
    checks no author: D-62's other half, that the App wrote the text, is the caller's own trust
    check on the comment it reads, as a reader that holds a body alone does"""
    lines = text.splitlines()
    if not _signed(lines):
        return ()
    found: list[Marker | Malformed] = []
    for index in _opening_pairs(lines):
        try:
            found.append(_read(lines[index + 1], repo, lines[index], None))
        except _Refused as refused:
            found.append(Malformed(index + 2, str(refused)))
    return tuple(found)


def _opening_pairs(lines: Sequence[str]) -> list[int]:
    """The index of each opening pair's visible line, as `opening` reads them"""
    index = next((n for n, line in enumerate(lines) if line.strip()), len(lines))
    found: list[int] = []
    while index + 1 < len(lines) and OPEN not in lines[index] and OPEN in lines[index + 1]:
        found.append(index)
        index += 2
    return found


def opening_lines(text: str) -> frozenset[int]:
    """The marker lines of the pairs that open a text, each counted from 1, as `opening` places
    them, signed or not: the write check tells a pair an edit moves among them from one it quotes
    further down"""
    return frozenset(index + 2 for index in _opening_pairs(text.splitlines()))


def past_opening(text: str) -> str:
    """A text past the pairs that open it, as `opening` reads them, for a reader that shows the
    prose under them (the retro's review record); the text as it is when no pair opens it"""
    lines = text.splitlines()
    pairs = _opening_pairs(lines)
    return "\n".join(lines[pairs[-1] + 2 :]) if pairs else text
