"""The `## Plan` section of a pull request's body (D-34, spec 024), read by one module (spec 169
section 5) with the merge gate's rule: headings and fences as CommonMark writes them, a section up
to the next level-one or level-two heading, and a body with two plans has none.

It takes any text, an outsider's included, and never raises. What a field's value must hold, such
as the goal ids of `Serves:`, is its reader's rule"""

import re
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


def plans(body: str) -> tuple[PlanSection, ...]:
    """Every `## Plan` section of the body, in order, none quoted in a fence: for a reader that says
    why there is no one plan. A fence closes on a line of its own, of its character, at least as long
    and with no text after it; a line of backticks around text (```` ```x``` ````) opens none; an
    unclosed fence runs to the body's end"""
    found: list[list[str]] = []
    current: list[str] | None = None
    fence: str | None = None
    for line in body.splitlines():
        mark = _FENCE.fullmatch(line)
        if fence is not None:
            if mark is not None and mark["fence"].startswith(fence) and not mark["info"].strip():
                fence = None
        elif mark is not None and not (mark["fence"][0] == "`" and "`" in mark["info"]):
            fence = mark["fence"]
        else:
            heading = _HEADING.fullmatch(line)
            if heading is not None and len(heading["hashes"]) <= 2:
                current = [] if len(heading["hashes"]) == 2 and _title(heading["title"] or "") == _TITLE else None
                if current is not None:
                    found.append(current)
                continue
        if current is not None:
            current.append(line)
    return tuple(PlanSection(tuple(lines)) for lines in found)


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
