"""A config upgrade's edit of the config's text (spec 014): the upgrade's lines added or taken out, every
other byte kept. It is judged on the file's own tables, so it works on a config the strict reader
refuses for the very key an upgrade takes out (R-14)"""

import copy
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.policy import Unparsed, requires
from shipmill.policy.requires import Requires
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.table import raw as raw_config
from shipmill.policy.upgrade import Upgrade

_HEADER = re.compile(r"^\s*\[\s*([A-Za-z0-9_-]+(?:\s*\.\s*[A-Za-z0-9_-]+)*)\s*\]\s*(?:#.*)?$")
_ANY_HEADER = re.compile(r"^\s*\[")
_LINE = re.compile(r"[^\n]*\n|[^\n]+\Z")


@dataclass(frozen=True, slots=True)
class Edited:
    """What an upgrade's edit makes of the config's text"""

    text: str
    before: Mapping[str, Any]  # the config's tables as they were, which an owned file is rendered from
    after: Mapping[str, Any]
    added: bool  # whether the edit added the upgrade's line; an upgrade that removes a key may not
    lines: tuple[str, ...]  # the lines the edit added, or would have added, with this config's values
    removed: tuple[str, ...]  # the config's lines the edit took out, as the file wrote them, less line endings


def edit(text: str, where: str, upgrade: Upgrade) -> Edited:
    """Add the upgrade's line to the config, or for one that removes a key take that key's line
    out (putting its line in that place when the table needs it), or for one that drops a table
    take the table out (moving its key when the upgrade does); refuse one that doesn't apply or is
    decided, and a config whose table this edit can't find. where names the text in a refusal"""
    raw = raw_config(text, where)  # R-14: the very config strict parsing refuses
    bound = requires.check(raw)
    if not upgrade.applies(raw):
        if upgrade.drops:
            raise ShipmillError(f"upgrade {upgrade.id} doesn't apply: {CONFIG_PATH} has no [{upgrade.table}] table")
        if upgrade.removes is not None:
            raise ShipmillError(
                f"upgrade {upgrade.id} doesn't apply: [{upgrade.table}] in {CONFIG_PATH} sets no {upgrade.removes}"
            )
        missing = upgrade.when if upgrade.when is not None and upgrade.when not in raw else upgrade.table
        raise ShipmillError(f"upgrade {upgrade.id} doesn't apply: {CONFIG_PATH} has no [{missing}] section")
    if upgrade.decided(raw):
        keys = "/".join(upgrade.keys)
        raise ShipmillError(
            f"upgrade {upgrade.id} is already decided: [{upgrade.table}] {keys} is set in {CONFIG_PATH}"
        )
    if upgrade.section(raw) is None and not upgrade.creates:
        raise ShipmillError(
            f"upgrade {upgrade.id}: {CONFIG_PATH} has no [{upgrade.table}] table to add {upgrade.key} to"
        )
    adds = upgrade.adds(raw)
    lines = upgrade.lines(raw)
    expected = copy.deepcopy(dict(raw))
    if upgrade.creates:
        expected.setdefault(upgrade.table, {})
    taken: tuple[str, ...] = ()
    if upgrade.drops:
        refused = ShipmillError(
            f"upgrade {upgrade.id}: can't take [{upgrade.table}] out of {CONFIG_PATH}; edit it by hand"
        )
        edited, taken = _drop(text, upgrade)
        del expected[upgrade.table]
        if adds:
            moved = append_to_table(edited, upgrade.target, lines)
            if moved is None:  # no one header line for the table the key moves to
                raise refused
            edited = moved
    elif upgrade.removes is None:
        edited = _insert(text, upgrade, lines)
        shown = "; ".join(lines)
        refused = ShipmillError(f"upgrade {upgrade.id}: can't add {shown} to {CONFIG_PATH}; add it by hand")
    else:
        edited, taken = _replace(text, upgrade, upgrade.removes, adds)
        del _table(expected, upgrade.table)[upgrade.removes]
        refused = ShipmillError(
            f"upgrade {upgrade.id}: can't take {upgrade.removes} out of [{upgrade.table}] in {CONFIG_PATH};"
            " edit it by hand"
        )
    if adds:
        _table(expected, upgrade.target).update(upgrade.settings(raw))
    needed = Requires.at(upgrade.version)
    if bound is not None and bound.floor < needed.floor:  # a higher or equal bound stays (S-031-7)
        edited = _set_requires(edited, needed, upgrade)
        expected[requires.KEY] = str(needed)
    try:
        meant = raw_config(edited, where)
    except Unparsed:
        raise refused from None
    if meant != expected:  # the text edit must mean exactly the one key more, or the one less
        raise refused
    return Edited(edited, raw, meant, adds, lines, taken)


def _table(config: dict[str, Any], dotted: str) -> dict[str, Any]:
    """The parsed config's table at the dotted name, which the caller knows it has"""
    found = config
    for part in dotted.split("."):
        found = found[part]
    return found


_REQUIRES_LINE = re.compile(rf"^(\s*{requires.KEY}\s*=\s*)(\"[^\"\n]*\"|'[^'\n]*')")


def _set_requires(text: str, bound: Requires, upgrade: Upgrade) -> str:
    """The text with its top-level requires line set to bound, its comment and line ending kept"""
    lines = _LINE.findall(text)
    outside = _outside_strings(lines)
    first = next((i for i, line in enumerate(lines) if outside[i] and _ANY_HEADER.match(line)), len(lines))
    found = [i for i in range(first) if outside[i] and _REQUIRES_LINE.match(lines[i])]
    if len(found) != 1:
        raise ShipmillError(
            f"upgrade {upgrade.id}: can't raise {requires.KEY} in {CONFIG_PATH} to {bound}; edit it by hand"
        )
    at = found[0]
    lines[at] = _REQUIRES_LINE.sub(lambda m: m[1] + json.dumps(str(bound)), lines[at], count=1)
    return "".join(lines)


def _headers(text: str, upgrade: Upgrade) -> list[int]:
    """The indexes of the lines that open the upgrade's table, [table], outside strings"""
    lines = _LINE.findall(text)  # not splitlines: it also breaks on U+2028 and the like, TOML only on \n
    outside = _outside_strings(lines)
    return [
        i
        for i, line in enumerate(lines)
        if outside[i] and (m := _HEADER.match(line)) and re.sub(r"\s", "", m[1]) == upgrade.table
    ]


def _bounds(text: str, table: str) -> tuple[list[str], list[bool], int, int] | None:
    """The text's lines, whether each starts outside a multi-line string, and the bounds of the
    table: its header line and the next header's (or the line count); None without exactly one
    header line for it"""
    lines = _LINE.findall(text)  # not splitlines: it also breaks on U+2028 and the like, TOML only on \n
    outside = _outside_strings(lines)
    headers = [i for i, line in enumerate(lines) if outside[i] and _ANY_HEADER.match(line)]
    found = [i for i in headers if (m := _HEADER.match(lines[i])) and re.sub(r"\s", "", m[1]) == table]
    if len(found) != 1:
        return None
    start = found[0]
    return lines, outside, start, next((i for i in headers if i > start), len(lines))


def _body(text: str, upgrade: Upgrade, key: str) -> tuple[list[str], list[bool], int, int]:
    """_bounds of the upgrade's table, which must have one header line"""
    bounds = _bounds(text, upgrade.table)
    if bounds is None:
        raise ShipmillError(f"upgrade {upgrade.id}: no [{upgrade.table}] header line in {CONFIG_PATH} to edit {key} in")
    return bounds


def _replace(text: str, upgrade: Upgrade, removes: str, adds: bool) -> tuple[str, tuple[str, ...]]:
    """The text without the line that sets removes in the upgrade's table, a trailing comment
    with it, and with adds the upgrade's line in its place, in that line's ending; and the line
    taken out, less its ending"""
    lines, outside, start, end = _body(text, upgrade, removes)
    key = re.compile(rf"^\s*{re.escape(removes)}\s*=")
    found = [i for i in range(start + 1, end) if outside[i] and key.match(lines[i])]
    if len(found) != 1:
        raise ShipmillError(
            f"upgrade {upgrade.id}: no {removes} line under [{upgrade.table}] in {CONFIG_PATH} to take out"
        )
    at = found[0]
    taken = lines[at].rstrip("\r\n")
    ending = lines[at][len(taken) :]
    lines[at : at + 1] = [upgrade.line + ending] if adds else []
    return "".join(lines), (taken,)


def _drop(text: str, upgrade: Upgrade) -> tuple[str, tuple[str, ...]]:
    """The text without the upgrade's table: its header line and every line up to the next
    table's header (or the end of the file), or with keeps_tail up to its last key and the blank
    lines under it; and the lines taken out, less their endings"""
    bounds = _bounds(text, upgrade.table)
    if bounds is None:
        raise ShipmillError(f"upgrade {upgrade.id}: no [{upgrade.table}] header line in {CONFIG_PATH} to take out")
    lines, outside, start, end = bounds
    if upgrade.keeps_tail:
        tail = _last(lines, outside, start, end) + 1
        while tail < end and not lines[tail].strip():
            tail += 1
        end = tail
    taken = tuple(line.rstrip("\r\n") for line in lines[start:end])
    del lines[start:end]
    return "".join(lines), taken


def _insert(text: str, upgrade: Upgrade, added: Sequence[str]) -> str:
    """The text with the added lines after the last line of the upgrade's table's body (the
    header when the body is empty), in the file's own line ending. An upgrade that creates its
    table, in a file without its header line, gets the header and the lines at the end"""
    newline = "\r\n" if "\r\n" in text else "\n"
    if upgrade.creates and not _headers(text, upgrade):
        ended = text if not text or text.endswith("\n") else text + newline
        gap = newline if ended else ""
        return ended + gap + f"[{upgrade.table}]{newline}" + "".join(line + newline for line in added)
    assert upgrade.key is not None  # __post_init__: an upgrade that only adds has a key
    _body(text, upgrade, upgrade.key)  # refuses a table without one header line, in the upgrade's words
    edited = append_to_table(text, upgrade.table, added)
    assert edited is not None  # _body found the header
    return edited


def _last(lines: Sequence[str], outside: Sequence[bool], start: int, end: int) -> int:
    """The index of the last line of a table's body, whose bounds are start and end: its last line
    that is neither blank nor a comment; the header when the body has none"""
    last = start
    for i in range(start + 1, end):
        stripped = lines[i].strip()
        if not outside[i] or (stripped and not stripped.startswith("#")):
            last = i
    return last


def append_to_table(text: str, table: str, added: Sequence[str]) -> str | None:
    """The text with the added lines after the last line of the table's body (the header when
    the body is empty), in the file's own line ending; None without exactly one header line for
    the table (a dotted name for a nested one: autonomy.deploy). The caller checks the result
    parses to what it meant"""
    bounds = _bounds(text, table)
    if bounds is None:
        return None
    newline = "\r\n" if "\r\n" in text else "\n"
    lines, outside, start, end = bounds
    last = _last(lines, outside, start, end)
    if not lines[last].endswith("\n"):
        lines[last] += newline
    lines[last + 1 : last + 1] = [line + newline for line in added]
    return "".join(lines)


def _outside_strings(lines: list[str]) -> list[bool]:
    """Per line, whether it starts outside a multi-line string"""
    starts: list[bool] = []
    state: str | None = None
    for line in lines:
        starts.append(state is None)
        state = _scan(line, state)
    return starts


def _scan(line: str, state: str | None) -> str | None:
    """The multi-line string (its delimiter) the line ends inside, given the one it starts in"""
    i = 0
    while i < len(line):
        if state is not None:
            if state == '"""' and line[i] == "\\":
                i += 2
            elif line.startswith(state, i):
                state, i = None, i + 3
            else:
                i += 1
            continue
        char = line[i]
        if char == "#":
            break
        if line.startswith(('"""', "'''"), i):
            state, i = line[i : i + 3], i + 3
        elif char == '"':
            i += 1
            while i < len(line) and line[i] != '"':
                i += 2 if line[i] == "\\" else 1
            i += 1
        elif char == "'":
            close = line.find("'", i + 1)
            i = len(line) if close < 0 else close + 1
        else:
            i += 1
    return state
