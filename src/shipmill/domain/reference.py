"""Spec 166 section 4: the references `domain.marks.codec`'s keys type, lifted from `model.py` with the
codec, since `domain` imports nothing outside it: `ItemRef`, an issue's, a pull request's or a
goal's, and `GoalRef`, a goal's id as given. `model.py` imports both back.
"""

from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import GOAL_ID, GOAL_REF, HOME_GOAL, HOME_REF, LARGEST, REF, REPO


@dataclass(frozen=True, slots=True, eq=False, init=False)
class ItemRef:
    """S-153-1, S-153-3: the one reference to an issue or pull request, owner/name#N. It refuses
    a repo or a number outside REF's grammar at construction, so it never holds a quote,
    a space or a #; equality, hash and order follow `key`, the repo compared case-blind, and its
    str keeps the repo as it was read. S-161-27: or a goal of the repo's direction, `owner/name
    G-n` (`ItemRef(repo, goal="G-3")`), which holds a goal id and no number: its `number` refuses,
    and a repo's goals order after its numbered items, by n"""

    repo: str
    item: int | str  # the issue or pull request's number, or the goal's id

    def __init__(self, repo: str, number: int | None = None, *, goal: str | None = None) -> None:
        if not isinstance(repo, str) or REPO.fullmatch(repo) is None:
            raise ShipmillError(f"{repo!r} is no owner/name repo")
        if (number is None) == (goal is None):
            raise ShipmillError(f"an item of {repo} holds a number or a goal id, not {number!r} and {goal!r}")
        if goal is not None:
            if not isinstance(goal, str) or GOAL_ID.fullmatch(goal) is None:
                raise ShipmillError(f"{goal!r} is no goal id G-n of {repo}")
            item: int | str = goal
        elif isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= LARGEST:
            raise ShipmillError(f"{number!r} is no item number of {repo}")
        else:
            item = number
        object.__setattr__(self, "repo", repo)
        object.__setattr__(self, "item", item)

    @classmethod
    def parse(cls, text: str, home: str | None = None, *, goals: bool = False) -> ItemRef:
        """owner/name#N, or #N as an item of home when a home repo is given; any other text, and
        #N with no home, is refused. S-161-27: with goals, also owner/name G-n, or G-n with a
        home; a reader of an issue or pull request (a marker's ref keys, `chains`) parses without
        goals, so a goal's id there is refused as before"""
        found = REF.fullmatch(text)
        if found is not None:
            return cls(found["repo"], int(found["number"]))
        own = HOME_REF.fullmatch(text)
        if own is not None and home is not None:
            return cls(home, int(own["number"]))
        if not goals:
            raise ShipmillError(f"{text!r} is no owner/name#N reference")
        goal = GOAL_REF.fullmatch(text)
        if goal is not None:
            return cls(goal["repo"], goal=goal["goal"])
        if HOME_GOAL.fullmatch(text) is not None and home is not None:
            return cls(home, goal=text)
        raise ShipmillError(f"{text!r} is no owner/name#N or owner/name G-n reference")

    @property
    def goal(self) -> str | None:
        """The goal id of a goal's ref; None for an issue or pull request"""
        return self.item if isinstance(self.item, str) else None

    @property
    def number(self) -> int:
        """The issue or pull request's number; a goal's ref holds none and refuses"""
        if isinstance(self.item, str):
            raise ShipmillError(f"{self} is a goal: it has no issue or pull request number")
        return self.item

    @property
    def key(self) -> tuple[str, int | str]:
        return self.repo.casefold(), self.item

    @property
    def order(self) -> tuple[str, int, int]:
        """A repo's numbered items by number, then its goals by n (G-2 before G-10)"""
        if isinstance(self.item, str):
            return self.repo.casefold(), 1, int(self.item[2:])
        return self.repo.casefold(), 0, self.item

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ItemRef) and self.key == other.key

    def __hash__(self) -> int:
        return hash(self.key)

    def __lt__(self, other: ItemRef) -> bool:
        return self.order < other.order

    def __le__(self, other: ItemRef) -> bool:
        return self.order <= other.order

    def __gt__(self, other: ItemRef) -> bool:
        return self.order > other.order

    def __ge__(self, other: ItemRef) -> bool:
        return self.order >= other.order

    def __repr__(self) -> str:
        if isinstance(self.item, str):
            return f"ItemRef(repo={self.repo!r}, goal={self.item!r})"
        return f"ItemRef(repo={self.repo!r}, number={self.item!r})"

    def __str__(self) -> str:
        if isinstance(self.item, str):
            return f"{self.repo} {self.item}"
        return f"{self.repo}#{self.item}"

    def shown(self, home: ItemRef | str) -> str:
        """#N or G-n in home's repo (an item's, or a repo's owner/name), else its full form"""
        repo = home.repo if isinstance(home, ItemRef) else home
        if self.repo.casefold() != repo.casefold():
            return str(self)
        return self.item if isinstance(self.item, str) else f"#{self.item}"


@dataclass(frozen=True, slots=True)
class GoalRef:
    """S-106-25, S-158-25: a goal of the direction by its id, as given (the item `status --item`
    names, or an issue's `Serves: G-n` line); moved here from `item_status`"""

    given: str
    goal: str

    def __post_init__(self) -> None:
        if not isinstance(self.goal, str) or GOAL_ID.fullmatch(self.goal) is None:
            raise ShipmillError(f"{self.goal!r} is no goal id G-n")

    @classmethod
    def parse(cls, text: str) -> GoalRef:
        """G-n, with no space around it; any other text is refused"""
        return cls(text, text)

    def __str__(self) -> str:
        return self.goal
