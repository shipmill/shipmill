"""The decision retro (specs 030 and 058): how often each zone of the decision policy asked, decided
and was vetoed, how its questions were answered, what became of its decided items, and the level
changes those counts propose. The maintainer alone changes a level (D-48)"""

import datetime as dt
from collections.abc import Container, Mapping, Sequence
from dataclasses import dataclass, field

from shipmill.domain import grammar
from shipmill.domain.marks import question_family
from shipmill.domain.marks.question_family import is_question
from shipmill.domain.measures.measured import Node, timestamp
from shipmill.domain.measures.retro_weeks import Week
from shipmill.domain.measures.thread_answers import answer_at, comment_id, marker, readings_of, takes, trusted

REVERT_TITLE = 'Revert "{}"'
"""The title GitHub's Revert button gives a revert"""


@dataclass(frozen=True, slots=True)
class Talk:
    """An item's comments, oldest first, with what says it was undone: an issue's reopenings, or a
    pull request's title, body and merge time"""

    kind: str  # issue or pull
    number: int
    comments: Sequence[Node]
    reopened: tuple[dt.datetime, ...] = ()
    title: str = ""
    body: str = ""
    merged: dt.datetime | None = None


@dataclass(frozen=True, slots=True)
class ZoneLevel:
    """A zone of the policy as it is set, and the lowest level it may be set to"""

    zone: str
    level: str
    floor: str | None

    @property
    def may_notify(self) -> bool:
        return self.floor in (None, "act", "notify")


@dataclass(frozen=True, slots=True)
class Bounds:
    """When the counts propose a change: a zone at notify goes up at raise_at vetoes in a window; one
    at ask goes down when at least lower_rate percent of at least lower_min answered questions over
    lower_after windows took the recommended option. A decided item is held once revert_days pass"""

    raise_at: int = 2
    lower_after: int = 4
    lower_rate: int = 90
    lower_min: int = 10
    revert_days: int = 14


@dataclass(slots=True)
class Asked:
    """Questions counted: every one, those answered, and those that took the recommended option"""

    asks: int = 0
    answered: int = 0
    recommended: int = 0

    def add(self, answered: bool, recommended: bool) -> None:
        self.asks += 1
        self.answered += int(answered)
        self.recommended += int(recommended)


@dataclass(slots=True)
class ZoneWeek:
    """One zone's markers and questions in one week"""

    decided: int = 0
    vetoes: int = 0
    asked: Asked = field(default_factory=Asked)


@dataclass(slots=True)
class Outcomes:
    """What became of a zone's decided items (spec 058)"""

    decided: int = 0
    vetoed: int = 0
    reverted: int = 0
    held: int = 0


@dataclass(frozen=True, slots=True, order=True)
class UnzonedItem:
    number: int
    kind: str


@dataclass(frozen=True, slots=True, order=True)
class UnknownZone:
    """A marker naming no zone id, so a mistyped zone shows instead of vanishing"""

    number: int
    zone: str
    kind: str


@dataclass(frozen=True, slots=True)
class Tally:
    """Per week, each zone's counts; the markers naming no zone id; per week, the questions whose
    marker names no zone and every question; and this week's items asking with no zone"""

    zones: list[dict[str, ZoneWeek]]
    unknown: tuple[UnknownZone, ...]
    unzoned: list[Asked]
    every: list[Asked]
    unzoned_items: tuple[UnzonedItem, ...]


def tally(
    threads: Sequence[Talk],
    windows: Sequence[Week],
    zones: Sequence[str],
    bots: frozenset[str],
    maintainers: Container[str] = frozenset(),
) -> Tally:
    """The trusted markers posted in each week: decided markers, veto-handled markers, and
    needs-decision questions, each read as answered by its marker's `answer=` when it has one, else
    by the first answer after it, a relay counting only when it names one of maintainers"""
    counts = [{zone: ZoneWeek() for zone in zones} for _ in windows]
    unzoned = [Asked() for _ in windows]
    every = [Asked() for _ in windows]
    unknown: list[UnknownZone] = []
    items: list[UnzonedItem] = []
    for thread in threads:
        read = readings_of(thread.comments, bots)
        for i, comment in enumerate(thread.comments):
            found = marker(comment["body"])
            if (found is None and not is_question(comment["body"])) or not trusted(comment, bots):
                continue
            kind, zone, recommended = found if found is not None else ("asks", None, False)
            answered = False
            if kind == "asks":
                answered = question_family.stated_answer(comment["body"]) is not None
                if not answered:
                    later = thread.comments[i + 1 :]
                    answer = answer_at(later, bots, maintainers, comment_id(comment), read=read)
                    answered = answer is not None
                    recommended = answer is not None and takes(answer[1])
            posted = timestamp(comment["createdAt"])
            for k, window in enumerate(windows):
                if posted not in window:
                    continue
                if kind == "asks":
                    every[k].add(answered, recommended)
                if zone is None:
                    unzoned[k].add(answered, recommended)
                    if k == 0:
                        items.append(UnzonedItem(thread.number, thread.kind))
                elif zone not in counts[k]:
                    unknown.append(UnknownZone(thread.number, zone, thread.kind))
                elif kind == "asks":
                    counts[k][zone].asked.add(answered, recommended)
                elif kind == "decided":
                    counts[k][zone].decided += 1
                else:
                    counts[k][zone].vetoes += 1
    return Tally(counts, tuple(sorted(unknown)), unzoned, every, tuple(sorted(items)))


def rate(recommended: int, answered: int) -> int | None:
    """The percent of answered questions that took the recommended option, rounded down; None
    with no answered question"""
    return recommended * 100 // answered if answered else None


def reverted(thread: Talk, posted: dt.datetime, until: dt.datetime, merged: Sequence[Talk], repo: str) -> bool:
    """Spec 058: whether the item a decided marker posted at posted sits on was undone by until:
    an issue reopened after it, or a merged pull request that another pull request merged after
    it reverts (a body line `Reverts <owner/repo>#N` or `Reverts #N`, or the title
    `Revert "<its title>"`)"""
    if thread.kind == "issue":
        return any(posted < moment <= until for moment in thread.reopened)
    if thread.merged is None:
        return False
    for pull in merged:
        if pull.number == thread.number or pull.merged is None or not posted < pull.merged <= until:
            continue
        if pull.title == REVERT_TITLE.format(thread.title):
            return True
        for line in pull.body.splitlines():
            found = grammar.REVERTS.match(line)
            if found is None or int(found.group(2)) != thread.number:
                continue
            if found.group(1) is None or found.group(1).lower() == repo.lower():
                return True
    return False


def outcomes(
    threads: Sequence[Talk],
    windows: Sequence[Week],
    zones: Sequence[str],
    bots: frozenset[str],
    repo: str,
    revert_days: int,
    end: dt.datetime,
) -> dict[str, Outcomes]:
    """Per zone, the trusted decided markers posted in the windows, and what became of each
    item they sit on: vetoed (a trusted veto-handled marker for the zone after it), else
    reverted within revert_days after it, else held once the marker is revert_days old; a
    younger one is counted in none of the three (spec 058)"""
    found = {zone: Outcomes() for zone in zones}
    length = dt.timedelta(days=revert_days)
    merged = [t for t in threads if t.kind == "pull" and t.merged is not None]
    for thread in threads:
        for i, comment in enumerate(thread.comments):
            mark = marker(comment["body"])
            if mark is None or mark[0] != "decided" or mark[1] not in found or not trusted(comment, bots):
                continue
            posted = timestamp(comment["createdAt"])
            if not any(posted in window for window in windows):
                continue
            row = found[mark[1]]
            row.decided += 1
            later = thread.comments[i + 1 :]
            if any(marker(c["body"]) == ("vetoes", mark[1], False) and trusted(c, bots) for c in later):
                row.vetoed += 1
            elif reverted(thread, posted, posted + length, merged, repo):
                row.reverted += 1
            elif end - posted >= length:
                row.held += 1
    return found


@dataclass(frozen=True, slots=True)
class LevelChange:
    """A proposed level change: the zone, its level before and after, the issue's title, and why"""

    zone: str
    before: str
    after: str
    title: str
    why: str


def _change(zone: str, before: str, after: str, why: str) -> LevelChange:
    return LevelChange(zone, before, after, f"Decision policy: {zone} from {before} to {after}", why)


def proposals(
    policy: Sequence[ZoneLevel], counts: Sequence[Mapping[str, ZoneWeek]], bounds: Bounds
) -> tuple[LevelChange, ...]:
    """The changes the counts call for, as `Bounds` says; reverted items count for nothing, and a
    zone at its floor never goes lower (spec 058)"""
    found = []
    for at in policy:
        vetoes = counts[0][at.zone].vetoes
        over = [week[at.zone].asked for week in counts[: bounds.lower_after]]
        answered = sum(asked.answered for asked in over)
        recommended = sum(asked.recommended for asked in over)
        if at.level == "notify" and vetoes >= bounds.raise_at:
            why = f"{vetoes} vetoes this window, at least {bounds.raise_at}"
            found.append(_change(at.zone, "notify", "ask", why))
        elif (
            at.level == "ask"
            and at.may_notify
            and answered >= bounds.lower_min
            and recommended * 100 >= bounds.lower_rate * answered
        ):
            why = (
                f"{recommended} of {answered} answered questions ({rate(recommended, answered)}%) over"
                f" {bounds.lower_after} windows took the recommended option, at least {bounds.lower_rate}%"
                f" of at least {bounds.lower_min}"
            )
            found.append(_change(at.zone, "ask", "notify", why))
    return tuple(found)


@dataclass(frozen=True, slots=True)
class ZoneRow:
    """A zone's level, this week's counts, and over the windows its questions with their rate and
    its decided items' outcomes"""

    zone: str
    level: str
    floor: str | None
    decided: int
    vetoes: int
    asks: int
    answered: int
    recommended: int
    asks_over_windows: int
    answered_over_windows: int
    recommended_over_windows: int
    rate_over_windows: int | None
    decided_over_windows: int
    vetoed_over_windows: int
    reverted_over_windows: int
    held_over_windows: int


@dataclass(frozen=True, slots=True)
class Questions:
    """Questions of this week, and over the windows with their rate"""

    asks: int
    answered: int
    recommended: int
    asks_over_windows: int
    answered_over_windows: int
    recommended_over_windows: int
    rate_over_windows: int | None


@dataclass(frozen=True, slots=True)
class UnzonedQuestions(Questions):
    """The questions whose marker names no zone, with this week's items"""

    items: tuple[UnzonedItem, ...]


@dataclass(frozen=True, slots=True)
class DecisionsReport:
    """The retro's `decisions`: the veto window in hours, how many windows the counts run over, a row
    per zone, the questions with no zone and all of them, the proposed changes, and the markers
    naming no zone id"""

    veto_hours: int
    windows: int
    zones: tuple[ZoneRow, ...]
    unzoned: UnzonedQuestions
    all: Questions
    proposals: tuple[LevelChange, ...]
    unknown_zones: tuple[UnknownZone, ...]


def _questions(asked: Sequence[Asked]) -> Questions:
    now = asked[0]
    asks, answered = sum(a.asks for a in asked), sum(a.answered for a in asked)
    recommended = sum(a.recommended for a in asked)
    share = rate(recommended, answered)
    return Questions(now.asks, now.answered, now.recommended, asks, answered, recommended, share)


def _zone_row(at: ZoneLevel, counted: Sequence[ZoneWeek], became: Outcomes) -> ZoneRow:
    now, said = counted[0], _questions([week.asked for week in counted])
    return ZoneRow(
        at.zone,
        at.level,
        at.floor,
        now.decided,
        now.vetoes,
        said.asks,
        said.answered,
        said.recommended,
        said.asks_over_windows,
        said.answered_over_windows,
        said.recommended_over_windows,
        said.rate_over_windows,
        became.decided,
        became.vetoed,
        became.reverted,
        became.held,
    )


def report(
    threads: Sequence[Talk],
    windows: Sequence[Week],
    policy: Sequence[ZoneLevel],
    veto_hours: int,
    bounds: Bounds,
    bots: frozenset[str],
    maintainers: Container[str],
    repo: str,
) -> DecisionsReport:
    """The decision retro over windows, this week first"""
    zones = [at.zone for at in policy]
    found = tally(threads, windows, zones, bots, maintainers)
    became = outcomes(threads, windows, zones, bots, repo, bounds.revert_days, windows[0].end)
    rows = [_zone_row(at, [week[at.zone] for week in found.zones], became[at.zone]) for at in policy]
    unzoned = _questions(found.unzoned)
    return DecisionsReport(
        veto_hours,
        len(windows),
        tuple(rows),
        UnzonedQuestions(
            unzoned.asks,
            unzoned.answered,
            unzoned.recommended,
            unzoned.asks_over_windows,
            unzoned.answered_over_windows,
            unzoned.recommended_over_windows,
            unzoned.rate_over_windows,
            found.unzoned_items,
        ),
        _questions(found.every),
        proposals(policy, found.zones, bounds),
        found.unknown,
    )
