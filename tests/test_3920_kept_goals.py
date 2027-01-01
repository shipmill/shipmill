"""#3920: the goals' report a full `state watch` read keeps (the weekly retro's run, D-165), beside report.json as a
part of its own, and `status` shows GOALS and PLANS from the newest record that has them, naming its age, while a
default run still starts neither the goals' report nor the chain walk"""

import datetime as dt
import json
from dataclasses import replace
from pathlib import Path

from shipmill.commands import state_watch
from shipmill.commands.state_watch import Asked as WatchAsked
from shipmill.commands.state_watch import Watch
from shipmill.domain.gate.kept_report import Kept, KeptGoals
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.ops.status_facts import FULL_READ, GOALS_READ, REST_READ, Shown, together
from shipmill.store.gate_records import TICK
from shipmill.store.gate_snapshot import SNAPSHOT
from shipmill.store.kept_report import GOALS_KEPT, load_goals, save_goals, save_report

from .test_3843_status_from_kept import (
    FAILED,
    GOALS,
    HOUR,
    PLANS,
    REPORT_READ,
    STALLED,
    directed,
    gate_here,
    no_live,
)
from .test_s169_status import NOW, REPO, shipmill

MET = made("GOALS", REPO, "G-1 met")
DUE = made("PLANS", REPO, "PLAN_DUE G-2", "/shipmill:product-intake acme/web")
RETRO = KeptGoals(NOW - HOUR, (MET, DUE))


def kept(report_at: dt.datetime, goals: KeptGoals | None, swept: Swept | None = None) -> Kept:
    return Kept(report=replace(REPORT_READ, at=report_at), goals=goals, swept=swept)


def of(shown: Shown, state: str) -> list[str]:
    return [r.detail for r in shown.rows if r.state == state]


def parts(shown: Shown) -> list[tuple[str, dt.datetime | None]]:
    return [(p.name, p.at) for p in shown.parts]


# -- the command ------------------------------------------------------------------------------------------


def test_3920_a_kept_retro_record_shows_its_goals_and_reads_nothing_live(tmp_path: Path) -> None:
    root = directed(tmp_path)
    state = gate_here(root)
    save_report(state, replace(REPORT_READ, at=NOW - 3 * HOUR))
    save_goals(state, RETRO)
    given, _ = no_live(tmp_path)  # the full watch and triage raise: neither the goals' report nor the walk
    ran = shipmill(given, "--repo", str(root), "status", "--json", "--limit", "all")
    assert ran.code == 1, ran.err
    assert [(g["id"], g["state"], g["reading"]) for g in ran.answer["goals"]] == [("G-1", "met", None)]
    said = [notice["what"] for notice in ran.answer["machinery"]["notices"]]
    assert any(what.startswith("nothing has moved for a week") for what in said)  # still from the full read
    assert ran.answer["oldest_fact_at"] == (NOW - 3 * HOUR).isoformat()  # the full read's, the older of the two
    titles = [work["title"] for work in ran.answer["next"]["items"]]
    assert "G-2 has no plan of work" in titles and "G-1 has no plan of work" not in titles


def test_3920_with_no_full_read_the_retro_record_still_gives_the_goals(tmp_path: Path) -> None:
    root = directed(tmp_path)
    state = gate_here(root)
    reading = {"number": 4, "state": "NEW", "title": "t", "note": "", "links": [], "due": None, "updated": None}
    snapshot = {"flags": [], "triage": {"4": reading}, "read": NOW.isoformat()}
    (state / SNAPSHOT).write_text(json.dumps(snapshot), encoding="utf-8")
    save_goals(state, RETRO)
    given, _ = no_live(tmp_path)
    found = shipmill(given, "--repo", str(root), "status", "--json").answer
    assert [(g["id"], g["state"]) for g in found["goals"]] == [("G-1", "met")]
    assert [gap["part"] for gap in found["unread"]] == [
        "watch_rest",
        "open_items",
    ]  # the goals are read, the rest never was
    assert found["oldest_fact_at"] == RETRO.at.isoformat()


# -- the facts put together -------------------------------------------------------------------------------


def test_3920_a_retro_record_newer_than_the_full_read_gives_goals_and_plans() -> None:
    shown = together(REPO, kept(NOW - 3 * HOUR, RETRO))
    assert (of(shown, "GOALS"), of(shown, "PLANS")) == (["G-1 met"], ["PLAN_DUE G-2"])
    assert of(shown, "CHAIN_STALLED") == [STALLED.detail]  # the rest stays the full read's
    assert parts(shown) == [(GOALS_READ, NOW - HOUR), (REST_READ, NOW - 3 * HOUR)]


def test_3920_a_newer_fresh_read_beats_an_older_retro_record() -> None:
    shown = together(REPO, kept(NOW, RETRO))
    assert (of(shown, "GOALS"), of(shown, "PLANS")) == ([GOALS.detail], [PLANS.detail])
    assert parts(shown) == [(FULL_READ, NOW)]


def test_3920_a_newer_retro_record_that_found_no_goals_says_so() -> None:
    shown = together(REPO, kept(NOW - 3 * HOUR, KeptGoals(NOW - HOUR, ())))
    assert of(shown, "GOALS") == of(shown, "PLANS") == []
    assert of(shown, "BOT_FAILED") == [FAILED.detail]


def test_3920_the_sweep_gives_plans_only_when_newer_than_the_retro_record() -> None:
    sweep = (made("PLANS", REPO, "PLAN_ACCEPTED #7", "/shipmill:product-intake acme/web"),)
    older = together(REPO, kept(NOW - 3 * HOUR, RETRO, Swept(NOW - 2 * HOUR, sweep, None)))
    assert of(older, "PLANS") == ["PLAN_DUE G-2"]
    newer = together(REPO, kept(NOW - 3 * HOUR, RETRO, Swept(NOW, sweep, None)))
    assert of(newer, "PLANS") == ["PLAN_DUE G-2; PLAN_ACCEPTED #7"]  # the goals due stay the retro's (D-165)


# -- the record ---------------------------------------------------------------------------------------------


def test_3920_the_record_keeps_goals_and_plans_alone_and_another_form_reads_as_none(tmp_path: Path) -> None:
    save_goals(tmp_path, KeptGoals(NOW, (MET, FAILED, DUE)))
    assert load_goals(tmp_path) == KeptGoals(NOW, (MET, DUE))
    for text in ("not json", json.dumps({"at": NOW.isoformat()}), json.dumps([1])):
        (tmp_path / GOALS_KEPT).write_text(text, encoding="utf-8")
        assert load_goals(tmp_path) is None
    other = {"at": NOW.isoformat(), "rows": [FAILED.json()]}
    (tmp_path / GOALS_KEPT).write_text(json.dumps(other), encoding="utf-8")
    assert load_goals(tmp_path) is None


def watch(root: Path, *whole: str) -> Watch:
    return Watch(WatchAsked(REPO), root, NOW, whole=set(whole))


ROWS: tuple[WatchRow, ...] = (FAILED, MET, STALLED, DUE)


def test_3920_a_full_report_keeps_its_goals_where_a_gate_keeps_its_records(tmp_path: Path) -> None:
    state = gate_here(tmp_path)
    w = watch(tmp_path, state_watch.GOALS_READ)
    state_watch.keep_goals(w, ROWS, lambda root: state)
    assert load_goals(state) == KeptGoals(NOW, (MET, DUE)) and w.notes == []


def test_3920_a_tier_or_sweep_read_keeps_no_goals(tmp_path: Path) -> None:
    state = gate_here(tmp_path)
    state_watch.keep_goals(watch(tmp_path), ROWS, lambda root: state)  # no goals' report read whole
    assert not (state / GOALS_KEPT).exists()


def test_3920_no_gate_here_keeps_nothing(tmp_path: Path) -> None:
    state = tmp_path / "shipmill"
    state_watch.keep_goals(watch(tmp_path, state_watch.GOALS_READ), ROWS, lambda root: state)
    state_watch.keep_goals(watch(tmp_path, state_watch.GOALS_READ), ROWS, lambda root: None)
    assert not state.exists()


def test_3920_a_record_that_cant_be_written_is_a_note(tmp_path: Path) -> None:
    state = gate_here(tmp_path)
    (state / GOALS_KEPT).mkdir()
    w = watch(tmp_path, state_watch.GOALS_READ)
    state_watch.keep_goals(w, ROWS, lambda root: state)
    assert len(w.notes) == 1 and w.notes[0].startswith("the goals' report isn't kept for status: ")
    assert (state / TICK).is_file()
