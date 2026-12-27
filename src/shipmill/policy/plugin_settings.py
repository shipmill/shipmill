"""The shipmill plugin's lines of a repository's Claude settings file, `.claude/settings.json` (specs 033
and 039): whether the file enables the plugin, and the file with those lines added or taken out, every other
key kept"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_release import PLUGIN, SHIPMILL_REPO

FILE = Path(".claude/settings.json")
MARKETPLACES, PLUGINS = "extraKnownMarketplaces", "enabledPlugins"
MARKETPLACE = PLUGIN.partition("@")[2]
SOURCE = {"source": {"source": "github", "repo": SHIPMILL_REPO}, "autoUpdate": True}


@dataclass(frozen=True, slots=True)
class PluginSettings:
    """The file's text, None without the file, and its keys"""

    text: str | None
    keys: Mapping[str, object]

    @classmethod
    def of(cls, text: str | None, where: str = FILE.as_posix()) -> PluginSettings:
        if text is None:
            return cls(None, {})
        try:
            keys = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ShipmillError(f"{where}: {exc}") from None
        if not isinstance(keys, dict):
            raise ShipmillError(f"{where}: the top level must be a JSON object")
        for key in (MARKETPLACES, PLUGINS):
            if not isinstance(keys.get(key, {}), dict):
                raise ShipmillError(f"{where}: {key} must be a JSON object")
        return cls(text, keys)

    def _table(self, key: str) -> dict[str, object]:
        found = self.keys.get(key, {})
        return dict(found) if isinstance(found, dict) else {}

    @property
    def enabled(self) -> bool | None:
        """Whether the file turns the plugin on; None when it says neither"""
        said = self._table(PLUGINS).get(PLUGIN)
        return said if isinstance(said, bool) else None

    def with_plugin(self) -> PluginSettings:
        """The plugin on and its marketplace known; a marketplace of that name, such as a fork's, is kept"""
        known = {MARKETPLACE: SOURCE, **self._table(MARKETPLACES)}
        return self._changed({**self.keys, MARKETPLACES: known, PLUGINS: {**self._table(PLUGINS), PLUGIN: True}})

    def without_plugin(self) -> PluginSettings:
        """The plugin's line gone, and its marketplace when no other plugin it enables comes from there. An
        object left empty goes too, and so does a file left with no key"""
        plugins = {name: on for name, on in self._table(PLUGINS).items() if name != PLUGIN}
        known = self._table(MARKETPLACES)
        if not any(on is True and name.partition("@")[2] == MARKETPLACE for name, on in plugins.items()):
            known.pop(MARKETPLACE, None)
        left: dict[str, Mapping[str, object]] = {PLUGINS: plugins, MARKETPLACES: known}
        return self._changed({key: left.get(key, value) for key, value in self.keys.items() if left.get(key, True)})

    def _changed(self, keys: Mapping[str, object]) -> PluginSettings:
        return PluginSettings(self._like(keys) if keys else None, keys)

    def _like(self, keys: Mapping[str, object]) -> str:
        """The keys as JSON in the file's own layout: its indent, none for a file on one line, and its
        last newline"""
        if self.text is None:
            return json.dumps(keys, indent=2, ensure_ascii=False) + "\n"
        indented = (line for line in self.text.splitlines() if line.lstrip(" \t").startswith('"') and line[0] in " \t")
        first = next(indented, None)
        indent = None if first is None else first[: len(first) - len(first.lstrip(" \t"))]
        return json.dumps(keys, indent=indent, ensure_ascii=False) + ("\n" if self.text.endswith("\n") else "")
