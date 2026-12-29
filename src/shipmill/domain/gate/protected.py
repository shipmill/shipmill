"""A REVIEW.md's `## Protected areas`, as the merge gate and a change's zones hold the files they cover: read with
`domain.items.plan_section.sections`, the one splitter of a text's headings and fences"""

import fnmatch
import itertools
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass

from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.grammar import PROTECTED_AREA
from shipmill.domain.items.plan_section import sections

REVIEW = "REVIEW.md"
AREAS = "Protected areas"


@dataclass(frozen=True)
class Protected:
    glob: str
    why: str
    file: str  # the REVIEW.md that lists it

    def covers(self, path: str) -> bool:
        """The glob from the repo's root, or, in a subdirectory's REVIEW.md, from its folder
        too (`shipmill review protect --dir` writes it so); matching more is the safe side"""
        folder = self.file[: -len(REVIEW)]
        inner = path[len(folder) :] if folder and path.startswith(folder) else None
        return matches(self.glob, path) or (inner is not None and matches(self.glob, inner))


def protected_areas(text: str, file: str) -> list[Protected]:
    """A REVIEW.md's Protected areas items, with `policy.rubric`'s line rule; a line that breaks
    it stops the gate, since a glob it can't read could guard anything"""
    found: list[Protected] = []
    for section in sections(text):  # a level-one heading counts too, as in `policy.rubric`
        if section.title != AREAS:
            continue
        for number, line in section.lines:
            if not line.strip():
                continue
            item = PROTECTED_AREA.fullmatch(line)
            if item is None or not item.group(1) or item.group(1) != item.group(1).strip():
                raise GateError(
                    f"{file}:{number}: a Protected areas item is one line ``- `<glob>`: <why>``; "
                    "fix it on the default branch (`shipmill review check`)"
                )
            found.append(Protected(item.group(1), item.group(2).strip(), file))
    return found


def matches(glob: str, path: str) -> bool:
    """fnmatch, where `*` also matches `/`, or the path sits under the glob's directory; `**/` matches no folder
    at all too, as git reads it, so `**/*.sql` covers the root's files (#3829)"""
    return any(_matches(reading, path) for reading in _readings(glob))


def _readings(glob: str) -> Iterator[str]:
    """The glob as it is written, then with each `**/` that is a whole folder of it left out, in every mix"""
    *folders, name = glob.split("/")
    for kept in itertools.product(*((f"{folder}/", "") if folder == "**" else (f"{folder}/",) for folder in folders)):
        yield "".join(kept) + name


def _matches(glob: str, path: str) -> bool:
    stem = glob.rstrip("*").rstrip("/")
    return path == glob or fnmatch.fnmatchcase(path, glob) or (bool(stem) and path.startswith(stem + "/"))


def areas_over(reviews: Mapping[str, str], files: Iterable[str]) -> list[Protected]:
    """The areas of the REVIEW.md files over the files, the nearest to the root first"""
    return [area for name in names_over(reviews, files) for area in protected_areas(reviews[name], name)]


def names_over(names: Iterable[str], files: Iterable[str]) -> list[str]:
    """Those of names that are the root's REVIEW.md or a folder's on the way to the files, the
    nearest to the root first"""
    wanted = {REVIEW}
    for path in files:
        parts = path.split("/")[:-1]
        wanted.update("/".join(parts[: i + 1]) + "/" + REVIEW for i in range(len(parts)))
    return sorted((n for n in names if n in wanted), key=lambda n: (n.count("/"), n))
