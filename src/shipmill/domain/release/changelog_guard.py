"""The CHANGELOG guard's rules on a file's lines (Keep a Changelog, `## [Unreleased]` then `## [X]`): which
added lines sit outside Unreleased, how its headings read, where a misplaced entry moves, and how a
conflict keeps both sides. Line numbers count from 1"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError

UNRELEASED = "## [Unreleased]"
RELEASE = re.compile(r"^## \[")
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
CATEGORY = "### "
BULLET = ("- ", "* ")
ORDER = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")
BREAKING = re.compile(r"(?:\*\*breaking:?\*\*|breaking:)", re.IGNORECASE)
"""How an entry marked breaking starts, after its bullet (D-78)"""
TEST_FOLDERS = frozenset({"__tests__"})
"""A folder whose every file is a test (Jest's); a tests/ folder also holds fixtures, data no test opens by
the path it names"""
TEST_NAME = re.compile(r"^(?:test_.+|.+_(?:test|spec)\.\w+|.+\.(?:test|spec)\.\w+|.+Tests?\.\w+)$")
"""A test file's name, as pytest, Go, RSpec, Jest and JUnit name one: test_x.py, x_test.go, x_spec.rb,
x.test.ts, x.spec.js, XTest.java"""
FOLDS = "the stable release folds the fragments into the changelog before its CI runs, so the file is gone there"


@dataclass(frozen=True, slots=True)
class Changes:
    """What a diff did to the file: the new file's added lines and the old file's removed ones"""

    added: tuple[int, ...]
    removed: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Edit:
    """The file's new text and what was done to it"""

    text: str
    said: str


def changes(diff: str) -> Changes:
    """The changes of a file's `git diff -U0`"""
    added: list[int] = []
    removed: list[int] = []
    old = new = 0
    for line in diff.splitlines():
        if m := HUNK.match(line):
            old, new = int(m.group(1)), int(m.group(3))
        elif line.startswith("+") and not line.startswith("+++"):
            added.append(new)
            new += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed.append(old)
            old += 1
    return Changes(tuple(added), tuple(removed))


def unreleased_range(lines: list[str]) -> tuple[int, int]:
    """1-based, inclusive start and exclusive end of the Unreleased section"""
    starts = [i for i, line in enumerate(lines, 1) if line.rstrip() == UNRELEASED]
    if len(starts) != 1:
        raise ShipmillError(f"expected one '{UNRELEASED}' heading, found {len(starts)}")
    start = starts[0]
    end = next((i for i, line in enumerate(lines, 1) if i > start and RELEASE.match(line)), len(lines) + 1)
    return start, end


def heading_problems(lines: list[str], start: int, end: int) -> list[str]:
    """A bullet with no ### heading above it, or a ### heading seen twice, under Unreleased.
    A CHANGELOG with no ### heading anywhere has no categories to check."""
    uses_headings = any(line.startswith(CATEGORY) for line in lines)
    problems: list[str] = []
    seen: dict[str, int] = {}
    for n in range(start + 1, end):
        line = lines[n - 1]
        if line.startswith(CATEGORY):
            name = line[len(CATEGORY) :].strip()
            if name in seen:
                problems.append(
                    f"duplicate heading under Unreleased, line {n}: {line.rstrip()} (first at line {seen[name]})"
                )
            else:
                seen[name] = n
        elif line.startswith(BULLET) and not seen and uses_headings:
            problems.append(f"bullet with no ### heading under Unreleased, line {n}: {line.rstrip()}")
    return problems


def released_removals(old: list[str], removed: Sequence[int]) -> tuple[bool, list[int]]:
    """Whether the base's lines have an Unreleased heading, and the removed ones outside it.
    Right after a release the base has no Unreleased heading: every base line is released,
    and the heading itself is one of the added lines"""
    has_unreleased = any(line.rstrip() == UNRELEASED for line in old)
    old_start, old_end = unreleased_range(old) if has_unreleased else (0, 0)
    return has_unreleased, [n for n in removed if not old_start < n < old_end]


def breaking_problems(lines: list[str], first: int, end: int, label: str, majors: Sequence[str]) -> list[str]:
    """An entry marked Breaking at the start of its text under a ### heading [bump] major
    doesn't list, in lines first..end-1 (1-based); a bullet with no heading is reported
    elsewhere"""
    lists = ", ".join(f"{CATEGORY}{h}" for h in majors)
    problems: list[str] = []
    heading: str | None = None
    for n in range(first, end):
        line = lines[n - 1]
        if line.startswith(CATEGORY):
            heading = line[len(CATEGORY) :].strip()
        elif (
            line.startswith(BULLET)
            and heading is not None
            and heading not in majors
            and BREAKING.match(line[len(BULLET[0]) :])
        ):
            problems.append(
                f"{label}:{n}: a Breaking entry under {CATEGORY}{heading}; [bump] major lists {lists}:"
                f" move it under {CATEGORY}{majors[0]}"
            )
    return problems


def is_test_file(path: str) -> bool:
    """Whether a repo path is a test suite's file, in any language: named as a test, or in a test-only folder"""
    *folders, name = path.split("/")
    return not TEST_FOLDERS.isdisjoint(folders) or TEST_NAME.match(name) is not None


def literal(text: str, value: str) -> bool:
    """Whether the text holds value as a whole quoted string"""
    return re.search(rf"""(["'`]){re.escape(value)}\1""", text) is not None


def fragment_mentions(path: str, text: str, fragments: Sequence[str], folder: str) -> list[str]:
    """A line for each fragment path the test file's text names (#3962): as a path from the repo's root, or
    built from parts, the fragment's file name quoted where the fragments folder's name is quoted too. A
    joined path under another folder, such as a fixture's temporary one, or a longer name, is another file"""
    names_folder = literal(text, folder) or literal(text, folder.rsplit("/", 1)[-1])
    return [
        f"{path}: names {fragment}, a changelog fragment; {FOLDS}"
        for fragment in fragments
        if re.search(rf"(?<![\w.-])(?<![\w}}]/){re.escape(fragment)}(?![\w.-])", text)
        or (names_folder and literal(text, fragment.rsplit("/", 1)[-1]))
    ]


def moved(lines: list[str], old: list[str], changed: Changes, base: str) -> Edit | None:
    """The file with the entries added since base, whose lines are old, moved under Unreleased, each under
    its own ### heading; None when every added line is there"""
    start, end = unreleased_range(lines)
    outside = [n for n in changed.added if not start < n < end]
    if not outside:
        return None
    _, edited = released_removals(old, changed.removed)
    if edited:
        raise ShipmillError(
            f"lines removed from a released section since {base} (base lines {edited}); fix them by hand"
        )
    entries, involved, stray = misplaced_entries(lines, outside)
    uses_headings = any(line.startswith(CATEGORY) for line in lines)
    if not involved and not (entries and uses_headings):  # a moved block would leave a bullet headless
        return move_block(lines, start, outside)
    if start in outside:
        raise ShipmillError(f"the '{UNRELEASED}' heading itself is new since {base}; move the entries by hand")
    if stray:
        raise ShipmillError(f"added lines outside Unreleased that are not whole entries ({stray}); move them by hand")
    headless = [n for n, heading, _ in entries if heading is None]
    if headless:
        raise ShipmillError(
            f"added entries outside Unreleased with no ### heading above them ({headless}); move them by hand"
        )
    categories: dict[str, list[str]] = {}
    for _, heading, body in entries:
        assert heading is not None
        categories.setdefault(heading, []).extend(body)
    dropped = set(outside)
    rest = [line for n, line in enumerate(lines, 1) if n not in dropped]
    for name, body in categories.items():
        insert_entries(rest, name, [line if line.endswith("\n") else line + "\n" for line in body])
    counts = ", ".join(f"{name} ({sum(1 for _, h, _ in entries if h == name)})" for name in categories)
    said = f"moved {len(entries)} entr{'y' if len(entries) == 1 else 'ies'} under Unreleased: {counts}"
    return Edit("".join(rest), said)


def misplaced_entries(
    lines: list[str], outside: list[int]
) -> tuple[list[tuple[int, str | None, list[str]]], bool, list[int]]:
    """The entries made of added lines outside Unreleased, as (line, the ### heading they sat
    under or None, their lines), whether any added line sits under a ### heading, and the added lines
    that belong to no added entry (text, a continuation of a released entry, a ## heading).

    An added entry right under a ## heading takes the nearest ### heading above it. That is the
    shape a union leaves when git moved the PR's heading line, identical to the other side's, out of
    the conflict block: the heading stays above the other side's lines, which end in a ## heading,
    and the PR's entry follows with no heading of its own (#82)"""
    added = set(outside)
    entries: list[tuple[int, str | None, list[str]]] = []
    stray: list[int] = []
    involved = False
    heading: str | None = None
    above: str | None = None  # the nearest ### heading, across ## headings
    current: list[str] | None = None
    blanks: list[str] = []
    for n, line in enumerate(lines, 1):
        new = n in added
        if line.startswith(CATEGORY):
            heading, current, blanks = line[len(CATEGORY) :].strip(), None, []
            above = heading
        elif line.startswith("#"):
            heading, current, blanks = None, None, []
            if new:
                stray.append(n)
        elif line.startswith(BULLET):
            current, blanks = ([line], []) if new else (None, [])
            if current is not None:
                entries.append((n, heading if heading is not None else above, current))
        elif not line.strip():
            if new and current is not None:
                blanks.append(line)
        elif line[0].isspace() and current is not None:
            if new:
                current.extend(blanks)
                current.append(line)
                blanks = []
            else:
                stray.append(n)  # a released line continues an added entry
                current = None
        else:
            if new:
                stray.append(n)
            current, blanks = None, []
        involved = involved or (new and (heading is not None or above is not None))
    return entries, involved, stray


def insert_entries(lines: list[str], name: str, body: list[str]) -> None:
    """Append body under '### name' in Unreleased, creating the heading in Keep a Changelog order"""
    start, end = unreleased_range(lines)
    top, bottom = start - 1, end - 1  # 0-based: the Unreleased heading, the next ## heading (or EOF)
    found = [(i, lines[i][len(CATEGORY) :].strip()) for i in range(top + 1, bottom) if lines[i].startswith(CATEGORY)]

    def last_text(lo: int, hi: int) -> int:
        return next(i for i in range(hi - 1, lo - 1, -1) if lines[i].strip())

    def place(at: int, block: list[str]) -> None:
        if at < len(lines) and lines[at].strip():
            block = block + ["\n"]
        lines[at:at] = block

    existing = [k for k, (_, heading) in enumerate(found) if heading == name]
    if existing:
        k = existing[0]
        stop = found[k + 1][0] if k + 1 < len(found) else bottom
        last = last_text(found[k][0], stop)
        place(last + 1, (["\n"] if last == found[k][0] else []) + body)
        return
    rank = ORDER.index(name) if name in ORDER else len(ORDER)
    later = [i for i, heading in found if (ORDER.index(heading) if heading in ORDER else len(ORDER)) > rank]
    if later:
        place(later[0], [f"{CATEGORY}{name}\n", "\n", *body])
    else:
        place(last_text(top, bottom) + 1, ["\n", f"{CATEGORY}{name}\n", "\n", *body])


def move_block(lines: list[str], start: int, outside: list[int]) -> Edit:
    """No ### heading involved: move the added lines as one block to the top of Unreleased"""
    if outside != list(range(outside[0], outside[-1] + 1)):
        raise ShipmillError(f"added lines outside Unreleased are not one block ({outside}); move them by hand")
    block = lines[outside[0] - 1 : outside[-1]]
    rest = lines[: outside[0] - 1] + lines[outside[-1] :]
    while block and not block[0].strip():
        block.pop(0)
    while block and not block[-1].strip():
        block.pop()
    heading = start - 1  # 0-based; the moved lines were below it, so it has not shifted
    if heading + 1 < len(rest) and not rest[heading + 1].strip():
        insert_at, block_lines = heading + 2, block + ["\n"]  # after the heading's blank line
    else:
        insert_at, block_lines = heading + 1, ["\n"] + block + ["\n"]
    said = f"moved {len(block)} line(s) under Unreleased"
    return Edit("".join(rest[:insert_at] + block_lines + rest[insert_at:]), said)


def is_heading(line: str) -> bool:
    return line.startswith("#")


def union(lines: list[str]) -> Edit | None:
    """The file with each conflict block resolved by keeping both sides, ours first; None without a block"""
    out: list[str] = []
    blocks = 0
    i = 0
    while i < len(lines):
        if not lines[i].startswith("<<<<<<< "):
            # a bare ======= outside a block is a Markdown heading underline, not a marker
            if lines[i].startswith((">>>>>>> ", "||||||| ")):
                raise ShipmillError(f"stray conflict marker at line {i + 1}")
            out.append(lines[i])
            i += 1
            continue
        ours: list[str] = []
        theirs: list[str] = []
        section = ours
        j = i + 1
        while j < len(lines) and not lines[j].startswith(">>>>>>> "):
            if lines[j].startswith("<<<<<<< "):
                raise ShipmillError(f"nested conflict marker at line {j + 1}")
            if lines[j].startswith("||||||| "):
                section = []  # diff3 base: dropped
            elif lines[j].rstrip() == "=======":
                section = theirs
            else:
                section.append(lines[j])
            j += 1
        if j == len(lines):
            raise ShipmillError(f"unterminated conflict block starting at line {i + 1}")
        out.extend(ours)
        if (
            ours
            and theirs
            and ours[-1].strip()
            and theirs[0].strip()
            and (is_heading(ours[-1]) or is_heading(theirs[0]))
        ):
            out.append("\n")  # "## [0.5.2]" then "### Added" would read as one section
        out.extend(theirs)
        blocks += 1
        i = j + 1
    if not blocks:
        return None
    return Edit("".join(out), f"resolved {blocks} block(s) by keeping both sides")
