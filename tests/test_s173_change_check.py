"""S-173-15: the change check, moved out of the old gate, reads what 0.415.1 read, in as many calls, and
names the same change. `change_check_cases` says how the wheel's record was made"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.reference import ItemRef
from shipmill.forge.change_check import INCIDENT_FACTS
from shipmill.reconcile.state_read import StateRead, WatchState

from .change_check_cases import AMY, BOT, NOW, RECORD, REPO, Case, Gh, answer, cases, held, incident, pull, ran
from .tick_parts import watch_state

RECORDED: dict[str, Any] = {found["case"]: found for found in json.loads(RECORD.read_text(encoding="utf-8"))}


def as_asked_now(found: dict[str, Any]) -> dict[str, Any]:
    """The fields asked for since 0.415.1, each in the same query: the last landed pull request's title (#3948), which
    these answers, recorded without it, don't give, and when a listed pull request was opened and whether it conflicts
    (#3992), and who opened each listed item (#4016), which the change doesn't depend on"""
    text = json.dumps(found).replace("nodes { number mergedAt }", "nodes { number title mergedAt }")
    asked = "headRefOid headRefName isCrossRepository"
    text = text.replace(f"{asked} commits(", f"{asked} createdAt mergeable commits(")
    text = text.replace(
        "nodes { number title updatedAt labels(",
        "nodes { number title updatedAt author { __typename login } authorAssociation labels(",
    )
    # #4035: each open pull request's base, whether it is stacked on another, which the change doesn't depend on
    text = text.replace("headRefOid headRefName labels(", "headRefOid headRefName baseRefName labels(")
    # #4033: each open incident's author's type and association, body and comments, which the change doesn't depend on
    text = text.replace(
        "number title createdAt author { login } labels(", f"number title createdAt {INCIDENT_FACTS} labels("
    )
    wanted: dict[str, Any] = json.loads(text)
    gave = wanted.get("gave")
    known = gave.get("known") if isinstance(gave, dict) else None
    for pr in known["prs"] if isinstance(known, dict) else ():  # #4035: --known holds each one's head branch too
        pr["headRefName"] = f"fix/{pr['number']}"  # as change_check_cases' answers name it
    for found in known["incidents"] if isinstance(known, dict) else ():  # #4033: and each incident's node as read
        by = None if found["author"] == "ghost" else AMY
        found["node"] = incident(found["number"], by, found["closing_prs"])
    flight = gave.get("flight") if isinstance(gave, dict) else None
    if flight is not None and flight["landed"] is not None:
        flight["landed"]["title"] = None
    items = gave.get("items") if isinstance(gave, dict) else None
    for item in items.values() if isinstance(items, dict) else ():
        pulled = item["kind"] == "pull"
        item |= {"opened": item["updated"] if pulled else None, "conflicts": False if pulled else None}
        item["author"] = {"login": "amy", "association": "MEMBER", "bot": False}
    return wanted


def test_s173_15_each_case_is_recorded_once() -> None:
    names = [case.name for case in cases()]
    assert names == list(RECORDED) and len(names) == len(set(names))


@pytest.mark.parametrize("case", cases(), ids=lambda case: case.name)
def test_s173_15_the_change_check_asks_and_answers_as_0_415_1_did(case: Case, tmp_path: Path) -> None:
    """The same `gh` commands, whole and in their order, and the same change, or the same refusal"""
    read = StateRead(case.trusted, BOT if case.bot else None)

    def source(root: Path, gh: Gh) -> WatchState:
        return watch_state(REPO, root, read, root / "state", NOW, gh=gh)

    assert ran(case, tmp_path, source, ItemRef, ShipmillError) == as_asked_now(RECORDED[case.name])


@pytest.mark.parametrize(("minutes", "opened"), [(-3, False), (-10, True)])
def test_s173_15_a_window_that_opened_inside_the_overlap_is_no_change(
    minutes: int, opened: bool, tmp_path: Path
) -> None:
    """The cursor is the last walk's start less the overlap, which the window's read adds back: that walk
    already read a window opened inside it (S-056-11)"""
    opens = dt.datetime(2026, 11, 16, 8, tzinfo=dt.UTC)  # 10:00 in the window's time zone
    queued = answer([pull(1, None, ["rollout:queued"])])
    answers = (queued,) if opened else (queued, held("2026-11-16T06:00:00Z"))
    case = Case("overlap", "changes", (opens + dt.timedelta(minutes=minutes),), answers, window=True)

    def source(root: Path, gh: Gh) -> WatchState:
        return watch_state(REPO, root, StateRead(), root / "state", NOW, gh=gh)

    assert ran(case, tmp_path, source, ItemRef, ShipmillError)["gave"]["window"] is opened
