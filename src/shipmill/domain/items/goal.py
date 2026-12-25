"""Spec 161 section 8: a goal of kind goal of the repo's direction (spec 105) as the item graph and
the cache read it, its end (spec 106) and the direction's reads, lifted from `model.py` and
`product.py` (spec 166 build 4).

M-1: a goal's end is typed fields, the date and the reason (None for met), parsed once by the
direction's reader (`product.parse_end`); nothing here reads a `Met:` or `Dropped:` sentence.

`GoalKind` and `Horizon` (spec 105) are here from `policy.direction`, which imports both back, since
a goal's plan is read by its goal's kind and its `By:` line is a horizon (`domain.items.goal_plan`)"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import HORIZON_DATE, HORIZON_RELEASE
from shipmill.domain.items.fields import typed
from shipmill.domain.reference import ItemRef

END_FORM = "`. Met: <YYYY-MM-DD>` or `. Dropped: <YYYY-MM-DD>: <reason>`, after its horizon"
"""How a goal's end is written in the direction, as a refusal names it"""


@dataclass(frozen=True, slots=True)
class GoalEnd:
    """How a goal of kind goal ended (spec 106): met on a date, or dropped on a date for a
    reason; the maintainer's record in the direction (D-34). Built by `product.parse_end`, or by
    `product met` and `product drop`"""

    on: dt.date
    reason: str | None  # None for met; a dropped goal's, one non-empty line

    def __post_init__(self) -> None:
        if self.reason is not None and (not self.reason.strip() or "\n" in self.reason):
            raise ShipmillError(f"a dropped goal's reason is one non-empty line; a goal ends {END_FORM}")

    @property
    def state(self) -> str:
        """`met` or `dropped`, as `product show --json` gives it"""
        return "met" if self.reason is None else "dropped"

    def __str__(self) -> str:
        """The end as its sentence reads after the goal's horizon, `Met: <date>` or `Dropped:
        <date>: <reason>`, which the graph's JSON prints"""
        if self.reason is None:
            return f"Met: {self.on.isoformat()}"
        return f"Dropped: {self.on.isoformat()}: {self.reason}"


class GoalKind(StrEnum):
    """What a goal of the direction is (spec 105): a goal, which ends when its check passes, or a
    standing measure, held at its threshold for good. A goal written in neither form has none"""

    GOAL = "goal"
    MEASURE = "measure"

    @property
    def form(self) -> str:
        """How a goal of this kind is written, as the refusals name it"""
        return _KIND_FORMS[self]


_KIND_FORMS = {
    GoalKind.GOAL: "`<outcome>. Check: <check>. By: <YYYY-MM-DD or X.Y.Z>`",
    GoalKind.MEASURE: "`Held: <statement>. Threshold: <threshold>. Source: <source>`",
}
HORIZON_FORM = "a date, `YYYY-MM-DD`, or a release, `X.Y.Z` with an optional `v`, with nothing after it"


@dataclass(frozen=True, slots=True)
class Horizon:
    """When a goal is due (spec 105): a calendar date, or a release; `text` is as written, a
    release's `v` included. Built by `parse`"""

    text: str
    date: dt.date | None  # None for a release

    def __post_init__(self) -> None:
        if self.date is None and HORIZON_RELEASE.fullmatch(self.text) is None:
            raise ShipmillError(f"a horizon is {HORIZON_FORM}; got `{self.text}`")
        if self.date is not None and self.text != self.date.isoformat():
            raise ShipmillError(f"a date horizon is written `{self.date.isoformat()}`; got `{self.text}`")

    @classmethod
    def parse(cls, text: str) -> Horizon:
        """`YYYY-MM-DD`, a valid calendar date, or `X.Y.Z` with an optional `v`; refused naming the form"""
        if HORIZON_DATE.fullmatch(text) is None:
            return cls(text, None)
        try:
            day = dt.date.fromisoformat(text)
        except ValueError:
            raise ShipmillError(f"a horizon is {HORIZON_FORM}; `{text}` is not a calendar date") from None
        return cls(text, day)

    @property
    def release(self) -> str | None:
        """The release, as written; None for a date"""
        return self.text if self.date is None else None

    def past(self, today: dt.date) -> bool | None:
        """For a date, whether it has ended by `today` in UTC, so false on the date itself; None
        for a release, whose passing the consumer reads from the forge's tags"""
        return None if self.date is None else today > self.date

    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True, slots=True)
class GoalFacts:
    """S-161 section 8: a goal of kind goal of the repo's direction (spec 105), as product intake
    reads it (`plan_rows.Goal`) from the default branch: its ref (`owner/name G-n`), its text, the
    end that closed it (spec 106; None while open) and its horizon, `by` as written and whether a
    date horizon has passed (None for a release or no horizon)"""

    ref: ItemRef
    text: str
    end: GoalEnd | None = None
    by: str | None = None
    past: bool | None = None

    def __post_init__(self) -> None:
        typed("a goal", "ref", self.ref, ItemRef)
        if self.ref.goal is None:
            raise ValueError(f"{self.ref} is no goal: a goal's facts carry a goal's ref, owner/name G-n")
        typed(self.ref, "text", self.text, str)
        typed(self.ref, "end", self.end, GoalEnd, optional=True)
        typed(self.ref, "by", self.by, str, optional=True)
        typed(self.ref, "past", self.past, bool, optional=True)
        if self.past is not None and self.by is None:
            raise ValueError(f"{self.ref}: only a goal with a horizon has one that has passed")

    @property
    def state(self) -> str | None:
        """`met` or `dropped`, as `product show --json` gives it; None while the goal is open"""
        return None if self.end is None else self.end.state


@dataclass(frozen=True, slots=True)
class KeptDirection:
    """S-161 section 8: a repo's goal rows and the blob SHA of each direction file they were read
    from, by path, as the cache keeps them, and when they were read"""

    shas: Mapping[str, str]
    goals: tuple[GoalFacts, ...]
    read_at: dt.datetime


@dataclass(frozen=True, slots=True)
class DirectionTree:
    """S-161 section 8: the default branch's commit and the blob SHA of each direction file in it
    (docs/product.md and the Markdown files under docs/product/), by path: one tree read"""

    commit: str
    shas: Mapping[str, str]


class DirectionReads(Protocol):
    """S-161-28: the direction's reads of GitHub: the tree's blob SHAs, and a file's text at a commit"""

    def tree(self, repo: str) -> DirectionTree: ...

    def text(self, repo: str, commit: str, path: str) -> str | None: ...
