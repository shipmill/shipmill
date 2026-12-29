"""The number a new decision, spec, direction item or review rule takes (spec 177): reserved on GitHub as a
ref, so two branches never take the same one, or, when the caller asks, counted from the checkout alone"""

import functools
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import decision_log, spec_format
from shipmill.domain.gate.protected import REVIEW
from shipmill.domain.gate.reserved import DIRECTION, ReservedId, Series
from shipmill.ops.effect import reported
from shipmill.ops.refusal import Refused
from shipmill.policy import direction, rubric

UNRESERVED = "--unreserved"
UNRESERVED_HELP = "count the number from the checkout alone, with no call to GitHub: another branch may take it too"
ALONE = f"pass {UNRESERVED} to count the number from the checkout alone, which reserves nothing"


class Tree(Protocol):
    """The files of a working tree or of a commit, each named from the top"""

    def names(self) -> Sequence[str]:
        """Every file, a symlink left out"""
        ...

    def text(self, path: str, /) -> str | None:
        """A file's text; None when there is no such file"""
        ...


class Repo(Protocol):
    """A repo on GitHub, its default branch fetched into the checkout"""

    @property
    def trees(self) -> Sequence[Tree]:
        """The trees whose ids count: the default branch's, and the working tree where it does"""
        ...

    def retired(self, series: Series, /) -> frozenset[int]:
        """Every number of the series the trees' history had, for a series whose items are taken out"""
        ...

    def listed(self, series: Iterable[Series], /) -> frozenset[ReservedId]:
        """Every number of the series that is reserved"""
        ...

    def create(self, id: ReservedId, /) -> bool:
        """Reserve the number; False when its ref is there already"""
        ...


@dataclass(frozen=True, slots=True)
class Places:
    """Where a tree keeps its decisions log, the first of `logs` that is there, and its specs"""

    logs: tuple[str, ...] = decision_log.LOGS
    specs: str = "docs/specs"


@dataclass(frozen=True, slots=True)
class Use:
    """An id a tree has. `file` tells one REVIEW.md's I-1 from another's, and is empty for every other id"""

    id: ReservedId
    file: str = ""


def uses(tree: Tree, places: Places, series: Iterable[Series] = tuple(Series)) -> frozenset[Use]:
    """Every id of the series the tree has"""
    asked = frozenset(series)
    found: set[Use] = set()
    if Series.DECISION in asked:
        log = next((text for path in places.logs if (text := tree.text(path)) is not None), "")
        found |= {Use(ReservedId(Series.DECISION, e.number)) for e in decision_log.parse(log)[0] if e.number}
    if Series.SPEC in asked:
        numbers = (_spec(name, places.specs) for name in tree.names())
        found |= {Use(ReservedId(Series.SPEC, number)) for number in numbers if number}
    if asked & DIRECTION:
        bodies = direction.read(tree.text).bodies.values()
        lines = (ReservedId.of_line(line) for body in bodies for _, line in body.lines)
        found |= {Use(id) for id in lines if id is not None and id.series in asked & DIRECTION}
    if Series.RULE in asked:
        for name in tree.names():
            if PurePosixPath(name).name == REVIEW:
                rules = rubric.parse(tree.text(name) or "", name)[0].important
                found |= {Use(ReservedId(Series.RULE, rule.id.number), name) for rule in rules}
    return frozenset(found)


def _spec(path: str, folder: str) -> int | None:
    """The number of the spec at path; None for a file that is no spec of the folder"""
    file = PurePosixPath(path)
    ours = file.parent == PurePosixPath(folder) and spec_format.is_spec(file.name)
    return int(file.name.partition("-")[0]) if ours else None


@dataclass(frozen=True, slots=True)
class Taken:
    """The number a command took, and whether it is reserved on GitHub"""

    id: ReservedId
    reserved: bool


class Numbers(Protocol):
    """Gives the next number of a series"""

    def take(self, series: Series, held: Iterable[int], /) -> Taken:
        """A number above every one held, which are those the caller's own files have or had. Called last,
        once nothing else can refuse the command, since a number taken is used up"""
        ...


class Counted:
    """Numbers counted from what the caller holds, with no call to GitHub"""

    def take(self, series: Series, held: Iterable[int]) -> Taken:
        return Taken(ReservedId(series, max(held, default=0) + 1), False)


@dataclass(frozen=True, slots=True)
class Known:
    """What a repo knows of its numbers, its log and specs at places"""

    repo: Repo
    places: Places = Places()

    def used(self, series: Series) -> frozenset[int]:
        """Every number of the series a tree has, or its history had"""
        held = {use.id.number for tree in self.repo.trees for use in uses(tree, self.places, (series,))}
        return self.repo.retired(series) | held


@dataclass(frozen=True, slots=True)
class Reserving:
    """Numbers each reserved on GitHub before it is given. `connect` reaches the repo, once a number is asked for"""

    connect: Callable[[], Known]

    def take(self, series: Series, held: Iterable[int]) -> Taken:
        known = _naming_the_way_out(self.connect)
        listed = _naming_the_way_out(lambda: known.repo.listed((series,)))
        number = max({*held, *known.used(series), *(id.number for id in listed)}, default=0) + 1
        while not _naming_the_way_out(functools.partial(known.repo.create, ReservedId(series, number))):
            number += 1
        return Taken(ReservedId(series, number), True)


def _naming_the_way_out[T](step: Callable[[], T]) -> T:
    """The step's answer; its failure names `--unreserved` too"""
    try:
        return step()
    except ShipmillError as error:
        refusals = reported(error).refusals
        raise Refused([replace(r, fix=ALONE if r.fix is None else f"{r.fix}, or {ALONE}") for r in refusals]) from error


def reserve(known: Known, ids: Sequence[ReservedId]) -> tuple[tuple[ReservedId, ...], tuple[ReservedId, ...]]:
    """Reserve ids already written: those reserved now, and those somebody else has, by a ref or on the default
    branch, the one tree of known"""
    ours: list[ReservedId] = []
    taken: list[ReservedId] = []
    used = {series: known.used(series) for series in dict.fromkeys(id.series for id in ids)}
    for id in dict.fromkeys(ids):
        try:
            free = id.number not in used[id.series] and known.repo.create(id)
        except ShipmillError as error:
            if not ours:
                raise
            done = ", ".join(map(str, ours))
            refusals = reported(error).refusals
            raise Refused([replace(r, message=f"{r.message}; reserved before it: {done}") for r in refusals]) from error
        (ours if free else taken).append(id)
    return tuple(ours), tuple(taken)


def added(work: Tree, base: Tree) -> tuple[ReservedId, ...]:
    """The ids the working tree has and the base lacks, a review rule's by its file"""
    return tuple(sorted({use.id for use in uses(work, Places()) - uses(base, Places())}))


def unreserved(new: Sequence[ReservedId], listed: Callable[[Iterable[Series]], frozenset[ReservedId]]) -> list[str]:
    """Which of the ids have no ref; the refs aren't read when there is no id"""
    if not new:
        return []
    have = listed(dict.fromkeys(id.series for id in new))
    return [str(id) for id in new if id not in have]


def reserve_command(ids: Sequence[str]) -> str:
    """The command that reserves the ids"""
    return f"{cli_command()} script ids reserve {' '.join(ids)}"
