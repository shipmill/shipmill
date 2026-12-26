"""Spec 173 slice 10 (#3625), S-173-14: one start predicate, `domain.gate.start`, serves the walk,
`claim --build` and `items show`, with one parse of the start record and a holder typed as
`Holder`. Each case of `tests/fixtures/start_predicate/write.py` answers as the last release's
modules answered it, kept in `expected.json` by the published wheel"""

import ast
import dataclasses
import datetime as dt
import json
import typing
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from shipmill import walk
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import item_identity, start
from shipmill.domain.gate.claim import Claim, ClaimNumber, Until
from shipmill.domain.gate.claim import Holder as ClaimHolder
from shipmill.domain.gate.start_record import parse_start, start_json
from shipmill.domain.gate.triage_line import TriageIssue, waits_on
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.listing import Blocker, Source
from shipmill.domain.reference import ItemRef

from . import source_tree, tick_cases
from .fixtures.start_predicate import write as fixture

EXPECTED = json.loads(fixture.EXPECTED.read_text(encoding="utf-8"))
NOW = dt.datetime.fromisoformat(fixture.NOW)
REPO = fixture.REPO
HOLDERS = {ItemRef(REPO, 10): Holder.PEOPLE, ItemRef(REPO, 20): Holder.MAINTAINER}
CASES = {name: (named, given) for name, named, given in fixture.cases()}
START = Path(start.__file__)


def facts_of(given: dict[str, Any]) -> start.Facts:
    claim = None
    if "claim" in given:
        until = Until(NOW + dt.timedelta(minutes=30))
        claim = Claim(ClaimNumber(given["claim"]), ClaimHolder("someone"), until)
    blockers = tuple(
        Blocker(repo, n, closed, None, Source(source)) for repo, n, closed, source in given.get("blockers", ())
    )
    return start.Facts(
        REPO,
        {7: blockers} if blockers else {},
        claim,
        start.Asked(given["asked"][0], tuple(given["asked"][1])) if "asked" in given else None,
        frozenset(given.get("opened", ())),
        frozenset(given.get("asked_items", ())),
        start.Room(given["wip"][0], tuple(given["wip"][1]), given["wip"][2]) if "wip" in given else None,
        tuple(given.get("held", ())),
    )


def candidate_of(named: tuple[str, ...]) -> start.Candidate:
    ((_, record),) = parse_start({"7": {"unheld": "UNBLOCKED", "holds": [fixture.HOLDS[n] for n in named]}})
    return start.Candidate(7, record)


def as_it_was(held: start.Held) -> list[str | None]:
    """A hold in the last release's words, whose holder was the item's own reference where it is now
    nobody, on that item"""
    through = held.clause in (Clause.BLOCKER, Clause.SPEC, Clause.REVERT) and held.holder is Holder.NOBODY
    holder = str(held.on) if through else held.holder.value
    return [held.clause.value, held.reason, held.clears, holder, None if held.on is None else str(held.on)]


def answer(named: tuple[str, ...], given: str) -> dict[str, object]:
    candidate, facts = candidate_of(named), facts_of(fixture.FACTS[given])
    found = start.holds(candidate, facts, NOW)
    took = start.take(start.IssueTake(ItemRef(REPO, 7), True, candidate=candidate, facts=facts), NOW, HOLDERS)
    said: dict[str, object] = {
        "holds": [as_it_was(h) for h in found],
        "who": [b.who.value for b in took.because],
        "answer": took.answer.value,
    }
    if found:
        status = walk.held_status(found, Holder.PEOPLE, None, REPO)
        assert status.clause is not None
        said["status"] = [status.reason, status.own.value, status.clause.clause.value, status.clause.on]
    return said


def test_s173_14_the_predicate_the_take_and_the_walks_reading_answer_each_case_as_before() -> None:
    assert CASES.keys() == EXPECTED["held"].keys()
    differ = {name: found for name, case in CASES.items() if (found := answer(*case)) != EXPECTED["held"][name]}
    assert differ == {}
    clauses = {h[0] for found in EXPECTED["held"].values() for h in found["holds"]}
    assert clauses == {c.value for c in Clause}  # the cases reach every clause


def test_s173_14_a_start_record_is_parsed_or_refused_in_the_same_words() -> None:
    def said(record: object) -> object:
        try:
            return start_json(parse_start(record))
        except ShipmillError as exc:
            return f"refused: {exc}"

    assert {name: said(record) for name, record in fixture.RECORDS.items()} == EXPECTED["records"]


def test_s173_14_an_items_key_subjects_and_cut_are_as_before() -> None:
    def row(state: str, subject: str, detail: str) -> dict[str, object]:
        item = WatchRow(state, subject, detail, True)
        return {
            "key": item_identity.item_key(item),
            "subjects": item_identity.subjects(item),
            "claimable": item_identity.claimable(item),
            "stack_on": item_identity.stack_on(item),
            "subject_key": item_identity.subject_key(item, 7),
            "cut": item_identity.cut(item, (7,)).detail,
        }

    assert json.loads(json.dumps([row(*given) for given in fixture.ROWS])) == EXPECTED["rows"]
    keys = {key: item_identity.hand_subject(key) for key in fixture.KEYS}
    assert json.loads(json.dumps(keys)) == EXPECTED["keys"]


def test_s173_14_an_issues_waits_and_a_stacks_branch_are_read_as_before() -> None:
    found = [[str(r) for r in waits_on(REPO, TriageIssue(1, state, note))] for state, note in fixture.NOTES]
    assert found == EXPECTED["notes"]
    assert {name: start.safe_branch(name) for name in fixture.BRANCHES} == EXPECTED["branches"]


@pytest.mark.parametrize(
    ("hold", "facts", "holder", "through"),
    [
        ("blocker", "none", Holder.NOBODY, 10),  # held through its item, whose own holder the reading has
        ("blocker elsewhere", "none", Holder.ELSEWHERE, None),
        ("base", "asked pull", Holder.MAINTAINER, None),  # a stack names its item and is still the maintainer's
        ("found", "none", Holder.MAINTAINER, None),
    ],
)
def test_s173_14_a_hold_goes_through_its_item_only_when_nobody_holds_it_by_itself(
    hold: str, facts: str, holder: Holder, through: int | None
) -> None:
    [found] = start.holds(candidate_of((hold,)), facts_of(fixture.FACTS[facts]), NOW)
    assert found.holder is holder
    assert walk.clause_of(found, REPO).on == through


# -- the golden files keep the holder's old text, which the comparison writes from `on`

GOLDEN_HOLD = tick_cases.load(tick_cases.GOLDEN / "test_start.json")[
    "test_s130_2_the_walk_holds_a_build_row_with_an_open_wait_on_the_list_read"
][0]["decision"]["held"][0][1][0]
TYPED = start.Held(
    Clause.BLOCKER, GOLDEN_HOLD["reason"], GOLDEN_HOLD["clears"], Holder.NOBODY, ItemRef.parse(GOLDEN_HOLD["holder"])
)


def as_recorded(clause: Clause) -> dict[str, Any]:
    return {**GOLDEN_HOLD, "clause": clause.value}


@pytest.mark.parametrize("clause", [Clause.BLOCKER, Clause.SPEC, Clause.REVERT])
def test_s173_14_a_wrong_holder_or_item_still_differs_from_the_golden_file(clause: Clause) -> None:
    right = dataclasses.replace(TYPED, clause=clause)
    assert right.on is not None

    def fields(held: start.Held) -> set[str]:
        return {line.partition(":")[0] for line in tick_cases.differences(as_recorded(clause), tick_cases.plain(held))}

    assert fields(right) == set()
    for holder in set(Holder) - {Holder.NOBODY}:
        assert fields(dataclasses.replace(right, holder=holder)) == {"holder"}
    assert fields(dataclasses.replace(right, on=ItemRef(right.on.repo, 99))) == {"holder", "on.item"}
    assert fields(dataclasses.replace(right, on=None)) == {"holder", "on"}


def test_s173_14_a_veto_window_is_compared_as_nobodys() -> None:
    window = dataclasses.replace(TYPED, clause=Clause.VETO)
    assert tick_cases.plain(window)["holder"] == "nobody"


# -- one predicate, one parse


def test_s173_14_a_holds_holder_is_typed() -> None:
    assert typing.get_type_hints(start.Held)["holder"] is Holder


def declaring(wanted: Callable[[ast.AST], bool]) -> set[str]:
    return {path.name for path in source_tree.files() if any(wanted(n) for n in source_tree.nodes(path))}


def test_s173_14_one_module_declares_the_predicate_and_one_the_records_parse() -> None:
    """The walk and `ops.item_answer`, which `items show` and `claim --build` answer by, take both from there"""

    def makes(name: str) -> Callable[[ast.AST], bool]:
        return lambda n: isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == name

    package = START.parent.parent.parent
    assert not (package / "start.py").exists() and not (package / "item_records.py").exists()
    asked = declaring(
        lambda n: (
            isinstance(n, ast.FunctionDef) and n.name == "holds" and [a.arg for a in n.args.args][:1] == ["candidate"]
        )
    )
    assert asked == {"start.py"}
    # status.py and state_watch.py each have a `hold_of` of their own, for the release hold
    imports_it = declaring(
        lambda n: (
            isinstance(n, ast.ImportFrom)
            and n.module == "shipmill.domain.gate.start_record"
            and bool({a.name for a in n.names} & {"hold_of", "Hold"})
        )
    )
    assert imports_it == {"start.py"}  # which names the type and builds none
    assert "start.py" not in declaring(makes("Hold")) and "start_record.py" in declaring(makes("Hold"))
    asks = {"walk.py", "item_answer.py"}
    assert asks <= declaring(
        lambda n: (
            isinstance(n, ast.ImportFrom)
            and (
                n.module == "shipmill.domain.gate.start"
                or (n.module == "shipmill.domain.gate" and "start" in {a.name for a in n.names})
            )
        )
    )
