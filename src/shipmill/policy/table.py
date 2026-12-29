"""The config file's reader (spec 166 section 6, R-1, R-14): its path, its TOML read raw or with
the `requires` check, `Table`, the strict reader every section parser uses, the branch-name rule,
and `Invalid`, the error `policy.load` raises (O-5)"""

import math
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Any

from shipmill.domain import ShipmillError
from shipmill.policy import requires

CONFIG_PATH = Path(requires.FILE)


class Invalid(ShipmillError):
    """A config `policy.load` can't read into settings (O-5): the message names the key, `fix`
    what to do about it. A `domain.ShipmillError`, so the CLI exits 2; `policy` can't import
    `ops`, so the command that loads the settings turns it into an `ops.Refused` with
    `BAD_ARGUMENTS` (`commands.run` does)"""


class UnknownKeys(Invalid):
    """A table holding keys its parser doesn't declare: where names the table, unknown the keys,
    allowed the keys it declares. The message is `Table.allow`'s, as before the lift"""

    def __init__(self, where: str, unknown: Sequence[str], allowed: Sequence[str]) -> None:
        self.where = where
        self.unknown = tuple(unknown)
        self.allowed = tuple(sorted(allowed))
        super().__init__(f"{where}: unknown keys {list(self.unknown)}; allowed: {list(self.allowed)}")


class Unparsed(Invalid):
    """A config whose text isn't TOML: syntax is the TOML parser's own words, where names the
    file, or the ref it was read at"""

    def __init__(self, where: str, syntax: str) -> None:
        self.syntax = syntax
        super().__init__(f"{where}: {syntax}")


def raw(text: str, where: str = requires.FILE) -> Mapping[str, Any]:
    """The config's TOML table (R-14): no settings, no check, not even `requires`, for a reader
    that must see a key strict parsing refuses (a pull request's config compared raw, an upgrade's
    edit) or reads one table of another repo's config (S-038-4); a syntax error is `Unparsed`,
    naming where"""
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Unparsed(where, str(exc)) from None


def loads(text: str, where: str) -> Mapping[str, Any]:
    """text's TOML; a syntax error names where it was read from. Its requires is checked
    first (spec 031): a CLI too old for the config says so before any reader of a section
    refuses a key it doesn't know"""
    found = raw(text, where)
    requires.check(found)
    return found


_BRANCH_FORBIDDEN = frozenset("~^:?*[\\ ")


def branch_name(value: str, where: str) -> str:
    """value when git's branch-name rules (`git check-ref-format --branch`) accept it, else a
    ShipmillError naming the key `branch` and where it was read: a configured branch reaches git,
    and one starting with - would read as an option (#889). Checked here, with no git call"""
    if why := _branch_refusal(value):
        raise ShipmillError(f"{where}: branch must be a git branch name, got {value!r}: {why}")
    return value


def branch_in(text: str, where: str) -> str | None:
    """The top-level `branch` a config's text sets, None without the key; where names the
    file, or the ref it was read at, in a refusal"""
    value = raw(text, where).get("branch")
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ShipmillError(f"{where}: branch must be a non-empty string, got {value!r}")
    return branch_name(value, where)


def _branch_refusal(name: str) -> str | None:
    if not name:
        return "it is empty"
    if name.startswith("-"):
        return "it starts with -"
    if name in {"@", "HEAD"}:
        return f"it is {name}"
    if bad := sorted({c for c in name if c in _BRANCH_FORBIDDEN or ord(c) < 32 or ord(c) == 127}):
        return f"it holds {''.join(bad)!r}"
    for part in ("..", "@{", "//"):
        if part in name:
            return f"it holds {part}"
    if name.startswith("/") or name.endswith("/"):
        return "it starts or ends with /"
    if name.endswith("."):
        return "it ends with ."
    for component in name.split("/"):
        if component.startswith("."):
            return "a component starts with ."
        if component.endswith(".lock"):
            return "a component ends with .lock"
    return None


class Table:
    """A TOML table read strictly: unknown keys and wrong types fail with the key's path"""

    def __init__(self, raw: Mapping[str, Any], where: str) -> None:
        self.raw = raw
        self.where = where

    def keys(self) -> list[str]:
        return list(self.raw)

    def allow(self, *keys: str) -> None:
        """Refuse keys outside these; a StrEnum's members name their plain values (#59)"""
        names = sorted(str(k) for k in keys)
        if unknown := sorted(set(self.raw) - set(names)):
            raise UnknownKeys(self.where, unknown, names)

    def _get(self, key: str, default: object, kind: type | tuple[type, ...], label: str) -> Any:
        if key not in self.raw:
            if default is _REQUIRED:
                raise ShipmillError(f"{self.where}: {key} is required")
            return default
        value = self.raw[key]
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            raise ShipmillError(f"{self.where}: {key} must be {label}, got {value!r}")
        return value

    def string(self, key: str, default: object = None) -> str:
        value: str = self._get(key, _REQUIRED if default is None else default, str, "a string")
        return value

    def boolean(self, key: str, default: bool) -> bool:
        value: bool = self._get(key, default, bool, "true or false")
        return value

    def integer(self, key: str, default: int | None, low: int, high: int | None) -> int | None:
        """high None: no upper bound"""
        value: int | None = self._get(key, default, int, "an integer")
        if value is not None and high is None and value < low:
            raise ShipmillError(f"{self.where}: {key} must be {low} or more, got {value}")
        if value is not None and high is not None and not low <= value <= high:
            raise ShipmillError(f"{self.where}: {key} must be in {low}..{high}, got {value}")
        return value

    def number(self, key: str, default: float) -> float:
        """A finite integer or float, never true or false, nan, or inf"""
        value = self._get(key, default, (int, float), "a number")
        if isinstance(value, bool) or not math.isfinite(value):
            raise ShipmillError(f"{self.where}: {key} must be a number, got {value!r}")
        return float(value)

    def strings(self, key: str, default: tuple[str, ...] | None = None) -> tuple[str, ...]:
        value = self._get(key, _REQUIRED if default is None else default, (list, tuple), "a list of strings")
        if not all(isinstance(v, str) and v for v in value):
            raise ShipmillError(f"{self.where}: {key} must be a list of non-empty strings")
        return tuple(value)

    def enum[E: StrEnum](self, key: str, kind: type[E], default: E | None = None) -> E:
        """default None: the key is required"""
        value = self.string(key) if default is None else self.string(key, default=default.value)
        try:
            return kind(value)
        except ValueError:
            raise ShipmillError(
                f"{self.where}: {key} must be one of {[e.value for e in kind]}, got {value!r}"
            ) from None

    def enums[E: StrEnum](self, key: str, kind: type[E], default: tuple[E, ...]) -> tuple[E, ...]:
        values = self.strings(key, default=tuple(default))
        try:
            return tuple(kind(v) for v in values)
        except ValueError:
            raise ShipmillError(f"{self.where}: {key} holds values outside {[e.value for e in kind]}") from None

    def table(self, key: str, optional: bool = False) -> Table:
        value = self._get(key, {} if optional else _REQUIRED, dict, "a table")
        return self._child(value, f"{self.where} [{key}]")

    def tables(self, key: str) -> list[Table]:
        value = self._get(key, [], list, "an array of tables")
        if not all(isinstance(v, dict) for v in value):
            raise ShipmillError(f"{self.where}: {key} must be an array of tables, [[{key}]]")
        return [self._child(v, f"{self.where} [[{key}]][{i}]") for i, v in enumerate(value)]

    def _child(self, raw: Mapping[str, Any], where: str) -> Table:
        return Table(raw, where)


class LooseTable(Table):
    """A table whose undeclared keys are dropped, each added to `dropped` as its table and its name, where
    `Table` refuses them. A declared key's value is checked as there"""

    def __init__(self, raw: Mapping[str, Any], where: str, dropped: list[tuple[str, str]]) -> None:
        super().__init__(raw, where)
        self.dropped = dropped

    def allow(self, *keys: str) -> None:
        self.dropped += [(self.where, key) for key in sorted(set(self.raw) - {str(k) for k in keys})]
        self.raw = {key: value for key, value in self.raw.items() if key in {str(k) for k in keys}}

    def _child(self, raw: Mapping[str, Any], where: str) -> Table:
        return LooseTable(raw, where, self.dropped)


_REQUIRED = object()

NEAR = 2
"""How many one-letter edits make a name a near miss of another"""


def near_miss(name: str, names: Iterable[str]) -> str | None:
    """The one of names that name was probably meant to be: the nearest within `NEAR` edits, each a letter
    added, dropped or replaced, whatever the case of either; the first of the nearest, None without one"""
    edits = {known: _edits(name.casefold(), known.casefold()) for known in names}
    found = min(edits, key=edits.__getitem__, default=None)
    return found if found is not None and edits[found] <= NEAR else None


def lost_table(found: Mapping[str, Any], declared: Iterable[str], guards: Iterable[str]) -> str | None:
    """Why a table of found that isn't declared would lose one of guards unseen: its name is a near miss of the
    guard's (D-234), None without one. A key that is no table sets no guard, so it is passed over"""
    for name in sorted(set(found) - set(declared)):
        if isinstance(found[name], dict) and (meant := near_miss(name, guards)):
            return f"[{name}] is no table shipmill knows; did you mean [{meant}]?"
    return None


def _edits(one: str, other: str) -> int:
    """The Levenshtein distance"""
    row = list(range(len(other) + 1))
    for i, letter in enumerate(one, 1):
        above, row = row, [i]
        for j, against in enumerate(other, 1):
            row.append(min(above[j] + 1, row[-1] + 1, above[j - 1] + (letter != against)))
    return row[-1]
