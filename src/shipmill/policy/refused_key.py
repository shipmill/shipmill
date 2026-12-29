"""A key the settings drop with a coded refusal (spec 166 section 6, O-10, R-5): `RefusedKey`,
which was `refused.Refusal`, each with its code. D-250 keeps a coded refusal for a bad
value of a key the settings know, a malformed `[agents.sandbox]` key (spec 087) and `[agents]
self_found_held_since` without `app_id` (spec 165): the config loads, the key is dropped, and only its
feature is off. The refusals are a field of the
settings, which a command's result carries. So is a key no parser declares, where the merge
gate's reads and the writes read past it (D-234, D-247)"""

from dataclasses import dataclass, field
from enum import StrEnum

NOTHING = "nothing"  # what an entry whose feature is gone turns off, before its reason


class KeyCode(StrEnum):
    """Why a key was dropped"""

    REMOVED = "REMOVED"  # a key a spec took out, whose upgrade deletes it (D-234, D-247)
    MALFORMED = "MALFORMED"  # a bad value of a key the settings know (spec 087)
    UNKNOWN = "UNKNOWN"  # a key no release knew, which a tolerant read goes past (D-234, D-247)
    OFF_HOST = "OFF_HOST"  # a key this host can't open yet (S-087-26)


@dataclass(frozen=True, slots=True)
class RefusedKey:
    """A refused key: its table and key, the spec it is refused by, what it turns off (NOTHING for
    a key that is no setting), the fix the refusal's message ends with, and why, what is wrong
    with it. One without a why is a removed key a tick of an older release recorded. code says which
    kind it is; it takes no part in comparing two refusals"""

    table: str  # as the config writes its header, such as [lanes.stable]
    key: str
    spec: str  # the spec's number, such as 029
    off: str
    fix: str
    why: str = ""  # a malformed value's fault, such as "holds 'https://x.org', which has a scheme"
    code: KeyCode = field(default=KeyCode.REMOVED, compare=False)

    @property
    def turns_off(self) -> bool:
        return not (self.off == NOTHING or self.off.startswith(f"{NOTHING}:"))

    @property
    def _head(self) -> str:
        fault = self.why or "was removed"
        return f"{self.table} {self.key} {fault} (spec {self.spec})"

    @property
    def removed(self) -> str:
        """The line a load raised before spec 052 (S-029-9, S-031-22), or a malformed key's"""
        return f"{self._head}; {self.fix}"

    @property
    def message(self) -> str:
        """The refusal's message: the removed line, then what it turns off when it turns something off"""
        return f"{self.removed}; {self.off} is off" if self.turns_off else self.removed

    @property
    def named(self) -> str:
        """The key and its spec, as a gate tick names it: [agents] plugin_update (spec 031)"""
        return f"{self.table} {self.key} (spec {self.spec})"

    @property
    def path(self) -> tuple[str, ...]:
        """The table's names from the config's top: [lanes.stable] is ("lanes", "stable")"""
        return tuple(self.table.removeprefix("[").removesuffix("]").split("."))

    @property
    def what(self) -> str:
        """The refusal without its fix, for a row that prints the fix on its own line (S-052-9)"""
        head = self._head
        return f"{head}; {self.off} is off" if self.turns_off else f"{head}; it turns off {self.off}"

    def record(self) -> dict[str, str]:
        """The refusal in a command's --json object (S-052-11); a malformed key's adds its why"""
        found = {"key": f"{self.table} {self.key}", "spec": self.spec, "off": self.off, "fix": self.fix}
        return found | {"why": self.why} if self.why else found
