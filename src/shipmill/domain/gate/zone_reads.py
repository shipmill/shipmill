"""What the merge gate reads of the shipmill it runs: the zones of `decide classify` and the land window
of `window` (spec 056)"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from shipmill.domain.items.label import Labels
from shipmill.domain.items.window import WindowNow


@dataclass(frozen=True, slots=True)
class ZoneFound:
    """A zone `shipmill decide classify` detects, at the base's level, with why"""

    zone: str
    level: str
    reason: str

    def line(self) -> str:
        return f"{self.zone}: {self.reason}"


@dataclass(frozen=True, slots=True)
class WindowRead:
    """The land window as `shipmill window --json` gives it"""

    now: WindowNow
    labels: tuple[str, ...]
    bypass_labels: tuple[str, ...]
    last_held_merge: datetime | None = None
    """What `now.next_merge` comes from, kept with a stored verdict (S-159-8)"""

    def held(self, labels: Iterable[str]) -> tuple[str, ...]:
        """The pull request's held labels: those of `labels` it carries, none when it carries a bypass label,
        compared as GitHub compares a label's name (spec 151)"""
        carried = Labels.of(labels)
        if any(label in carried for label in self.bypass_labels):
            return ()
        return tuple(label for label in self.labels if label in carried)
