"""Whether a pull request's change to a spec is the one the maintainer approved (D-81): both heads' own
changes to it compared section by section, each against its merge-base, past what is only format, a
criterion id the base forced to move (S-122-11), and the sections filled in after the approval"""

import difflib
import re
from collections.abc import Mapping
from dataclasses import dataclass

from shipmill.domain.gate.decision_log import CITED
from shipmill.domain.gate.spec_text import CRITERION

SECTIONS = (
    "Problem",
    "Behaviour",
    "Acceptance criteria",
    "Out of scope",
    "Decisions relied on",
    "Issues",
    "Verification",
)
FILLED_AFTER_APPROVAL = frozenset({"Issues", "Verification"})
"""The sections an approved spec is given after its approval, by its split and by its last build, so a
change to them asks nothing (#1311, #2967, D-233), but for what outline() finds there"""
PREAMBLE = "(title)"  # the lines before the first section
OUTLINE = "(headings and criteria)"  # what outline() finds, compared as a section of its own
_STATUS = re.compile(r"^status:")
_LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]")
_TABLE_ROW = re.compile(r"^[ \t]*\|")  # a Markdown table's row, its header and delimiter rows too (#3617)
_FENCE = re.compile(r"^[ \t]*(```|~~~)")
_ANY_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")  # under a line of text, it makes that line a heading
_ANY_CRITERION = re.compile(r"^[ \t]*[-*+] S-\d{3,}-(\d+):")
TEMPLATE = """\
# S-NNN: <title>

status: draft

## Problem

Who needs this and what goes wrong without it, in a few sentences. Link the issue it came
from.

## Behaviour

What the feature does, as users and other tools see it: commands, flags, outputs, files,
defaults, and errors. Name every path or area it touches in backticks, such as
`src/pkg/cli.py` or `CLI flags`, so `specs.py find` lists this spec for a change there.

## Acceptance criteria

Each criterion is one checkable statement with its own id, numbered from 1. A test that
proves one names the id.

- S-NNN-1: <a statement a test can check, e.g. "tool run exits 2 when the config is missing">

## Out of scope

- <what this spec deliberately leaves out, and where it went>

## Decisions relied on

- none

## Issues

The build issues, filled in once they are filed: one `- owner/repo#N: S-NNN-1, S-NNN-2` per
line, naming the criteria that issue delivers. Each criterion belongs to exactly one.

## Verification

Filled in when the spec reaches `built`: one line per criterion id, saying how it was
checked against the default branch (beyond its tests) and the result.
"""


def blocks(text: str) -> dict[str, list[str]]:
    """Each section's paragraphs, list items and table rows, whitespace folded so that a
    rewrapped one reads the same, under PREAMBLE before the first section; the status line is
    left out. A table row is a line that starts with `|` after its indent, header and delimiter
    rows too, and is a block of its own, so a row added beside another leaves that one the same
    (#3617). A block keeps its first line's indent, so a list item moved in or out of a nested
    list differs, and a fenced code block's lines are kept as they are, indent and all"""
    found: dict[str, list[str]] = {PREAMBLE: []}
    current = PREAMBLE
    block: list[str] = []
    fence = ""

    def close() -> None:
        if block:
            first = block[0].expandtabs(4)
            indent = first[: len(first) - len(first.lstrip())]
            found[current].append(indent + " ".join(" ".join(block).split()))
        block.clear()

    for line in text.splitlines():
        opened = _FENCE.match(line)
        if fence:
            if line.strip():
                found[current].append(line.rstrip())
            if opened and opened.group(1) == fence:
                fence = ""
        elif opened:
            close()
            fence = opened.group(1)
            found[current].append(line.rstrip())
        elif line.startswith("## "):
            close()
            current = line[3:].strip()
            found.setdefault(current, [])
        elif not line.strip() or (current == PREAMBLE and _STATUS.match(line)):
            close()
        elif _TABLE_ROW.match(line):
            close()
            block.append(line)
            close()
        else:
            if _LIST_ITEM.match(line):
                close()
            block.append(line)
    close()
    return found


def outline(text: str, spec_id: str, bodies: Mapping[str, list[str]]) -> list[str]:
    """What a comparison that leaves Issues and Verification out must still see (D-233). Only the two that
    end the spec are left out, once each and in this order, and of them this gives a heading of any level,
    and a criterion's line, which under Verification is one whose id the spec's criteria lack, since a
    result is written the same way. Any other text from the first of the two on is given whole, and
    before it each section's heading, but for a template section with nothing in bodies, which counts
    as absent (D-81).
    It reads no code fence: a line misread as one would hide what follows it, and nothing else compares
    that text, so a heading quoted in a code block there asks too"""
    parts: list[tuple[str, list[str]]] = [(PREAMBLE, [])]
    for line in text.splitlines():
        if line.startswith("## "):
            parts.append((line[3:].strip(), []))
        else:
            parts[-1][1].append(line)
    end = len(parts)
    for name in ("Verification", "Issues"):
        if parts[end - 1][0] == name:
            end -= 1
    first = next((at for at, (name, _) in enumerate(parts[:end]) if name in FILLED_AFTER_APPROVAL), end)
    found = [f"## {name}" for name, _ in parts[1:first] if name not in SECTIONS or bodies.get(name)]
    for name, lines in parts[first:end]:
        found += [f"## {name}", *(" ".join(line.split()) for line in lines if line.strip())]
    known = criteria_in(text, spec_id)
    for name, lines in parts[end:]:
        above = ""
        for line in lines:
            criterion = _ANY_CRITERION.match(line)
            if _ANY_HEADING.match(line):
                found.append(f"{name}: {line.strip()}")
            elif above and _UNDERLINE.match(line):
                found.append(f"{name}: {above}")
            elif criterion and not (name == "Verification" and int(criterion.group(1)) in known):
                found.append(f"{name}: {line.strip()}")
            above = line.strip()
    return found


def format_free(text: str, placeholder: dict[str, list[str]], spec_id: str) -> dict[str, list[str]]:
    """The spec's blocks past what is only format: a section empty or holding exactly the
    template's placeholder counts as absent, and Decisions relied on as the D-n ids it names; its
    outline is a section of its own"""
    found = blocks(text)
    for section, body in found.items():
        if section == "Decisions relied on":
            found[section] = [f"D-{n}" for n in sorted({int(n) for n in CITED.findall(" ".join(body))})]
        elif body == placeholder.get(section, []):
            found[section] = []
    return {**found, OUTLINE: outline(text, spec_id, found)}


def criteria_in(text: str, spec_id: str) -> dict[int, str]:
    """The spec's criteria, k to the text after `S-NNN-k`, for its own id: none under Issues or
    Verification, which gives a result in a criterion's shape"""
    found: dict[int, str] = {}
    current = PREAMBLE
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
        m = CRITERION.match(line) if current not in FILLED_AFTER_APPROVAL else None
        if m is not None and f"S-{m.group(1)}" == spec_id:
            found[int(m.group(2))] = m.group(3).strip()
    return found


def forced_renumbering(spec_id: str, answered_base: str, answered: str, head_base: str, head: str) -> dict[int, int]:
    """S-122-11, D-140: each criterion id the pull request's change adds at the answered head,
    k, that the judged head's merge-base holds with other text, to the id the judged head adds
    the same text under instead, a k' its merge-base hasn't: a renumbering the base forced. A
    text one of a kind on both sides only.
    D-265 (#3963): once the base forced one, each other criterion the same change adds that moved
    with it counts too, to the k' its merge-base hasn't, when its text is one of a kind among the
    spec's criteria at both heads"""
    before, then = criteria_in(answered_base, spec_id), criteria_in(answered, spec_id)
    base_now, now = criteria_in(head_base, spec_id), criteria_in(head, spec_id)
    added_then = {k: t for k, t in then.items() if k not in before}
    added_now = {k: t for k, t in now.items() if k not in base_now}
    moved = {}
    for k, text in added_then.items():
        if k not in base_now or base_now[k] == text:
            continue  # the base didn't take k, or took it with this very text: nothing forced
        same_then = [n for n, t in added_then.items() if t == text]
        later = [n for n, t in added_now.items() if t == text]
        if len(same_then) == len(later) == 1 and later[0] != k:
            moved[k] = later[0]
    if not moved:
        return moved
    for k, text in added_then.items():
        if k in moved or k in base_now:
            continue  # forced already, or the base holds k: not a sibling carried along
        same_then = [n for n, t in then.items() if t == text]
        later = [n for n, t in now.items() if t == text]
        if len(same_then) == len(later) == 1 and later[0] != k and later[0] in added_now:
            moved[k] = later[0]
    return moved


def change(before: list[str], after: list[str]) -> tuple[list[str], list[str]]:
    """The blocks a patch from before to after removes, and the ones it adds"""
    removed: list[str] = []
    added: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes():
        if tag != "equal":
            removed += before[i1:i2]
            added += after[j1:j2]
    return removed, added


def minus(items: list[str], taken: list[str]) -> list[str]:
    """items without taken, each taken once, in items' order"""
    left = list(taken)
    kept = []
    for item in items:
        if item in left:
            left.remove(item)
        else:
            kept.append(item)
    return kept


def landed_in_part(
    answered_text: str,
    head_text: str,
    then: tuple[dict[str, list[str]], dict[str, list[str]]],
    now: tuple[dict[str, list[str]], dict[str, list[str]]],
) -> bool:
    """Whether the spec reads byte for byte the same at both heads and an earlier pull request
    landed part of the answered change on main (#3088, D-209): section by section, both the head's
    own change (now, its merge-base to it) and main's change between the merge-bases (then's base
    to now's) remove and add only blocks the answered change (then) removes and adds, so what
    lands is the text the answer approved and main's own change is part of it. A head that undoes
    a change of main's, such as a line main moved to another section, is no part of it"""
    if answered_text != head_text:
        return False
    for section in {*then[0], *then[1], *now[0], *now[1]}:
        removed_then, added_then = change(then[0].get(section, []), then[1].get(section, []))
        for before, after in ((now[0], now[1]), (then[0], now[0])):
            removed, added = change(before.get(section, []), after.get(section, []))
            if minus(removed, removed_then) or minus(added, added_then):
                return False
    return True


@dataclass(frozen=True, slots=True)
class SpecTexts:
    """A spec's text at the answered head and at the judged one, and at the merge-base of each, "" where
    a merge-base hasn't the file"""

    answered_base: str
    answered: str
    head_base: str
    head: str


@dataclass(frozen=True, slots=True)
class SpecComparison:
    """What the two heads' own changes to a spec differ in: the lines of each section that does, `- ` at
    the answer and `+ ` now, and whether main landed the rest of the answered change (D-209)"""

    differences: Mapping[str, tuple[str, ...]]
    landed: bool = False

    @property
    def same(self) -> bool:
        return self.landed or not self.differences


def compared(number: int, texts: SpecTexts, template: str) -> SpecComparison:
    """The comparison for spec S-<number>. template is the default branch's, never the pull request's
    own: its head could make any section's text the placeholder and so drop it"""
    spec_id = f"S-{number:03d}"
    placeholder = blocks(template.replace("S-NNN", spec_id))
    answered = texts.answered
    # S-122-11: a criterion the base forced to another id reads as format
    forced = forced_renumbering(spec_id, texts.answered_base, texts.answered, texts.head_base, texts.head)
    if forced:
        own = re.compile(rf"(?<![\w-]){spec_id}-(\d+)(?!\d)")
        answered = own.sub(lambda m: f"{spec_id}-{forced.get(int(m.group(1)), int(m.group(1)))}", answered)
    then = (format_free(texts.answered_base, placeholder, spec_id), format_free(answered, placeholder, spec_id))
    now = (format_free(texts.head_base, placeholder, spec_id), format_free(texts.head, placeholder, spec_id))
    names = [s for s in (PREAMBLE, *SECTIONS) if any(s in side for side in (*then, *now))]
    names += sorted({s for side in (*then, *now) for s in side} - set(names))
    differences: dict[str, tuple[str, ...]] = {}
    for section in names:
        if section in FILLED_AFTER_APPROVAL:
            continue
        removed_then, added_then = change(then[0].get(section, []), then[1].get(section, []))
        removed_now, added_now = change(now[0].get(section, []), now[1].get(section, []))
        if (removed_then, added_then) == (removed_now, added_now):
            continue
        gone = minus(added_then, added_now) + minus(removed_now, removed_then)
        new = minus(added_now, added_then) + minus(removed_then, removed_now)
        lines = [f"  - {block}" for block in gone] + [f"  + {block}" for block in new]
        differences[section] = tuple(lines) or ("  the same lines, in another order",)
    return SpecComparison(differences, bool(differences) and landed_in_part(texts.answered, texts.head, then, now))
