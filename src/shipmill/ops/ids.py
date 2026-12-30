"""The number a new decision, spec, direction item or review rule takes (spec 177): reserved on GitHub as a
ref, so two branches never take the same one, or, when the caller asks, counted from the checkout alone"""

import functools
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath
from typing import Protocol, Self

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import decision_log, spec_format
from shipmill.domain.gate.protected import REVIEW
from shipmill.domain.gate.reserved import DIRECTION, ReservedId, Series
from shipmill.domain.items.hub import Unsettled
from shipmill.ops.effect import reported
from shipmill.ops.refusal import Refused
from shipmill.policy import direction, rubric

UNRESERVED = "--unreserved"
UNRESERVED_HELP = "count the number from the checkout alone, with no call to GitHub: another branch may take it too"
ALONE = f"pass {UNRESERVED} to count the number from the checkout alone, which reserves nothing"


class Tree(Protocol):
    """The files of a working tree or of a commit, each named from the top, a symlink inside it followed"""

    def names(self) -> Sequence[str]:
        """Every file"""
        ...

    def names_in(self, folder: str, /) -> Sequence[str]:
        """The names of a folder's own files; none without the folder"""
        ...

    def real(self, path: str, /) -> str | None:
        """The path with its links followed; None for one a link leads out of the tree"""
        ...

    def text(self, path: str, /) -> str | None:
        """A file's text; None when there is no such file"""
        ...

    def texts(self, paths: Sequence[str], /) -> Sequence[str | None]:
        """Each file's text, read at once"""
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
    """Where a tree may keep decisions and specs. A repo has one series of each, so a log or a folder a command
    is given counts beside the standard ones"""

    logs: tuple[str, ...] = (*decision_log.LOGS, decision_log.FOLDER)
    specs: tuple[str, ...] = ("docs/specs",)

    def beside(self, logs: Sequence[str] = (), specs: Sequence[str] = ()) -> Self:
        """These places and the ones given"""
        return replace(self, logs=(*self.logs, *logs), specs=(*self.specs, *specs))


@dataclass(frozen=True, slots=True)
class Use:
    """An id a tree has. `file` tells one REVIEW.md's I-1 from another's, and is empty for every other id.
    `words` tell the item from another of the same id: a spec's file name, else its title or text"""

    id: ReservedId
    file: str = ""
    words: str = field(default="", compare=False)


def uses(tree: Tree, places: Places, series: Iterable[Series] = tuple(Series)) -> frozenset[Use]:
    """Every id of the series the tree has"""
    asked = frozenset(series)
    found: set[Use] = set()
    if Series.DECISION in asked:
        folders = [path for path in places.logs if not path.endswith(".md")]
        own = [f"{at}/{name}" for at in folders for name in decision_log.by_number(tree.names_in(at))]
        entries = (e for text in tree.texts([*places.logs, *own]) for e in decision_log.parse(text or "")[0])
        found |= {Use(ReservedId(Series.DECISION, e.number), words=e.title) for e in entries if e.number}
    if Series.SPEC in asked:
        specs = (name for folder in places.specs for name in tree.names_in(folder) if spec_format.is_spec(name))
        found |= {Use(ReservedId(Series.SPEC, n), words=name) for name in specs if (n := int(name.partition("-")[0]))}
    if asked & DIRECTION:
        bodies = direction.read(tree.text).bodies.values()
        lines = ((ReservedId.of_line(line), line) for body in bodies for _, line in body.lines)
        found |= {Use(id, words=line) for id, line in lines if id is not None and id.series in asked & DIRECTION}
    if Series.RULE in asked:
        for name in _reviews(tree):
            rules = rubric.parse(tree.text(name) or "", name)[0].important
            found |= {Use(ReservedId(Series.RULE, rule.id.number), name, rule.text) for rule in rules}
    return frozenset(found)


def _reviews(tree: Tree) -> frozenset[str]:
    """Every REVIEW.md of the tree, one that is a link by the file it names"""
    files = (tree.real(name) for name in tree.names() if PurePosixPath(name).name == REVIEW)
    return frozenset(file for file in files if file is not None)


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
class InUse:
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

    connect: Callable[[], InUse]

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
        again = "run it again, which takes the next number" if isinstance(error, Unsettled) else None
        refusals = [
            replace(r, fix=" or ".join(filter(None, (again or r.fix, ALONE)))) for r in reported(error).refusals
        ]
        raise Refused(refusals) from error


def reserve(known: InUse, ids: Sequence[ReservedId]) -> tuple[tuple[ReservedId, ...], tuple[ReservedId, ...]]:
    """Reserve ids already written: those reserved now, and those somebody else has, by a ref or on the default
    branch, the one tree of known"""
    ours: list[ReservedId] = []
    taken: list[ReservedId] = []
    used = {series: known.used(series) for series in dict.fromkeys(id.series for id in ids)}
    for id in dict.fromkeys(ids):
        try:
            free = id.number not in used[id.series] and known.repo.create(id)
        except ShipmillError as error:
            done = f"; reserved before it: {', '.join(map(str, ours))}" if ours else ""
            unsure = f"run it again for {id}: if it reads as taken, this run may be what reserved it"
            fix = unsure if isinstance(error, Unsettled) else None
            refusals = [replace(r, message=r.message + done, fix=fix or r.fix) for r in reported(error).refusals]
            raise Refused(refusals) from error
        (ours if free else taken).append(id)
    return tuple(ours), tuple(taken)


class Base(Protocol):
    """What a change is made against: its merge-base with a ref, and that ref"""

    @property
    def merged(self) -> Tree:
        """The merge-base's files"""
        ...

    @property
    def tip(self) -> Tree:
        """The ref's own files, which may hold more by now"""
        ...

    def landed(self) -> Tree | None:
        """The default branch's files, for a change made against another; None when the checkout lacks them"""
        ...

    def had(self, series: Series, file: str, /) -> frozenset[int]:
        """Every number of the series the ref's history had, a review rule's in that file"""
        ...


def added(work: Tree, base: Base) -> tuple[ReservedId, ...]:
    """The ids the working tree has and the base lacks, a review rule's by its file. An item that was there before
    is none of them: one the ref or the default branch has by now, one a revert brings back, or a rule of a file
    that moved. Another item of an id the ref has by now is one: the two collide"""
    places = Places()
    merged = uses(base.merged, places)
    new = uses(work, places) - merged
    if not new:
        return ()
    before = {*merged, *uses(base.tip, places)}
    files = _reviews(work)
    moved = {use.id for use in before if use.file and use.file not in files}
    same = _items(before)
    left = {use for use in new if (use.id, use.words) not in same and not (use.file and use.id in moved)}
    held = {key: base.had(*key) for key in {(use.id.series, use.file) for use in left - before}}
    left = {use for use in left if use in before or use.id.number not in held[use.id.series, use.file]}
    landed = base.landed() if left else None
    if landed is not None:
        same = _items(uses(landed, places))
    return tuple(sorted({use.id for use in left if (use.id, use.words) not in same}))


def _items(found: Iterable[Use]) -> frozenset[tuple[ReservedId, str]]:
    return frozenset((use.id, use.words) for use in found)


def unreserved(new: Sequence[ReservedId], listed: Callable[[Iterable[Series]], frozenset[ReservedId]]) -> list[str]:
    """Which of the ids have no ref; the refs aren't read when there is no id"""
    if not new:
        return []
    have = listed(dict.fromkeys(id.series for id in new))
    return [str(id) for id in new if id not in have]


def reserve_command(ids: Sequence[str]) -> str:
    """The command that reserves the ids"""
    return f"{cli_command()} script ids reserve {' '.join(ids)}"
