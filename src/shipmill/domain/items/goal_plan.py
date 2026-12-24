"""A goal's plan (spec 028): the body of its plan issue, read by this module alone (S-169-27). It is
no pull request's `## Plan` section, which `domain.items.plan_section` reads. Its grammar, in the words of
product-intake's references/plan.md:

- The body opens with the plan pair `marker render plan goal=G-<n> rev=<k> work=W-1,...` prints (spec
  160), then holds the level-two headings Goal, Work, Order, Milestone and Notes in this order; Notes
  may be absent
- Work holds at least one item and only items `- W-<n> <feature|fix|existing>: <text>`, numbered from
  W-1 in order, the ids the pair's `work` names; an `existing` item's text is one issue reference, and
  any item may end with `(after W-<k>[, W-<j>])`, naming items before it
- Milestone holds one line: `none`, or a milestone's title
- Goal holds the lines its goal's kind needs (spec 105), each once, after any `Trigger:` line, and
  after the last of them at most one `Follows: #<n>`, the plan this one follows (spec 097)

`read` takes the direction's goals with their kinds as an argument, since the direction is
`policy.direction`'s. It takes any text and never raises: each broken rule is a `Problem`"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import HOME_REF, PLAN_AFTER, PLAN_AFTER_LIKE, PLAN_FOLLOWS, PLAN_ITEM, REF
from shipmill.domain.items.goal import HORIZON_FORM, GoalKind, Horizon
from shipmill.domain.items.plan_section import Section, sections
from shipmill.domain.marks import plan_marks
from shipmill.domain.marks.agent_marker import marked, stripped

type Goals = Mapping[str, GoalKind | None]
"""The direction's goals by their ids, each with its kind, None for one written before spec 105"""

type Lines = Sequence[tuple[int, str]]
"""Lines of the body, each with its number from 1"""


class Heading(StrEnum):
    """A plan's level-two headings, in their order"""

    GOAL = "Goal"
    WORK = "Work"
    ORDER = "Order"
    MILESTONE = "Milestone"
    NOTES = "Notes"


OPTIONAL = frozenset({Heading.NOTES})
_ORDER = ", ".join(Heading)

PAIR_FORM = "marker render plan goal=G-<n> rev=<k> work=W-1,..."
ITEM_FORM = "- W-<n> <feature|fix|existing>: <text>"
FOLLOWS_FORM = "Follows: #<n>"
_TRIGGER = "Trigger:"
_FOLLOWS = "Follows:"


class WorkKind(StrEnum):
    """What a Work item is: a feature or a fix the accepted plan files, or an issue that exists"""

    FEATURE = "feature"
    FIX = "fix"
    EXISTING = "existing"


class GoalLine(StrEnum):
    """A line of the Goal section that the goal's kind asks for (spec 105), by its label"""

    CHECK = "Check"
    BY = "By"
    THRESHOLD = "Threshold"
    SOURCE = "Source"
    MEASURE = "Measure"

    @property
    def form(self) -> str:
        return f"{self}: {_VALUES[self]}"

    @staticmethod
    def of(line: str) -> GoalLine | None:
        """The label the line starts with; None for any other line"""
        return next((label for label in GoalLine if line.strip().startswith(f"{label}:")), None)


_VALUES = {
    GoalLine.CHECK: "<check>",
    GoalLine.BY: "<horizon>",
    GoalLine.THRESHOLD: "<threshold>",
    GoalLine.SOURCE: "<source>",
    GoalLine.MEASURE: "<the measure line, or none>",
}
NEEDED: Mapping[GoalKind | None, tuple[GoalLine, ...]] = {
    GoalKind.GOAL: (GoalLine.CHECK, GoalLine.BY),
    GoalKind.MEASURE: (GoalLine.THRESHOLD, GoalLine.SOURCE, GoalLine.MEASURE),
    None: (GoalLine.MEASURE,),
}
"""The Goal section's lines for each kind of goal, in their order"""
_KIND_NAMES = {GoalKind.GOAL: "a goal", GoalKind.MEASURE: "a measure", None: "a goal of no kind"}


@dataclass(frozen=True, slots=True)
class PlanItem:
    """A Work item: its id W-<n>, its text without its `(after ...)`, the items it comes after, and
    its line in the body"""

    id: str
    kind: WorkKind
    text: str
    after: tuple[str, ...]
    line: int


@dataclass(frozen=True, slots=True)
class GoalPlan:
    """A well-formed plan: its goal and revision, its items, its milestone (None for `none`), and the
    plan it follows (None without a `Follows:` line)"""

    goal: str
    rev: int
    items: tuple[PlanItem, ...]
    milestone: str | None
    follows: int | None = None


@dataclass(frozen=True, slots=True)
class Problem:
    """A rule the body breaks, and the line that breaks it"""

    line: int
    rule: str


def read(body: str, goals: Goals | None = None) -> tuple[GoalPlan | None, tuple[Problem, ...]]:
    """The plan a body holds, None when it breaks a rule, and every break in the order of its lines.
    With goals, the direction's, the plan's goal is one of them and its Goal section holds the lines
    that goal's kind needs. Without, neither is checked, and `Follows:` comes after the last line of
    the kind the section's lines show. The agent pair a posted body ends with is no line of the plan"""
    return _Parser(stripped(body), goals).plan()


class _Parser:
    def __init__(self, body: str, goals: Goals | None) -> None:
        self.body = body
        self.goals = goals
        self.lines = body.splitlines()
        self.problems: list[Problem] = []

    def fail(self, line: int, rule: str) -> None:
        self.problems.append(Problem(line, rule))

    def plan(self) -> tuple[GoalPlan | None, tuple[Problem, ...]]:
        marker = plan_marks.plan(marked(self.body))
        if marker is None:
            self.fail(1, f"the body opens with the plan pair, the pair `{PAIR_FORM}` prints")
        elif self.goals is not None and marker.goal not in self.goals:
            self.fail(2, f"the plan pair names {marker.goal}, which docs/product.md doesn't list as a goal")
        before, *headed = sections(self.body)
        self._before(before)
        found = self._headings(headed)
        items = self._work(found.get(Heading.WORK))
        milestone = self._milestone(found.get(Heading.MILESTONE))
        goal_lines = found.get(Heading.GOAL)
        if goal_lines is not None and self.goals is not None and marker is not None and marker.goal in self.goals:
            kind = self.goals[marker.goal]
            self._goal(marker.goal, kind, goal_lines)
        else:
            kind = shown_kind(goal_lines or ())
        follows = self._follows(found, NEEDED[kind][-1])
        listed = tuple(item.id for item in items)
        if marker is not None and items and listed != marker.work:
            self.fail(
                2,
                f"the plan pair's work names {', '.join(marker.work)}, and the Work section lists {', '.join(listed)}",
            )
        if marker is None or self.problems:
            return None, tuple(sorted(self.problems, key=lambda problem: problem.line))
        return GoalPlan(marker.goal, marker.rev, items, milestone, follows), ()

    def _before(self, before: Section) -> None:
        """Nothing but the pair's two lines, past any blank ones, comes before the first heading"""
        blank = next((number for number, line in enumerate(self.lines, 1) if line.strip()), 1) - 1
        stray = next((number for number, line in before.lines if number > blank + 2 and line.strip()), None)
        if stray is not None:
            self.fail(stray, "nothing but the plan pair comes before `## Goal`")

    def _headings(self, headed: Sequence[Section]) -> dict[Heading, Lines]:
        """Each heading's lines; an unknown, second, misplaced or missing heading is a problem"""
        order = list(Heading)
        found: dict[Heading, Lines] = {}
        missing: set[Heading] = set()  # reported where a later heading came instead
        expected = 0  # the earliest place in the order the next heading may take
        for section in headed:
            shown = f"`{'#' * section.level} {section.title}`"
            heading = next((h for h in order if section.level == 2 and h == section.title), None)
            if heading is None:
                self.fail(section.line, f"{shown} is not a plan heading: {_ORDER}, as `## ` headings")
                continue
            if heading in found:
                self.fail(section.line, f"a second {shown}; the plan holds one")
                continue
            place = order.index(heading)
            if place < expected:
                self.fail(section.line, f"{shown} is out of order; the headings are {_ORDER}, in this order")
            else:
                for skipped in order[expected:place]:
                    if skipped not in OPTIONAL:
                        self.fail(section.line, f"no `## {skipped}` before {shown}")
                        missing.add(skipped)
                expected = place + 1
            found[heading] = section.lines
        for heading in order:
            if heading not in found and heading not in OPTIONAL and heading not in missing:
                self.fail(len(self.lines), f"no `## {heading}` section")
        return found

    def _goal(self, goal: str, kind: GoalKind | None, body: Lines) -> None:
        """The Goal section's lines for its goal's kind (spec 105): each line the kind needs, once,
        in order, after any `Trigger:` line; a line of another kind is a problem"""
        needed = NEEDED[kind]
        *first, last = [f"`{label}:`" for label in needed]
        listed = f"{', '.join(first)} and {last}" if first else last
        holds = f"{goal} is {_KIND_NAMES[kind]}, whose Goal section holds {listed}"
        seen: set[GoalLine] = set()
        triggered = not any(line.strip().startswith(_TRIGGER) for _, line in body)
        for number, line in body:
            text = line.strip()
            triggered = triggered or text.startswith(_TRIGGER)
            label = GoalLine.of(text)
            if label is None:
                continue
            if label not in needed:
                self.fail(number, f"a `{label}:` line is not for this plan: {holds}")
                continue
            if label in seen:
                self.fail(number, f"a second `{label}:` line; the Goal section holds one")
                continue
            seen.add(label)
            self._value(number, label, text.removeprefix(f"{label}:"))
            if not triggered:
                self.fail(number, f"`{label}:` comes after the Goal section's `{_TRIGGER}` line")
            later = next((other for other in needed[needed.index(label) + 1 :] if other in seen), None)
            if later is not None:
                self.fail(number, f"`{label}:` comes before `{later}:`; {holds}, in this order")
        for label in needed:
            if label not in seen:
                self.fail(body[-1][0] if body else 0, f"the Goal section has no `{label.form}` line: {holds}")

    def _value(self, number: int, label: GoalLine, value: str) -> None:
        if not value.startswith(" ") or not value.strip():
            self.fail(number, f"a {label} line is `{label.form}`")
        elif label is GoalLine.BY:
            try:
                Horizon.parse(value.strip())
            except ShipmillError:
                self.fail(number, f"a By line's horizon is {HORIZON_FORM}; got `{value.strip()}`")

    def _follows(self, found: Mapping[Heading, Lines], last: GoalLine) -> int | None:
        """The plan this one follows (spec 097): at most one `Follows: #<n>` line, in the Goal section
        after its `last` line; any other `Follows:` line, one outside Goal included, is a problem"""
        follows: int | None = None
        for heading, body in found.items():
            reached = False
            for number, line in body:
                text = line.strip()
                reached = reached or GoalLine.of(text) is last
                if not text.startswith(_FOLLOWS):
                    continue
                written = PLAN_FOLLOWS.fullmatch(text)
                if heading is not Heading.GOAL:
                    self.fail(number, f"a `{FOLLOWS_FORM}` line belongs in the Goal section, after `{last}:`")
                elif written is None:
                    self.fail(number, f"a Follows line is `{FOLLOWS_FORM}`, the plan this one follows")
                elif not reached:
                    self.fail(number, f"`{FOLLOWS_FORM}` comes after the Goal section's `{last}:` line")
                elif follows is not None:
                    self.fail(number, f"a second `{FOLLOWS_FORM}` line; the Goal section holds one at most")
                else:
                    follows = int(written["number"])
        return follows

    def _work(self, body: Lines | None) -> tuple[PlanItem, ...]:
        if body is None:
            return ()
        items: list[PlanItem] = []
        seen: set[str] = set()
        malformed = False
        for number, line in body:
            if not line.strip():
                continue
            written = PLAN_ITEM.fullmatch(line.rstrip())
            if written is None:
                self.fail(number, f"a Work line is an item `{ITEM_FORM}`")
                malformed = True
                continue
            ident = written["id"]
            if ident in seen:
                self.fail(number, f"{ident} is a duplicate item id; each id appears once")
                continue
            if ident != f"W-{len(items) + 1}":
                self.fail(number, f"{ident} is out of sequence; items are numbered W-1, W-2, ... in order")
            text, after = self._after(number, ident, written["text"], seen)
            seen.add(ident)
            kind = WorkKind(written["kind"])
            if not text.strip():
                self.fail(number, f"{ident} has no text before its `(after ...)`")
            elif kind is WorkKind.EXISTING and not _issue_ref(text):
                self.fail(number, f"{ident} is `existing`: its text is one issue reference, #N or owner/repo#N")
            items.append(PlanItem(ident, kind, text, after, number))
        if not items and not malformed:
            self.fail(body[0][0] if body else len(self.lines), "Work holds at least one item")
        return tuple(items)

    def _after(self, number: int, ident: str, text: str, before: set[str]) -> tuple[str, tuple[str, ...]]:
        """An item's text without its `(after ...)`, and the earlier items that names"""
        named = PLAN_AFTER.search(text)
        if named is None:
            if PLAN_AFTER_LIKE.search(text):
                self.fail(number, f"{ident}'s `(after ...)` names earlier items as `(after W-<k>[, W-<j>])`")
            return text, ()
        after = tuple(named["ids"].split(", "))
        for earlier in after:
            if earlier not in before:
                self.fail(number, f"{ident} comes after {earlier}, which isn't an item before it")
        return text[: named.start()].rstrip(" \t"), after

    def _milestone(self, body: Lines | None) -> str | None:
        if body is None:
            return None
        filled = [(number, line.strip()) for number, line in body if line.strip()]
        if len(filled) != 1:
            where = filled[1][0] if filled else (body[0][0] if body else len(self.lines))
            self.fail(where, f"Milestone holds one line, `none` or a milestone title, not {len(filled)}")
            return None
        return None if filled[0][1] == "none" else filled[0][1]


def _issue_ref(text: str) -> bool:
    """An `existing` item's text: one issue reference, #N or owner/repo#N, N in ASCII digits as
    `state intake`'s filing reads it"""
    written = REF.fullmatch(text) or HOME_REF.fullmatch(text)
    return written is not None and written["number"].isascii()


def shown_kind(body: Lines) -> GoalKind | None:
    """The kind a Goal section's lines show, where the direction isn't read: a goal with a `Check:` or
    `By:` line, a measure with a `Threshold:` or `Source:` line, else none"""
    labels = {GoalLine.of(line) for _, line in body}
    if labels & {GoalLine.CHECK, GoalLine.BY}:
        return GoalKind.GOAL
    return GoalKind.MEASURE if labels & {GoalLine.THRESHOLD, GoalLine.SOURCE} else None
