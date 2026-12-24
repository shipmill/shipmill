"""Spec 166 section 4: a label's name and an item's labels (spec 151), lifted from `model.py`,
and the `text-wait` label's name (S-3), lifted from `label_registry.py`; build 8 lifted the
`needs-decision`, `human` and `role:` names too, which the list read's listing and an item's
facts read. Each old module imports its names back.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

TEXT_WAIT = "text-wait"  # spec 126: an open issue with a record of a wait no relation holds
NEEDS_DECISION = "needs-decision"
HUMAN = "human"
ROLE = "role:"
# spec 166 build 6: the defaults of the config keys that name a label, and the hold's, which the
# settings `policy/` reads name
HOLD = "shipmill-hold"
BLOCKER = "release-blocker"  # [gates] blocker_label's default
INCIDENT = "incident"  # [operate] incident_label's default
QUEUED = "land-queued"  # [land.window] queued_label's default


@dataclass(frozen=True, slots=True, eq=False)
class LabelName:
    """Spec 151: a label's name as GitHub spells it. GitHub compares names without regard to
    case, so `key` is the one comparison of a label's name in the package, and two names are
    equal, and hash the same, when their keys are"""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str):
            raise ValueError(f"a label's name is text, got {self.value!r}")
        if not self.value:
            raise ValueError("a label's name is never empty")

    @property
    def key(self) -> str:
        return self.value.lower()

    def starts(self, prefix: str) -> bool:
        """Whether the name is one of a prefix's group: it starts with the prefix in any case and
        is longer than it (`Role:Maintainer` starts `role:`; `role:` alone doesn't)"""
        start = prefix.lower()
        return self.key.startswith(start) and len(self.key) > len(start)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, LabelName) and self.key == other.key

    def __hash__(self) -> int:
        return hash(self.key)

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Labels:
    """Spec 151: the labels one item carries, in the order GitHub listed them; `name in labels`
    takes a `str` or a `LabelName` and compares by key"""

    items: tuple[LabelName, ...] = ()

    @classmethod
    def of(cls, names: Iterable[str | LabelName]) -> Labels:
        return cls(tuple(n if isinstance(n, LabelName) else LabelName(n) for n in names))

    def __contains__(self, name: object) -> bool:
        if isinstance(name, str):
            name = LabelName(name) if name else None
        return isinstance(name, LabelName) and any(name == label for label in self.items)

    def __iter__(self) -> Iterator[LabelName]:
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __bool__(self) -> bool:
        return bool(self.items)

    def prefixed(self, prefix: str) -> tuple[LabelName, ...]:
        """The labels that start the prefix, in order"""
        return tuple(label for label in self.items if label.starts(prefix))

    @property
    def names(self) -> tuple[str, ...]:
        """The names as GitHub spelled them"""
        return tuple(label.value for label in self.items)
