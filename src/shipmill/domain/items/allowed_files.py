"""The files an issue's verdict allows its build to change (spec 085, D-177): the comment that says so, its
`Files:` lines, and which changed file they cover. The merge gate holds a pull request by it, and
`triage verdict` reads what it is about to post by it, so no verdict is posted that the gate can't read"""

from collections.abc import Callable, Iterable, Sequence

from shipmill.domain.grammar import BACKTICKED, FILES_LINE, path_glob
from shipmill.domain.items.plan_section import unfenced
from shipmill.domain.marks.codec import marker_line
from shipmill.domain.marks.question_family import first_line

ALLOWING = ("Triage: **implement**", "Proposed plan:")
"""How the line of a comment that gives an issue's allowed files starts"""


def allowing_line(body: str) -> str:
    """The line ALLOWING is matched against: the comment's first past its leading marker lines, each with
    the visible line right above it (spec 160), so a `Proposed plan:` under the needs-decision pair counts
    (#1594); a marker after text, or another HTML comment, is the line itself"""
    lines = body.lstrip().split("\n")
    at = 0
    while at < len(lines):
        if marker_line(lines[at]):
            at += 1
        elif at + 1 < len(lines) and lines[at].strip() and marker_line(lines[at + 1]):
            at += 2
        else:
            break
    return first_line("\n".join(lines[at:]))


def files_lines(body: str) -> tuple[tuple[str, ...] | None, str]:
    """The backticked paths of the comment's `Files:` lines, none read in a fence, and why they can't be
    read ("" when they can). None without such a line"""
    paths: list[str] = []
    lines = [found["paths"] for line in unfenced(body) if (found := FILES_LINE.match(line)) is not None]
    for line in lines:
        named = BACKTICKED.findall(line)
        why = files_problem(named)
        if why:
            return None, why
        paths += named
    return (tuple(paths) if lines else None), ""


def files_problem(named: Sequence[str]) -> str:
    """Why a `Files:` line's paths can't be read, or "" when they can"""
    if not named:
        return "`Files:` names no path in backticks"
    for path in named:
        if not path.strip():
            return "`Files:` names an empty path"
        if path.startswith("/"):
            return f"`Files:` names an absolute path, `{path}`"
        if ".." in path:
            return f"`Files:` names a path holding `..`, `{path}`"
    return ""


def covered(changed: str, paths: Iterable[str]) -> bool:
    """The changed file equals a path, is under one ending in "/", or matches one as a glob"""
    return any(
        changed == p or (p.endswith("/") and changed.startswith(p)) or path_glob(p).fullmatch(changed) for p in paths
    )


def bare_folder(changed: str, paths: Iterable[str]) -> str | None:
    """The path that names a folder the changed file is under without its slash, so it covers nothing
    there (#3335)"""
    return next((p for p in paths if not p.endswith("/") and changed.startswith(f"{p}/")), None)


def unslashed(paths: Iterable[str], is_folder: Callable[[str], bool]) -> str:
    """What `triage verdict` says of paths that name folders without their slash, "" for none"""
    folders = [path for path in paths if not path.endswith("/") and is_folder(path)]
    return ", ".join(f"`{path}` is a folder, which allows its files only as `{path}/`" for path in folders)
