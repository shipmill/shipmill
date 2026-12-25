"""`shipmill product show` (specs 024, 071, 105): the checkout's direction, whole or by section, and in a
component its product's goals and non-goals, read from the home's default branch unless `--local`"""

import datetime as dt
import functools
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.forge.product_home import Component, HomeReach, home_direction, home_texts
from shipmill.policy.agents import ProductConfig
from shipmill.policy.direction import (
    Comparison,
    Direction,
    DirectionItem,
    GoalForm,
    GoalKind,
    MeasureForm,
    Metric,
    Section,
    Unit,
)
from shipmill.store import checkout
from shipmill.store.files import state_folder

NAME = "product show"
HELP = "the product's direction: its mission, users, goals, non-goals and quality bar (spec 024)"

INHERITED = (Section.GOALS, Section.NON_GOALS)
"""What a component takes from its product's direction"""


@dataclass(frozen=True, slots=True)
class ItemShown:
    """An item of a section other than the goals"""

    id: str
    text: str


@dataclass(frozen=True, slots=True)
class MeasureShown:
    """A goal's measure line (spec 027): the target in the metric's unit, and the line as written"""

    metric: Metric
    comparison: Comparison
    target: float
    unit: Unit
    text: str


@dataclass(frozen=True, slots=True)
class GoalShown:
    """A goal, its measure and the product goals it serves, and its text read for its kind (S-105-4):
    the other kinds' fields are null, and all of them for a goal of no kind. `by` is
    `{"date": ...}` or `{"release": ...}`, `past` whether that date has gone by, null for a
    release, `state` `met` or `dropped` once it ended and `ended` that date (S-106-2)"""

    id: str
    text: str
    measure: MeasureShown | None
    serves: tuple[str, ...]
    kind: GoalKind | None = None
    outcome: str | None = None
    check: str | None = None
    by: Mapping[str, str] | None = None
    past: bool | None = None
    held: str | None = None
    threshold: str | None = None
    source: str | None = None
    state: str | None = None
    ended: dt.date | None = None


@dataclass(frozen=True, slots=True)
class HomeShown:
    """The product's direction as a component shows it (S-071-5): the home repo, its product's name,
    and its goals and non-goals, null for one not asked"""

    home: str
    name: str
    goals: tuple[GoalShown, ...] | None
    non_goals: tuple[ItemShown, ...] | None


@dataclass(frozen=True, slots=True)
class ProductShow(ops.Result):
    """The direction, or the sections asked, the name and every other section then null; and in a
    component its product's part, null elsewhere, with `--local`, and when neither goals nor
    non-goals are asked"""

    name: str | None
    mission: str | None
    users: tuple[ItemShown, ...] | None
    goals: tuple[GoalShown, ...] | None
    non_goals: tuple[ItemShown, ...] | None
    quality: tuple[ItemShown, ...] | None
    product: HomeShown | None


def measure_of(item: DirectionItem) -> MeasureShown | None:
    found = item.measure
    return None if found is None else MeasureShown(found.metric, found.comparison, found.target, found.unit, found.text)


def goal_of(item: DirectionItem, today: dt.date) -> GoalShown:
    id, text, measure = str(item.id), item.text, measure_of(item)
    serves = () if item.serves is None else tuple(item.serves.ids())
    match item.form:
        case GoalForm() as goal:
            end = goal.end
            return GoalShown(
                id,
                text,
                measure,
                serves,
                kind=goal.kind,
                outcome=goal.outcome,
                check=goal.check,
                by={"release" if goal.by.date is None else "date": goal.by.text},
                past=goal.by.past(today),
                state=None if end is None else end.state,
                ended=None if end is None else end.on,
            )
        case MeasureForm() as held:
            return GoalShown(
                id, text, measure, serves, kind=held.kind, held=held.held, threshold=held.threshold, source=held.source
            )
        case None:
            return GoalShown(id, text, measure, serves)


def items_of(found: Direction, section: Section) -> tuple[ItemShown, ...]:
    return tuple(ItemShown(str(item.id), item.text) for item in found.items(section))


def goals_of(found: Direction, today: dt.date) -> tuple[GoalShown, ...]:
    return tuple(goal_of(item, today) for item in found.goals)


def home_of(home: str, found: Direction, wanted: Sequence[Section], today: dt.date) -> HomeShown:
    return HomeShown(
        home,
        found.name,
        goals_of(found, today) if Section.GOALS in wanted else None,
        items_of(found, Section.NON_GOALS) if Section.NON_GOALS in wanted else None,
    )


def read(
    found: Direction, today: dt.date, sections: Sequence[Section] = (), product: HomeShown | None = None
) -> ProductShow:
    """The direction as its command prints it: whole, or only the sections given. today, the date in
    UTC, tells whether a goal's date has gone by (S-105-5)"""
    asked = sections or tuple(Section)
    return ProductShow(
        NAME,
        name=None if sections else found.name,
        mission=found.mission if Section.MISSION in asked else None,
        users=items_of(found, Section.USERS) if Section.USERS in asked else None,
        goals=goals_of(found, today) if Section.GOALS in asked else None,
        non_goals=items_of(found, Section.NON_GOALS) if Section.NON_GOALS in asked else None,
        quality=items_of(found, Section.QUALITY) if Section.QUALITY in asked else None,
        product=product,
    )


def of_home(
    root: Path,
    settings: Callable[[], policy.Settings | None],
    wanted: Sequence[Section],
    reach: HomeReach,
    now: dt.datetime,
) -> HomeShown | None:
    """The product's part for the component at root; None in a repo whose config names no home"""
    config = settings()
    if config is None or config.product is None or config.product.home is None:
        return None
    home = config.product.home
    app_id = None if config.agents is None else config.agents.app_id
    component = Component(checkout.origin(root), app_id, state_folder(root))
    return home_of(home, home_direction(home, home_texts(home, component, reach, now)), wanted, now.date())


def show(root: Path, sections: Sequence[Section], local: bool, reach: HomeReach, now: dt.datetime) -> ProductShow:
    """The checkout's direction with its product's part. The config is read once, and only for the
    product's home or a goal's serves line"""
    settings = functools.cache(lambda: checkout.settings(root))

    def product() -> ProductConfig | None:
        found = settings()
        return None if found is None else found.product

    own = checkout.own_direction(root, product)
    wanted = () if local else tuple(s for s in INHERITED if not sections or s in sections)
    return read(own, now.date(), sections, of_home(root, settings, wanted, reach, now) if wanted else None)


def run(argv: Sequence[str], reach: HomeReach | None = None, now: dt.datetime | None = None) -> ProductShow:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument(
        "--section",
        action="append",
        default=[],
        choices=[section.option for section in Section],
        help="only this section; repeat it for several (default: the whole direction)",
    )
    parser.add_argument(
        "--local", action="store_true", help="read only this checkout's direction, not its product's home (spec 071)"
    )
    args = parser.parse_args(argv)
    sections = tuple(Section.named(option) for option in args.section)
    at = reach or HomeReach.of_host(os.environ, Path.home())
    return show(checkout.top(args.repo), sections, args.local, at, now or dt.datetime.now(dt.UTC))
