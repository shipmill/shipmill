"""`script retro gather`'s view: a line per measure, the pull requests refused and reworked, then each
report it was asked for, the goals', the decisions' and the review records'"""

from collections.abc import Iterable

from shipmill.commands.script_retro_gather import Gathered
from shipmill.domain.measures.decision_tally import DecisionsReport
from shipmill.domain.measures.goal_rows import GoalRow, GoalsReport, GrewMost, OffDirection, Status
from shipmill.domain.measures.goal_work import DIRECTION
from shipmill.domain.measures.measured import span
from shipmill.domain.measures.retro_weeks import PullWhy
from shipmill.domain.measures.review_tally import NO_DATA, ReviewsReport
from shipmill.views.base import View


def _numbered(numbers: Iterable[int]) -> str:
    return " ".join(f"#{n}" for n in numbers) or "none"


def _pulls(name: str, pulls: tuple[PullWhy, ...]) -> list[str]:
    return [f"{name}: {len(pulls) or 'none'}", *(f"  #{p.number} {p.title} ({p.why}) {p.url}" for p in pulls)]


def _grew(grew: GrewMost) -> str:
    """A missed lead time's `grew most:` line (spec 066)"""
    if grew.value is None or grew.previous is None:
        return "    grew most: no stage to compare"
    return f"    grew most: {grew.measure}, {grew.statistic} {span(grew.previous)} to {span(grew.value)}"


def _goal(g: GoalRow) -> list[str]:
    lines = [
        f"  {g.id}: {g.text}",
        f"    served: issues {_numbered(g.issues)}, pulls {_numbered(g.pulls)};"
        f" the week before {g.previous.issues} issues, {g.previous.pulls} pulls",
    ]
    if g.measure is None:
        lines.append(f"    measure: {g.status}")
    else:
        shown = "" if g.status is Status.NO_DATA else f" ({g.value_text})"
        lines.append(f"    measure {g.measure.text}: {g.status}{shown}, met {g.met_weeks} weeks in a row")
    if g.grew_most is not None:
        lines.append(_grew(g.grew_most))
    if g.stalled:
        lines.append(f"    stalled: nothing served it for {g.weeks_unserved} weeks")
    return lines


def _off_direction(off: OffDirection) -> str:
    wont = " ".join(f"#{w.number} ({w.non_goal})" for w in off.wont_fix) or "none"
    before = off.previous
    return (
        f"  Off direction: postponed for no goal {_numbered(off.postponed)}; won't fix {wont};"
        f" most cited {off.top_non_goal or 'none'}; the week before {before.postponed} postponed,"
        f" {before.wont_fix} won't fix, most cited {before.top_non_goal or 'none'}"
    )


def goals(found: GoalsReport) -> list[str]:
    if not found.direction:
        return [f"No direction ({DIRECTION}): no per-goal report"]
    lines = [f"Goals ({DIRECTION}):", *(line for g in found.goals for line in _goal(g))]
    if found.quality_bar is not None:
        bar = found.quality_bar
        lines.append(
            f"  Quality bar: issues {_numbered(bar.issues)}, pulls {_numbered(bar.pulls)};"
            f" the week before {bar.previous.issues} issues, {bar.previous.pulls} pulls"
        )
    if found.off_direction is not None:
        lines.append(_off_direction(found.off_direction))
    lines.append(f"  Unlinked agent pull requests: {len(found.unlinked) or 'none'}")
    return [*lines, *(f"    #{u.number} {u.title} {u.url}" for u in found.unlinked)]


def _rate(value: int | None) -> str:
    return "no answered question" if value is None else f"rate {value}%"


def decisions(found: DecisionsReport) -> list[str]:
    lines = [f"Decisions (veto window {found.veto_hours} h; questions over {found.windows} windows):"]
    lines += [
        f"  {z.zone} ({z.level}): decided {z.decided}, vetoes {z.vetoes},"
        f" asks {z.asks} ({z.recommended} recommended);"
        f" over the windows {z.asks_over_windows} asks ({z.recommended_over_windows} recommended),"
        f" {z.answered_over_windows} answered, {_rate(z.rate_over_windows)};"
        f" decided {z.decided_over_windows} over the windows: {z.vetoed_over_windows} vetoed,"
        f" {z.reverted_over_windows} reverted, {z.held_over_windows} held"
        for z in found.zones
    ]
    unzoned, every = found.unzoned, found.all
    listed = ", ".join(f"#{item.number}" for item in unzoned.items) or "none"
    lines += [
        f"  no zone line: asks {unzoned.asks} ({unzoned.answered} answered,"
        f" {unzoned.recommended} recommended): {listed}",
        f"  every question over the windows: asks {every.asks_over_windows}"
        f" ({every.answered_over_windows} answered, {every.recommended_over_windows} recommended),"
        f" {_rate(every.rate_over_windows)}",
        *(f"  a marker on #{u.number} names no zone id: {u.zone}" for u in found.unknown_zones),
        f"  Proposals: {len(found.proposals) or 'none'}",
        *(f"    {p.title} ({p.why})" for p in found.proposals),
    ]
    return lines


def reviews(found: ReviewsReport) -> list[str]:
    listed = ", ".join(f"#{n}" for n in found.unverified_pulls)
    wrong = found.first_reviewer_wrong
    return [
        f"Review records: {found.refused} refusals, {found.verified} verified, "
        f"{found.unverified} unverified{f' ({listed})' if listed else ''}; {found.overturned} overturned",
        f"  findings: {found.confirmed} confirmed, {found.rejected} rejected, {found.minor} minor; "
        f"first reviewer wrong: {wrong if wrong == NO_DATA else f'{wrong}%'}",
    ]


def lines(found: Gathered, _asked: tuple[str, ...]) -> list[str]:
    days = found.days
    text = [f"{found.repo}: the {days} days to {found.window.end:%Y-%m-%d %H:%M} UTC, against the {days} days before"]
    text += [f"  {c.measure:<22} {c.previous:<28} -> {c.current}" for c in found.metrics]
    text += _pulls("Refused", found.refused) + _pulls("Reworked", found.reworked)
    text += [] if found.goals is None else goals(found.goals)
    text += [] if found.decisions is None else decisions(found.decisions)
    text += [] if found.reviews is None else reviews(found.reviews)
    return text


SHOWN = ("repo", "days", "window", "metrics", "refused", "reworked", "goals", "decisions", "reviews")

VIEWS = (View(Gathered, text=SHOWN, exception=lines),)
