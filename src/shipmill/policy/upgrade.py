"""The config upgrades shipmill can propose (spec 014): features that need an opt-in in a
repo's .github/shipmill.toml, which shipmill never turns on by itself (D-10, D-22).

An upgrade is decided once the config holds its key, whatever the value: `fragments = ""`
written by hand ends the proposal as surely as accepting it. Applying one edits the
config's text, adding its line at the end of its table and keeping every other byte (comments
included), and creates the files it owns; it commits nothing. A top-level `requires` lower than
the upgrade's version is raised to it, in place (spec 031); a higher one stays.

An upgrade may add several keys to one top-level table, with values it reads from the config
(agent-autonomy writes triage, fix, and land at their defaults); setting
any of them decides it, and one that creates its table appends it at the end of a file without
its header line.

An upgrade that retires a deprecated key (spec 029) works the other way round: it applies
while its table sets that key, whatever the value, and is decided once the key is gone, so a
repo that edits it out by hand is done. Its edit takes the key's line out, a trailing comment
with it, and puts its own line in that place unless the table already sets one of the keys
that make it unneeded; one with no key of its own (drop-agents-prs) adds nothing, and one that
reads its line from the config (drop-agents-credit) adds it only when the removed value needs it.

An upgrade that retires a deprecated table (spec 047, drop-roadmap) applies while the config
has the table and is decided once it is gone. Its edit takes the table out, from its header to
the next table's header, and may move one of its keys into another top-level table, when that
table exists and doesn't set the key already. One that keeps the tail (drop-notices) stops after
the table's last key and the blank lines under it, so a comment above the next header stays."""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.version import Version
from shipmill.policy.table import CONFIG_PATH

_ID = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
_KEY = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True, slots=True)
class UpgradeId:
    """An upgrade's id, lowercase words joined by '-', such as changelog-fragments"""

    value: str

    def __post_init__(self) -> None:
        if not _ID.match(self.value):
            raise ShipmillError(
                f"an upgrade id is lowercase words joined by '-', such as changelog-fragments; got {self.value!r}"
            )

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class OwnedFile:
    """A file an upgrade creates, relative to the repo root; render gives its text from the
    config being upgraded"""

    path: Path
    render: Callable[[Mapping[str, Any]], str]

    def __post_init__(self) -> None:
        if self.path.is_absolute() or ".." in self.path.parts:
            raise ShipmillError(f"an upgrade's file is relative to the repo root, got {self.path}")


@dataclass(frozen=True, slots=True, kw_only=True)
class Upgrade:
    id: UpgradeId
    version: Version  # the shipmill release that last changed it
    table: str  # the config table its key goes in, dotted for a nested one: lanes.stable
    # the key it adds; None for an upgrade whose edit only takes a key or a table out
    key: str | None = None
    value: str | bool | int | None = None  # key's value, unless reads or into gives it
    needs_table: bool  # applies only to a config that has the table, such as [agents]
    changes: str  # what it changes, for people
    why: str
    off: str  # how to turn it off
    files: tuple[OwnedFile, ...] = ()
    # a deprecated key of the table the edit takes out: the upgrade applies while the table
    # sets it and is decided once it is gone; None for an upgrade that only adds its key
    removes: str | None = None
    unless: tuple[str, ...] = ()  # with removes: keys of the table, any of which means no line is added
    declined: str = ""  # what closing its issue means besides "never proposed again", for the issue's body
    also: tuple[str, ...] = ()  # more keys it adds to the table after key; setting any of them decides it
    # the values of key and also, read from the config being upgraded; None: value alone. With
    # removes it may give None: this config needs no line in the removed key's place
    reads: Callable[[Mapping[str, Any]], tuple[str | bool | int, ...] | None] | None = None
    when: str | None = None  # another top-level table the config must have for it to apply, such as agents
    creates: bool = False  # a config without the table gets it, at the end of the file
    # the edit takes the whole top-level table out: the upgrade applies while the config has it
    # and is decided once it is gone
    drops: bool = False
    # with drops: the top-level table key moves to, with the value the dropped table gives it,
    # when the config has that table and it doesn't set key
    into: str | None = None
    # with drops: the edit stops after the table's last key and the blank lines under it, so the
    # comments between them and the next table's header stay
    keeps_tail: bool = False
    turns_on: str = ""  # with into: what the moved key turns on, for the issue's body; {value} is its value

    def __post_init__(self) -> None:
        names = (
            *self.table.split("."),
            *([self.key] if self.key is not None else []),
            *self.also,
            *([self.removes] if self.removes else []),
            *self.unless,
        )
        for name in (*names, *(t for t in (self.when, self.into) if t is not None)):
            if not _KEY.match(name):
                raise ShipmillError(f"upgrade {self.id}: {name!r} is not a bare TOML key")
        if (self.also or self.creates) and (self.removes is not None or self.drops or "." in self.table):
            raise ShipmillError(f"upgrade {self.id}: only an upgrade that adds to a top-level table adds more keys")
        retires = self.removes is not None or self.drops
        if self.key is None and (not retires or self.unless or self.reads is not None or self.files):
            raise ShipmillError(f"upgrade {self.id}: only an upgrade that takes a key or a table out adds no key")
        if self.key is not None and self.into is None and self.reads is None and self.value is None:
            raise ShipmillError(f"upgrade {self.id}: {self.key} needs a value")
        if self.drops and (self.removes is not None or "." in self.table or self.files):
            raise ShipmillError(
                f"upgrade {self.id}: an upgrade that drops a table drops a top-level one, and only that"
            )
        if self.keeps_tail and not self.drops:
            raise ShipmillError(f"upgrade {self.id}: only an upgrade that drops a table keeps what follows it")
        if self.into is not None and (not self.drops or self.key is None or self.into == self.table):
            raise ShipmillError(f"upgrade {self.id}: only an upgrade that drops a table moves its key into another")

    @property
    def keys(self) -> tuple[str, ...]:
        return () if self.key is None else (self.key, *self.also)

    @property
    def target(self) -> str:
        """The table its lines go in: into, for one that moves a key out of the table it drops"""
        return self.into if self.into is not None else self.table

    def settings(self, raw: Mapping[str, Any]) -> dict[str, str | bool | int]:
        """Each key it adds with its value for this config; for one that moves a key, nothing
        unless it moves it; for one that removes a key, nothing when reads finds no line needed"""
        if self.key is None:
            return {}
        if self.into is not None:
            return self._moved(self.key, self.into, raw)
        values = (self.value,) if self.reads is None else self.reads(raw)
        if values is None:
            if self.removes is None:
                raise ShipmillError(f"upgrade {self.id}: {', '.join(self.keys)} needs a value")
            return {}
        if len(values) != len(self.keys):
            raise ShipmillError(f"upgrade {self.id}: {len(values)} values for the keys {', '.join(self.keys)}")
        found: dict[str, str | bool | int] = {}
        for key, value in zip(self.keys, values, strict=True):
            if value is None:
                raise ShipmillError(f"upgrade {self.id}: {key} needs a value")
            found[key] = value
        return found

    def _moved(self, key: str, into: str, raw: Mapping[str, Any]) -> dict[str, str | bool | int]:
        """key with the value the table sets it to, when the table sets it and the config has an
        into table that doesn't; else nothing"""
        table = self.section(raw)
        target = raw.get(into)
        if table is None or key not in table or target is None:
            return {}
        if not isinstance(target, dict):
            raise ShipmillError(f"{CONFIG_PATH}: {into} must be a table, got {target!r}")
        if key in target:
            return {}
        value = table[key]
        if not isinstance(value, str | bool | int):
            raise ShipmillError(f"{CONFIG_PATH}: [{self.table}] {key} must be a string, a boolean, or an integer")
        return {key: value}

    def unmoved(self, raw: Mapping[str, Any]) -> str:
        """For one that moves a key and won't for this config, why, for the issue's body"""
        table, target = self.section(raw) or {}, raw.get(self.target)
        if self.key not in table:
            return f"`[{self.table}]` sets no `{self.key}`"
        if target is None:
            return f"the config has no `[{self.target}]` table to move `{self.key}` to"
        return f"`[{self.target}]` already sets `{self.key}`, which stays as it is"

    def removed(self, raw: Mapping[str, Any]) -> tuple[str, ...]:
        """The config lines its edit takes out, as this config's values give them; a value the
        config doesn't give reads `…`"""
        table = self.section(raw)
        if self.drops:
            found = table or {}
            return (f"[{self.table}]", *(f"{_bare(k)} = {_shown(self.table, k, v)}" for k, v in found.items()))
        if self.removes is None:
            return ()
        if table is None or self.removes not in table:
            return (f"{self.removes} = …",)
        return (f"{self.removes} = {_shown(self.table, self.removes, table[self.removes])}",)

    def lines(self, raw: Mapping[str, Any]) -> tuple[str, ...]:
        """The config lines it adds to this config, such as fragments = "changelog.d" """
        return tuple(f"{key} = {as_toml(value)}" for key, value in self.settings(raw).items())

    @property
    def line(self) -> str:
        """The config lines it adds, one per key, with the values a config with nothing to read gets"""
        return "\n".join(self.lines({}))

    def section(self, raw: Mapping[str, Any]) -> Mapping[str, Any] | None:
        """The config's table the upgrade edits, None when it has none; refuses a value that
        isn't a table on the way"""
        found: Mapping[str, Any] = raw
        parts = self.table.split(".")
        for depth, part in enumerate(parts):
            table = found.get(part)
            if table is None:
                return None
            if not isinstance(table, dict):
                raise ShipmillError(f"{CONFIG_PATH}: {'.'.join(parts[: depth + 1])} must be a table, got {table!r}")
            found = table
        return found

    def applies(self, raw: Mapping[str, Any]) -> bool:
        if self.drops:
            return self.section(raw) is not None
        if self.removes is not None:
            table = self.section(raw)
            return table is not None and self.removes in table
        if self.when is not None and self.when not in raw:
            return False
        return not self.needs_table or self.section(raw) is not None

    def decided(self, raw: Mapping[str, Any]) -> bool:
        """The config holds the key, or any of also, whatever its value: a maintainer's decision
        either way; for an upgrade that removes a key, the table no longer sets it, and for one
        that drops a table, the config no longer has it"""
        if self.removes is not None or self.drops:
            return not self.applies(raw)
        table = self.section(raw)
        return table is not None and any(key in table for key in self.keys)

    def adds(self, raw: Mapping[str, Any]) -> bool:
        """Whether applying it to the config adds its line: always, unless it removes a key from a
        table that already sets its key or one of unless, or one its reads finds needs no line; never
        for one with no key; for one that moves a key, when it moves it"""
        if self.key is None:
            return False
        if self.into is not None or (self.removes is not None and self.reads is not None):
            return bool(self.settings(raw))
        table = self.section(raw)
        return self.removes is None or table is None or not any(k in table for k in (self.key, *self.unless))

    def record(self, raw: Mapping[str, Any] | None = None) -> dict[str, object]:
        """The upgrade as JSON, its lines with the values for raw, the config being upgraded"""
        lines = self.lines(raw or {})
        return {
            "id": str(self.id),
            "version": str(self.version),
            "table": self.table,
            "into": self.target,  # the table its lines go in
            "line": "\n".join(lines),
            "lines": list(lines),
            "removes": self.removes,
            "drops": self.table if self.drops else None,
            "removed_lines": list(self.removed(raw or {})),
            "files": [p.path.as_posix() for p in self.files],
            "changes": self.changes,
            "why": self.why,
            "off": self.off,
        }


def as_toml(value: str | bool | int) -> str:
    return ("true" if value else "false") if isinstance(value, bool) else json.dumps(value)


def _bare(key: str) -> str:
    """A key as TOML writes it: bare when it can be, quoted otherwise"""
    return key if _KEY.match(key) else json.dumps(key)


def _shown(table: str, key: str, value: object) -> str:
    """A config value an upgrade takes out, as TOML writes it; refuses one that isn't a string,
    a boolean, or an integer, which no key an upgrade takes out holds in a config that loads"""
    if not isinstance(value, str | bool | int):
        raise ShipmillError(f"{CONFIG_PATH}: [{table}] {key} must be a string, a boolean, or an integer, got {value!r}")
    return as_toml(value)
