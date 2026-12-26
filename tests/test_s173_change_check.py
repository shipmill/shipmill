"""S-173-15: the change check, moved out of the old gate, reads what 0.415.1 read, in as many calls, and
names the same change. `change_check_cases` says how the wheel's record was made"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.reference import ItemRef
from shipmill.gate import watch_state
from shipmill.reconcile.state_read import StateRead, WatchState

from .change_check_cases import BOT, NOW, RECORD, REPO, Case, Gh, answer, cases, held, pull, ran

RECORDED: dict[str, Any] = {found["case"]: found for found in json.loads(RECORD.read_text(encoding="utf-8"))}


def test_s173_15_each_case_is_recorded_once() -> None:
    names = [case.name for case in cases()]
    assert names == list(RECORDED) and len(names) == len(set(names))


@pytest.mark.parametrize("case", cases(), ids=lambda case: case.name)
def test_s173_15_the_change_check_asks_and_answers_as_0_415_1_did(case: Case, tmp_path: Path) -> None:
    """The same `gh` commands, whole and in their order, and the same change, or the same refusal"""
    read = StateRead(case.trusted, BOT if case.bot else None)

    def source(root: Path, gh: Gh) -> WatchState:
        return watch_state(REPO, root, read, root / "state", NOW, gh=gh)

    assert ran(case, tmp_path, source, ItemRef, ShipmillError) == RECORDED[case.name]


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
