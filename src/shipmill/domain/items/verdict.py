"""Spec 166 section 4: `pr_gate.py`'s verdicts kept for reuse and the store that keeps them
(spec 159's `VerdictStore`), lifted from `model.py`, which imports each back.
"""

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SHA
from shipmill.domain.items.item import Rollup
from shipmill.domain.reference import ItemRef

# -- Spec 159: pr_gate.py's verdicts kept for reuse, keyed by every input they read --------------

VERDICT_KEY_SCHEMA = 1  # S-159-1: a change of VerdictKey's parts raises it; a key of another matches none
# pr_gate.py's verdict words; QUEUED is the land window's, applied on read and never stored (section 2)
VERDICT_WORDS = frozenset(
    {"READY", "FAILED", "PENDING", "UNREVIEWED", "BLOCKED", "DRAFT", "NEEDS_DECISION", "MAINTAINER_ONLY", "REFUSED"}
)
QUEUED = "QUEUED"


def _utc(at: object, what: str) -> dt.datetime:
    """A time with a zone, in UTC, so two equal moments compare equal whatever zone read them"""
    if not isinstance(at, dt.datetime) or at.utcoffset() is None:
        raise ShipmillError(f"{what} is a time with a zone, got {at!r}")
    return at.astimezone(dt.UTC)


@dataclass(frozen=True, slots=True)
class BaseHead:
    """S-159-1: a base branch's head commit as a judgment read it, and that commit's check rollup
    state (None when no check ran on it)"""

    branch: str
    commit: str
    rollup: Rollup | None

    def __post_init__(self) -> None:
        if not self.branch or SHA.fullmatch(self.commit) is None:
            raise ShipmillError(f"a base head is a branch and its full commit, got {self.branch!r} {self.commit!r}")


@dataclass(frozen=True, slots=True)
class VerdictKey:
    """S-159-1: every input one judgment of a pull request read, each a named part: the pull
    request, its head and the head's check rollup, its updatedAt, the updatedAt of every issue or
    pull request whose thread or state it read, the base branch's head with its rollup (None when
    it read none: a draft, a closed pull request), the policy commit it read its files at (None
    outside a checkout), the rules (shipmill's version and `decide classify`'s command), the
    arguments that change a verdict, and the key's own schema. Two keys are equal only when every
    part is (`model.ItemRef` compares its repo case-blind, a time as its moment)"""

    pull: ItemRef
    head: str
    checks: Rollup | None
    updated: dt.datetime
    threads: tuple[tuple[ItemRef, dt.datetime], ...]
    base: BaseHead | None
    policy: str | None
    rules: tuple[str, ...]
    args: tuple[str, ...]
    schema: int = VERDICT_KEY_SCHEMA

    def __post_init__(self) -> None:
        if SHA.fullmatch(self.head) is None:
            raise ShipmillError(f"{self.pull}'s key names a full head commit, got {self.head!r}")
        if self.policy is not None and SHA.fullmatch(self.policy) is None:
            raise ShipmillError(f"{self.pull}'s key names a full policy commit, got {self.policy!r}")
        if not self.rules or not all(isinstance(r, str) and r for r in self.rules):
            raise ShipmillError(f"{self.pull}'s key names the rules that judged it, got {self.rules!r}")
        if not all(isinstance(a, str) for a in self.args):
            raise ShipmillError(f"{self.pull}'s key's arguments are words, got {self.args!r}")
        if isinstance(self.schema, bool) or not isinstance(self.schema, int) or self.schema < 1:
            raise ShipmillError(f"{self.pull}'s key schema is a whole number, got {self.schema!r}")
        object.__setattr__(self, "updated", _utc(self.updated, f"{self.pull}'s updatedAt"))
        threads = {ref: _utc(at, f"{ref}'s updatedAt") for ref, at in self.threads}
        if len(threads) != len(self.threads):
            raise ShipmillError(f"{self.pull}'s key names a thread twice: {self.threads!r}")
        object.__setattr__(self, "threads", tuple(sorted(threads.items())))


@dataclass(frozen=True, slots=True)
class StoredRefusal:
    """One refusal of a stored verdict as `pr_gate.py --json` printed it (spec 154)"""

    code: str
    rule: str | None
    message: str
    fix: str | None
    next: str


@dataclass(frozen=True, slots=True)
class StoredVerdict:
    """S-159-3: a verdict as its run reached it before the land window's step (section 2): its
    word, its lines and `--json` refusals as printed, the held labels and the window's
    `last_held_merge` it read, and when it was judged"""

    word: str
    lines: tuple[str, ...]
    refusals: tuple[StoredRefusal, ...]
    held: tuple[str, ...]
    last_held_merge: dt.datetime | None
    judged_at: dt.datetime

    def __post_init__(self) -> None:
        if self.word not in VERDICT_WORDS:
            raise ShipmillError(f"a stored verdict is one of {sorted(VERDICT_WORDS)}, got {self.word!r}")
        if not self.lines or not all(isinstance(line, str) and "\n" not in line for line in self.lines):
            raise ShipmillError(f"a stored verdict holds its lines, one a line, got {self.lines!r}")
        if self.held and self.word != "READY":
            raise ShipmillError(f"only a READY verdict is held by the land window, got {self.word} held {self.held}")
        if self.last_held_merge is not None:
            object.__setattr__(self, "last_held_merge", _utc(self.last_held_merge, "last_held_merge"))
        object.__setattr__(self, "judged_at", _utc(self.judged_at, "judged_at"))


class VerdictStore(Protocol):
    """S-159-15, section 6: where verdicts are kept for reuse. `store.cache.Cache` implements it
    over the cache's `verdicts` table; tests hand a fake. A reader or writer takes a
    `VerdictStore` and never imports `store.cache` or `sqlite3`"""

    def get(self, pull: ItemRef, key: VerdictKey) -> StoredVerdict | None:
        """The stored verdict of pull when its key equals key part for part; None otherwise, a
        mismatched key being no verdict, never an old one"""
        ...

    def put(self, pull: ItemRef, key: VerdictKey, verdict: StoredVerdict) -> bool:
        """Keep verdict under key, unless the stored one was judged later (S-159-6); whether it
        was written"""
        ...

    def forget(self, pulls: Iterable[ItemRef]) -> None:
        """Drop the verdicts of these pull requests"""
        ...

    def threads(self, pull: ItemRef) -> tuple[ItemRef, ...]:
        """The items the stored key of pull names as its threads, so a reader reads their facts to
        build its own key (section 5); none without a stored verdict of this key schema"""
        ...
