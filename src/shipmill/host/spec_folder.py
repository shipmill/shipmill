"""A repo's specs as its working tree has them (spec 013): the folder's files parsed, its template, the next
spec's file written, and the proofs its tests hold"""

import os
from collections.abc import Iterator
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import spec_format, spec_proofs
from shipmill.domain.gate.same_spec import TEMPLATE
from shipmill.domain.gate.spec_format import NOT_SPECS, Spec

DEFAULT_DIR = Path("docs/specs")
SKIP_DIRS = frozenset({"node_modules", "target", "vendor", "venv", "dist", "build", "__pycache__"})
SKIP_ROOT_DIRS = frozenset({"tmp"})  # scratch space: agents' worktrees and drafts, whose tests aren't the repo's


def read_text(path: Path, shown: Path) -> str:
    """A UTF-8 file's text; shown names it in a refusal"""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ShipmillError(f"{shown} is not UTF-8 text: {exc}") from None


def ready(target: Path, shown: Path, *, folder: bool = False) -> None:
    """Refuse a target nothing can be written at, before its number is used up: one of the other kind, one under
    a file, or one in a folder this user can't write to"""
    if target.exists() and target.is_dir() is not folder:
        raise ShipmillError(f"{shown} is {'a file, not a folder' if folder else 'a folder, not a file'}")
    above = (target, *target.absolute().parents)
    if broken := next((path for path in above if path.is_symlink() and not path.exists()), None):
        if folder or broken != target or not target.resolve().parent.is_dir():
            raise ShipmillError(f"{shown} can't be written: {broken.name} is a link to nothing")
        above = (target.resolve().parent,)  # the write makes the file the link names
    there = next(path for path in above if path.exists())
    if there != target and not there.is_dir():
        raise ShipmillError(f"{shown} is under {there.name}, which is a file")
    if not os.access(there, os.W_OK):
        raise ShipmillError(f"{shown} can't be written: no permission")


class SpecFolder:
    """The specs folder of the checkout at root; every path it names is directory's, as it was given"""

    def __init__(self, root: Path, directory: Path = DEFAULT_DIR) -> None:
        self._folder = root / directory
        self.directory = directory

    def exists(self) -> bool:
        return self._folder.is_dir()

    def template(self) -> str:
        """The template a spec is written from: the folder's TEMPLATE.md, or the built-in one"""
        path = self._folder / "TEMPLATE.md"
        return read_text(path, self.directory / path.name) if path.is_file() else TEMPLATE

    def ready(self) -> None:
        """Refuse a folder no spec can be written in"""
        ready(self._folder, self.directory, folder=True)

    def names(self) -> tuple[str, ...]:
        """The folder's Markdown files, none without the folder"""
        return tuple(sorted(path.name for path in self._folder.glob("*.md"))) if self.exists() else ()

    def load(self) -> tuple[list[Spec], list[str]]:
        """Every spec, and every format problem found: the files', the template's placeholders left in a spec
        past its draft, and a number two specs have"""
        if not self.exists():
            raise ShipmillError(f"no {self.directory}: nothing has been specified yet")
        specs: list[Spec] = []
        problems: list[str] = []
        template = self.template()
        for name in self.names():
            if name in NOT_SPECS:
                continue
            path = self.directory / name
            spec, found = spec_format.parse(path, read_text(self._folder / name, path))
            problems += found
            if spec is not None:
                specs.append(spec)
                problems += spec_format.placeholder_problems(spec, template)
        return specs, problems + spec_format.repeated(specs)

    def named(self, wanted: str) -> tuple[Spec, list[str]]:
        """The spec named as NNN, 7, or S-007, and its own problems"""
        number = spec_format.spec_number(wanted)
        specs, problems = self.load()
        spec = next((s for s in specs if s.number == number), None)
        if spec is None:
            raise ShipmillError(f"no spec S-{number:03d} in {self.directory}")
        return spec, [p for p in problems if p.startswith(f"{spec.path}:")]

    def write(self, name: str, text: str) -> None:
        """Write a new file of the folder, made when missing; one that is there already is refused"""
        self._folder.mkdir(parents=True, exist_ok=True)
        try:
            with open(self._folder / name, "x", encoding="utf-8") as file:
                file.write(text)
        except FileExistsError:
            raise ShipmillError(f"{self.directory / name} is there already") from None


def proofs(root: Path, under: Path) -> dict[tuple[int, int], list[str]]:
    """The proofs of the test files under a folder of the checkout, hidden folders and builds' skipped"""
    walked = root / under
    if not walked.is_dir():
        raise ShipmillError(f"no folder {under} to look for tests in")
    found: dict[tuple[int, int], list[str]] = {}
    for path in _files(walked):
        within = path.relative_to(walked)
        if not spec_proofs.patterns(within.as_posix()):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for key, place in spec_proofs.proofs_of(within.as_posix(), text, str(under / within)):
            found.setdefault(key, []).append(place)
    return found


def _files(root: Path) -> Iterator[Path]:
    for folder, dirs, files in os.walk(root):
        skip = SKIP_DIRS | SKIP_ROOT_DIRS if Path(folder) == root else SKIP_DIRS
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in skip)
        yield from (Path(folder) / name for name in sorted(files))
