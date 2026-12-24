"""The work that served each goal of the direction in a week (spec 027): the issues a trusted
verdict or a spec names it for, the pull requests whose plan does, and the verdicts that turned a
request away for the direction's sake"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from shipmill.domain import grammar
from shipmill.domain.items.plan_section import PlanField, plan
from shipmill.domain.marks import verdicts
from shipmill.domain.measures.measured import Node, timestamp
from shipmill.domain.measures.retro_weeks import Week
from shipmill.domain.measures.thread_answers import trusted

QUALITY_BAR = "quality bar"
DIRECTION = "docs/product.md"

type SpecGoals = Mapping[int, frozenset[str]]
"""Each build issue a spec lists, with the goals the spec serves"""


def latest_verdict(comments: Sequence[Node], bots: frozenset[str]) -> Node | None:
    """The newest comment, of those oldest first, a verdict pair opens (spec 160) by a trusted author"""
    for comment in reversed(comments):
        if verdicts.is_verdict(comment["body"]) and trusted(comment, bots):
            return comment
    return None


def names(text: str) -> frozenset[str]:
    """The comma-separated names of a `Serves:` or `serves:` line"""
    return frozenset(part.strip() for part in text.split(",") if part.strip())


def verdict_serves(body: str) -> frozenset[str]:
    """The goal ids a verdict marker's `serves` names (spec 160); the quality bar is no goal it
    names, so only a pull request's plan serves it"""
    found = verdicts.read(body, verdicts.REPO)
    return frozenset() if found is None else frozenset(goal.goal for goal in found.serves)


def plan_serves(body: str | None) -> frozenset[str]:
    """What the body's one `## Plan` names in its one `Serves:` line; nothing without one. A
    quality-bar id, alone or in `quality bar (Q-4, Q-6)`, counts as the quality bar (#1016)"""
    section = plan(body or "")
    serves = () if section is None else section.values(PlanField.SERVES)
    if len(serves) != 1:
        return frozenset()
    named = names(grammar.QUALITY_IDS.sub(QUALITY_BAR, serves[0]))
    return frozenset(QUALITY_BAR if grammar.QUALITY_ID.fullmatch(name) else name for name in named)


def spec_goals(specs: Mapping[str, str], repo: str) -> SpecGoals:
    """Each build issue of the repo a spec lists under `## Issues`, with what its `serves:` line
    names; specs holds each file's text by its name, and a file no spec is named as counts for none"""
    found: dict[int, frozenset[str]] = {}
    for name in sorted(specs):
        if not grammar.SPEC_NAMED.match(name):
            continue
        serves: frozenset[str] = frozenset()
        section: str | None = None
        for line in specs[name].splitlines():
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            heading = grammar.SPEC_SERVES.match(line) if section is None else None
            if heading:
                serves = names(heading.group(1))
            item = grammar.SPEC_ISSUE.match(line) if section == "Issues" and serves else None
            if item and (item.group(1) is None or item.group(1).lower() == repo.lower()):
                number = int(item.group(2))
                found[number] = found.get(number, frozenset()) | serves
    return found


@dataclass(frozen=True, slots=True)
class Counts:
    issues: int
    pulls: int


@dataclass(slots=True)
class Served:
    """The work that served each goal id (and `quality bar`) in one week"""

    issues: dict[str, list[int]] = field(default_factory=dict)
    pulls: dict[str, list[int]] = field(default_factory=dict)

    def any(self, name: str) -> bool:
        return bool(self.issues.get(name) or self.pulls.get(name))

    def counts(self, name: str) -> Counts:
        return Counts(len(self.issues.get(name, [])), len(self.pulls.get(name, [])))


def served(
    issues: Sequence[Node], pulls: Sequence[Node], windows: Sequence[Week], specs: SpecGoals, bots: frozenset[str]
) -> list[Served]:
    """Per week, the issues closed as completed and the pull requests merged under each name
    they serve, numbers ascending"""
    found = [Served() for _ in windows]
    for issue in issues:
        if issue["state"] != "CLOSED" or issue["stateReason"] != "COMPLETED" or not issue["closedAt"]:
            continue
        closed = timestamp(issue["closedAt"])
        verdict = latest_verdict(issue["comments"]["nodes"], bots)
        serves = verdict_serves(verdict["body"]) if verdict else frozenset()
        for week, window in zip(found, windows, strict=True):
            if closed in window:
                for name in serves | specs.get(issue["number"], frozenset()):
                    week.issues.setdefault(name, []).append(issue["number"])
    for pull in pulls:
        merged = timestamp(pull["mergedAt"])
        for week, window in zip(found, windows, strict=True):
            if merged in window:
                for name in plan_serves(pull["body"]):
                    week.pulls.setdefault(name, []).append(pull["number"])
    for week in found:
        for numbers in (*week.issues.values(), *week.pulls.values()):
            numbers.sort()
    return found


@dataclass(frozen=True, slots=True)
class WontFix:
    """An issue declined for a non-goal"""

    number: int
    non_goal: str


@dataclass(frozen=True, slots=True)
class Turned:
    """A week's issues turned away for the direction's sake: postponed for no goal, declined for a
    non-goal, and the most-cited non-goal"""

    postponed: tuple[int, ...]
    wont_fix: tuple[WontFix, ...]
    top_non_goal: str | None


def off_direction(issues: Sequence[Node], window: Week, bots: frozenset[str]) -> Turned:
    """The issues whose latest trusted verdict, posted in the window, postponed them for no
    goal or declined them for a non-goal, and the most-cited non-goal (ties: the lowest id)"""
    postponed: list[int] = []
    wont_fix: list[WontFix] = []
    for issue in issues:
        verdict = latest_verdict(issue["comments"]["nodes"], bots)
        if verdict is None or timestamp(verdict["createdAt"]) not in window:
            continue
        read = verdicts.read(verdict["body"], verdicts.REPO)
        if read is None:
            continue
        if read.word == "postponed" and not read.serves and DIRECTION in read.revisit:
            postponed.append(issue["number"])
        elif read.word == "won't fix" and read.hits is not None:
            wont_fix.append(WontFix(issue["number"], read.hits))
    cited: dict[str, int] = {}
    for w in wont_fix:
        cited[w.non_goal] = cited.get(w.non_goal, 0) + 1
    top = min(cited, key=lambda n: (-cited[n], int(n[2:]))) if cited else None
    return Turned(tuple(sorted(postponed)), tuple(sorted(wont_fix, key=lambda w: w.number)), top)
