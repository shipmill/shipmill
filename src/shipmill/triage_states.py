"""Spec 127: the state table, `STATES` in the wheel's `triage_state.py`, as the package reads it.

The one loader of `triage_state.py`: it loads the script once, and turns each row's `holder` and
`step` into `Holder` and `Step` at load, refusing a value it doesn't know with a `ReleaseError`,
so the package's types never see a bare string (S-127-11). An open issue's bucket comes from its
state's holder and step (S-127-7), and the stage `status --item` checks from its step (S-127-8).
"""

import functools
import importlib.util
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import ModuleType

from shipmill.autonomy import StageKind
from shipmill.bundle import skills_dir
from shipmill.errors import ReleaseError

_TRIAGE = ("github-issue-triage", "scripts", "triage_state.py")
_NAME = "shipmill_triage_state"


class Step(StrEnum):
    """Spec 117: the kind of step that clears a condition, read from the code that prints the
    step and never from its text. A condition an event clears, or one the gate's record holds,
    has none"""

    DECIDE = "decide"  # the maintainer answers a question on the item or settles it
    ACCEPT = "accept"  # the maintainer accepts, declines or edits a proposal
    LAND = "land"  # a pull request moves to its merge, by the maintainer or a session
    BUILD = "build"  # the work itself, by an agent
    INTAKE = "intake"  # a product intake pass
    TRIAGE = "triage"  # a triage pass, the spec gate's included
    PERSON = "person"  # a person's step: an assignee's, the reporter's, a draft's author's


class Holder(StrEnum):
    """Who holds an open item, one of the summary's lines (spec 091, finer in spec 094)"""

    MAINTAINER = "maintainer"
    AGENT = "agent"
    ATTENTION = "attention"
    PEOPLE = "people"
    ELSEWHERE = "elsewhere"
    POSTPONED = "postponed"
    NOBODY = "nobody"


HOLDERS = frozenset(h.value for h in Holder)
STEPS = frozenset(s.value for s in Step)


@dataclass(frozen=True, slots=True)
class State:
    """One row of the table: a state triage_state.py reads, open or closed, its walk tier and
    place, the watch row that hands it, who holds it and the kind of its next step, whether its
    note or verdict may change the holder, and the fact on GitHub that produces it and its writer"""

    name: str
    tier: int | None
    place: int | None
    row: str | None
    holder: Holder
    step: Step | None
    refined: bool
    fact: str
    writer: str


@functools.cache
def script() -> ModuleType:
    """The wheel's triage_state.py, loaded once"""
    path = skills_dir().joinpath(*_TRIAGE)
    found = importlib.util.spec_from_file_location(_NAME, path)
    if found is None or found.loader is None:
        raise ReleaseError(f"can't load {path}")
    module = importlib.util.module_from_spec(found)
    sys.modules[_NAME] = module  # its dataclasses look their module up by name
    found.loader.exec_module(module)
    return module


def _int(value: object, column: str, name: object) -> int | None:
    if value is None or (isinstance(value, int) and not isinstance(value, bool)):
        return value
    raise ReleaseError(f"triage_state.py's STATES row {name!r} has a {column} that is no number: {value!r}")


def _text(value: object, column: str, name: object) -> str:
    if isinstance(value, str) and value:
        return value
    raise ReleaseError(f"triage_state.py's STATES row {name!r} has a {column} that is no text: {value!r}")


def parse(rows: Sequence[object]) -> tuple[State, ...]:
    """S-127-11: each of triage_state.py's StateRow values as a State; a holder or a step no
    Holder or Step names, or a row missing a column, is a ReleaseError"""
    found = []
    for row in rows:
        name = getattr(row, "name", None)
        holder, step = getattr(row, "holder", None), getattr(row, "step", None)
        if not isinstance(holder, str) or holder not in HOLDERS:
            raise ReleaseError(f"triage_state.py's STATES row {name!r} has an unknown holder {holder!r}")
        if step is not None and (not isinstance(step, str) or step not in STEPS):
            raise ReleaseError(f"triage_state.py's STATES row {name!r} has an unknown step {step!r}")
        refined = getattr(row, "refined", None)
        if not isinstance(refined, bool):
            raise ReleaseError(f"triage_state.py's STATES row {name!r} has a refined that is no bool: {refined!r}")
        place_row = getattr(row, "row", None)
        found.append(
            State(
                _text(name, "name", name),
                _int(getattr(row, "tier", None), "tier", name),
                _int(getattr(row, "place", None), "place", name),
                None if place_row is None else _text(place_row, "row", name),
                Holder(holder),
                None if step is None else Step(step),
                refined,
                _text(getattr(row, "fact", None), "fact", name),
                _text(getattr(row, "writer", None), "writer", name),
            )
        )
    names = [s.name for s in found]
    if len(set(names)) != len(names):
        raise ReleaseError(
            f"triage_state.py's STATES names a state twice: {sorted(n for n in names if names.count(n) > 1)}"
        )
    return tuple(found)


@functools.cache
def states() -> Mapping[str, State]:
    """S-127-11: the wheel's table, read once, by state"""
    return {s.name: s for s in parse(tuple(script().STATES))}


# S-127-7: the picture's issue lines in the order they print, each read from the table
ISSUE_BUCKETS = ("to triage", "to build", "in progress", "parked")
OPEN_BUCKET = "open"


def bucket_of(holder: Holder, step: Step | None) -> str:
    """S-127-7: the bucket of a state's holder and step, the spec's table"""
    if step is Step.LAND:
        return "in progress"
    if step is Step.TRIAGE and holder is Holder.AGENT:
        return "to triage"
    if step is Step.BUILD and holder is Holder.AGENT:
        return "to build"
    if step is Step.BUILD and holder is Holder.NOBODY:
        return "in progress"
    if step in (None, Step.PERSON) and holder in (Holder.NOBODY, Holder.POSTPONED, Holder.PEOPLE):
        return "parked"
    return OPEN_BUCKET


def issue_bucket(state: str) -> str:
    """S-127-7: an open issue's bucket by its state's row; open for a state the table doesn't
    name, as before"""
    found = states().get(state)
    return OPEN_BUCKET if found is None else bucket_of(found.holder, found.step)


# S-127-8: the stage a state's step puts it in, the level the gate's condition is checked against
STEP_STAGE = {Step.TRIAGE: StageKind.TRIAGE, Step.BUILD: StageKind.FIX, Step.LAND: StageKind.LAND}


def stage_of(state: str) -> StageKind | None:
    """S-127-8: the stage of an issue's state, from its row's step; None for a step no stage
    takes, and for a state the table doesn't name"""
    found = states().get(state)
    return None if found is None or found.step is None else STEP_STAGE.get(found.step)
