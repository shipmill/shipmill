"""What the gate's upgrade proposal and permission notice last ran at (D-171, #2503), which
`store.proposed` keeps as proposed.json"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from shipmill.domain.release.version import Version


@dataclass(frozen=True, slots=True)
class ConfigDigest:
    """#2503: the SHA-256 of the config an upgrade proposal read at the default branch's head,
    as sorted JSON, so an edit that changes no key or value (a comment, the layout) is no change"""

    value: str

    def __post_init__(self) -> None:
        if len(self.value) != 64 or not set(self.value) <= set("0123456789abcdef"):
            raise ValueError(f"a config digest is 64 lowercase hex digits, got {self.value!r}")

    @classmethod
    def of(cls, raw: Mapping[str, Any]) -> ConfigDigest:
        text = json.dumps(raw, sort_keys=True, default=str, separators=(",", ":"))
        return cls(hashlib.sha256(text.encode("utf-8")).hexdigest())


@dataclass(frozen=True, slots=True)
class Ran:
    """#2503: what the gate's upgrade proposal or permission notice last ran at: the gate's
    version, the config digest the proposal read (None: it read none, as without an App, or a
    config it couldn't read, and always for the notice), and whether it failed"""

    version: Version
    config: ConfigDigest | None
    failed: bool

    def due(self, now: Ran, sweeping: bool) -> bool:
        """Whether a tick at now runs it again: another version or config, or a failure the
        tick's sweep retries (#2503)"""
        return (self.version, self.config) != (now.version, now.config) or (self.failed and sweeping)

    def record(self) -> dict[str, object]:
        config = None if self.config is None else self.config.value
        return {"version": str(self.version), "config": config, "failed": self.failed}

    @classmethod
    def of(cls, data: object) -> Ran:
        """proposed.json's entry; anything else raises ValueError"""
        if not isinstance(data, dict) or set(data) != {"version", "config", "failed"}:
            raise ValueError(f"expected exactly version, config, and failed, got {data!r}")
        version, config, failed = data["version"], data["config"], data["failed"]
        if not isinstance(version, str) or not isinstance(failed, bool):
            raise ValueError(f"version must be a string and failed a boolean: {data!r}")
        if config is not None and not isinstance(config, str):
            raise ValueError(f"config must be a string or null: {data!r}")
        return cls(Version.parse(version), None if config is None else ConfigDigest(config), failed)


@dataclass(frozen=True, slots=True)
class Proposes:
    """#2503: the gate's version, and which of the upgrade proposal and the permission notice
    it runs, as the pre-check reads proposed.json against them"""

    version: Version
    upgrades: bool
    permissions: bool


@dataclass(frozen=True, slots=True)
class Proposed:
    """proposed.json (#2503): what the gate's last upgrade proposal (spec 047) and permission
    notice (spec 060) ran at, each None until it ran"""

    upgrades: Ran | None = None
    permissions: Ran | None = None

    def behind(self, proposes: Proposes) -> bool:
        """One the gate runs never ran, or ran at another version than the gate's: the
        pre-check's gate side runs the change check for it (#2503)"""
        ran = [r for r, on in ((self.upgrades, proposes.upgrades), (self.permissions, proposes.permissions)) if on]
        return any(r is None or r.version != proposes.version for r in ran)
