"""The `## Plan` section of a pull request's body (D-34, spec 024), read by one module (spec 169
section 5) with the merge gate's rule: headings and fences as CommonMark writes them, a section up
to the next level-one or level-two heading, and a body with two plans has none. `sections` is that
split alone, which a goal's plan is read by too (`domain.items.goal_plan`).

It takes any text, an outsider's included, and never raises. What a field's value must hold, such
as the goal ids of `Serves:`, is its reader's rule"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

_HEADING = re.compile(r" {0,3}(?P<hashes>#{1,6})(?P<title>[ \t].*)?")
_FENCE = re.compile(r" {0,3}(?P<fence>`{3,}|~{3,})(?P<info>.*)")
_TITLE = "Plan"


class PlanField(StrEnum):
    """A plan's lines by their label"""

    SERVES = "Serves"
    FILES = "Files"
    ORDER = "Order"
    PROOF = "Proof"
    KIND = "Kind"  # spec 076
    TESTS_CHANGED = "Tests changed"  # spec 076


@dataclass(frozen=True, slots=True)
class PlanSection:
    """The lines under one `## Plan` heading, those of a fenced block in it included"""

    lines: tuple[str, ...]

    def values(self, field: PlanField) -> tuple[str, ...]:
        """The text after the field's label on each line that starts with it, after a list bullet
        (`-` or `*`) or none, in order; an empty one is kept, so a reader tells it from no line"""
        label = f"{field}:"
        return tuple(
            text.removeprefix(label).strip() for line in self.lines if (text := _unbulleted(line)).startswith(label)
        )


@dataclass(frozen=True, slots=True)
class Section:
    """What stands under one level-one or level-two heading of a text: the heading's line, its level
    and its title, and the numbered lines under it, those of a fenced block included. The lines
    before the first heading are line 0, level 0 and no title"""

    line: int
    level: int
    title: str | None
    lines: tuple[tuple[int, str], ...]


def sections(text: str) -> tuple[Section, ...]:
    """The text split at its level-one and level-two headings, in order, none read in a fence. A
    fence closes on a line of its own, of its character, at least as long and with no text after it;
    a line of backticks around text (```` ```x``` ````) opens none; an unclosed fence runs to the
    text's end"""
    lines: list[tuple[int, str]] = []
    found: list[tuple[int, int, str | None, list[tuple[int, str]]]] = [(0, 0, None, lines)]
    for number, line, fenced in _read(text):
        heading = None if fenced else _HEADING.fullmatch(line)
        if heading is not None and len(heading["hashes"]) <= 2:
            lines = []
            found.append((number, len(heading["hashes"]), _title(heading["title"] or ""), lines))
            continue
        lines.append((number, line))
    return tuple(Section(at, level, title, tuple(under)) for at, level, title, under in found)


def unfenced(text: str) -> tuple[str, ...]:
    """The text's lines outside a fence, by the fence rule of `sections`"""
    return tuple(line for _, line, fenced in _read(text) if not fenced)


def _read(text: str) -> Iterator[tuple[int, str, bool]]:
    """Each line with its number, and whether it stands in a fence, the fence's own two lines included"""
    fence: str | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        mark = _FENCE.fullmatch(line)
        if fence is not None:
            yield number, line, True
            if mark is not None and mark["fence"].startswith(fence) and not mark["info"].strip():
                fence = None
            continue
        if mark is not None and not (mark["fence"][0] == "`" and "`" in mark["info"]):
            fence = mark["fence"]
        yield number, line, fence is not None


def plans(body: str) -> tuple[PlanSection, ...]:
    """Every `## Plan` section of the body, in order, none quoted in a fence: for a reader that says
    why there is no one plan"""
    return tuple(
        PlanSection(tuple(line for _, line in section.lines))
        for section in sections(body)
        if section.level == 2 and section.title == _TITLE
    )


def plan(body: str) -> PlanSection | None:
    """The body's one `## Plan` section; None for a body with none, or with two"""
    found = plans(body)
    return found[0] if len(found) == 1 else None


def _title(written: str) -> str:
    """A heading's text without its closing `#`s, which follow a space or a tab. Read with no
    pattern: one that does it all takes time in the cube of a line's spaces"""
    text = written.strip(" \t")
    opening = text.rstrip("#")
    return (opening if opening[-1:] in (" ", "\t") else text).strip()


def _unbulleted(line: str) -> str:
    text = line.lstrip()
    return text[1:].lstrip() if text[:1] in ("-", "*") and text[1:2].isspace() else text
