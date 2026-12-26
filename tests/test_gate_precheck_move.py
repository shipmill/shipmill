"""Spec 138, part 6 (#2635): a pre-check move runs the change check on the same tick, with no
--every window; a tick that didn't settle keeps the reads it started with; precheck.json keeps no
pending, tried or writer, and no tick makes D-146's attribution read; a LAUNCH tick's seen ready
time is its at; the docs say so"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill import history
from shipmill.agents import WriteAs
from shipmill.domain.gate.gate_records import Action, PrecheckRun
from shipmill.domain.gate.precheck import WHY_MOVED
from shipmill.domain.gate.walk_records import CURSOR_OVERLAP
from shipmill.errors import ReleaseError
from shipmill.host.git import Git, state_dir
from shipmill.store.gate_records import TICK, precheck_run_of
from shipmill.store.precheck import PRECHECK

from .old_tick import load_tick
from .test_gate import HOST, checkout
from .test_gate_precheck import Failing, Forge, Holds, at, first, kept, paths, stamp, stopped_by, tick
from .test_gate_walk import INCIDENT, NOW, REPO, Source, cfg
from .test_history import journal

__all__ = ["checkout"]  # the fixture, imported for the tests below

ATTRIBUTION = f"repos/{REPO}/issues/comments?sort=updated&direction=desc&per_page=1"  # D-146's read
GONE = ("pending", "tried", "writer")  # precheck.json's keys before spec 138
ROOT = Path(__file__).resolve().parents[1]


# -- S-138-12: a move runs the change check on that tick


@pytest.mark.parametrize("minute", [1, 4, 14])
def test_s138_12_a_move_runs_the_change_check_on_that_tick_whatever_checked_says(checkout: Git, minute: int) -> None:
    source, forge, holds = Source(), Forge(), Holds()
    first(checkout, source, forge, holds)  # checked at NOW
    forge.head = "h2"
    decision = tick(checkout, source, forge, at(minute), holds)
    assert source.reads[0] == "changes" and holds.calls == 2  # the hold read first (S-103-7), then the check
    assert kept(checkout)["checked"] == at(minute).isoformat()
    assert decision.walk is not None and decision.walk.precheck is not None
    assert decision.walk.precheck.why == (WHY_MOVED,)


def test_s138_12_a_move_on_every_tick_runs_one_change_check_a_tick_and_no_tick_waits(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    for minute in range(1, 16):
        forge.updated(at(minute))
        decision = tick(checkout, source, forge, at(minute))
        assert source.reads.count("changes") == 1, minute
        assert "change seen at" not in decision.reason and "--every" not in decision.reason
        source.reads.clear()


def test_s138_12_an_unchanged_pre_check_still_runs_no_change_check(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    decision = tick(checkout, source, forge, at(1))
    cursor = (NOW - CURSOR_OVERLAP).isoformat(timespec="minutes")
    assert (decision.action, decision.reason) == (Action.QUIET, f"no change since {cursor}; pre-check unchanged")
    assert source.reads == []


# -- S-138-13: a tick that didn't settle leaves the move to the next


def test_s138_13_a_change_check_whose_reads_failed_leaves_the_move_for_the_next_tick(checkout: Git) -> None:
    source, forge = Failing(), Forge()
    first(checkout, source, forge)
    started = kept(checkout)["reads"]
    forge.updated(at(3))
    source.fail = True
    with pytest.raises(ReleaseError, match="graphql failed"):
        tick(checkout, source, forge, at(5))
    assert kept(checkout)["reads"] == started  # the reads the tick started with
    source.fail = False
    tick(checkout, source, forge, at(6))  # the same move, read again
    assert source.reads[0] == "changes"
    assert kept(checkout)["checked"] == at(6).isoformat() and kept(checkout)["reads"] != started
    source.reads.clear()
    tick(checkout, source, forge, at(7))  # settled: every answer 304
    assert source.reads == []


def test_s138_13_a_walk_stopped_before_it_settled_leaves_the_move_for_the_next_tick(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    started = kept(checkout)["reads"]
    forge.head = "h2"
    source.tiers[1], source.signature = [INCIDENT], "s2"
    stopped = tick(checkout, source, forge, at(5), **stopped_by("HOOKS_FAILED", checkout, passing=False))
    assert stopped.action is Action.HOOKS_FAILED and source.reads[0] == "changes"
    assert kept(checkout)["reads"] == started
    source.reads.clear()
    launched = tick(checkout, source, forge, at(10), **stopped_by("HOOKS_FAILED", checkout, passing=True))
    assert launched.action is Action.LAUNCH and source.reads[0] == "changes"
    assert launched.walk is not None and launched.walk.precheck is not None
    assert launched.walk.precheck.moved == (paths()[1],)  # the head read, moved against the kept reads


# -- S-138-14: no attribution read; precheck.json without pending, tried, writer; no due


def test_s138_14_no_tick_makes_the_attribution_read(checkout: Git) -> None:
    source, forge = Source(), Forge()
    tick(checkout, source, forge, NOW, agents=cfg(identity=WriteAs.HOST))
    forge.updated(at(3))
    forge.comment = (1, stamp(at(3)), "bob", "OWNER")  # a trusted person's comment, D-146's case
    tick(checkout, source, forge, at(3), agents=cfg(identity=WriteAs.HOST))
    forge.updated(at(4))
    forge.comment = (1, stamp(at(4)), HOST, "OWNER")  # the gate's own writer's
    tick(checkout, source, forge, at(4), agents=cfg(identity=WriteAs.HOST))
    assert ATTRIBUTION not in forge.requests
    assert source.reads.count("changes") == 3


def test_s138_14_precheck_json_saves_no_pending_tried_or_writer(checkout: Git) -> None:
    source, forge = Source(), Forge()
    tick(checkout, source, forge, NOW, agents=cfg(identity=WriteAs.HOST))
    assert not set(GONE) & set(kept(checkout))
    forge.head = "h2"
    tick(checkout, source, forge, at(5), **stopped_by("HOOKS_FAILED", checkout, passing=False))  # unsettled
    assert not set(GONE) & set(kept(checkout))


def test_s138_14_a_precheck_json_written_with_them_loads_and_the_next_save_drops_them(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    old = kept(checkout) | {"tried": NOW.isoformat(), "pending": at(1).isoformat(), "writer": HOST}
    (state_dir(checkout) / PRECHECK).write_text(json.dumps(old))
    decision = tick(checkout, source, forge, at(5))  # no malformed error; a pending move no longer runs it
    assert decision.action is Action.QUIET and source.reads == []
    assert not set(GONE) & set(kept(checkout))


def test_s138_14_tick_json_has_no_due_and_why_never_names_pending(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    forge.head = "h2"
    tick(checkout, source, forge, at(5))
    found = json.loads((state_dir(checkout) / TICK).read_text())
    assert "due" not in found["precheck"] and "pending" not in found["precheck"]["why"]
    tick(checkout, source, forge, at(6))
    quiet = json.loads((state_dir(checkout) / TICK).read_text())
    assert "due" not in quiet["precheck"] and "why" not in quiet["precheck"]
    record = load_tick(state_dir(checkout) / TICK)
    assert record is not None and record.precheck is not None


def test_s138_14_a_tick_line_written_with_due_reads_as_before() -> None:
    old = {"moved": ["a"], "requests": 5, "not_modified": 4, "due": NOW.isoformat()}
    assert precheck_run_of(old) == PrecheckRun(("a",), 5, 4)
    assert precheck_run_of(old | {"due": None}) == PrecheckRun(("a",), 5, 4)
    with pytest.raises(ValueError, match="soon"):  # malformed as before
        precheck_run_of(old | {"due": "soon"})
    assert PrecheckRun(("a",), 5, 4, ("moved",)).record() == {
        "moved": ["a"],
        "requests": 5,
        "not_modified": 4,
        "why": ["moved"],
    }


# -- S-138-16: a LAUNCH tick's seen ready time is its at


def test_s138_16_a_launch_ticks_seen_ready_time_is_the_ticks_at(checkout: Git) -> None:
    source, forge = Source(), Forge()
    tick(checkout, source, forge, NOW, clock=lambda: NOW)  # the first: it checks, with nothing to hand
    forge.head = "h2"
    source.tiers[1], source.signature = [INCIDENT], "moved"
    ended = at(5) + dt.timedelta(seconds=30)
    decision = tick(checkout, source, forge, at(5), clock=lambda: ended)
    assert decision.action is Action.LAUNCH
    line: dict[str, Any] = journal(state_dir(checkout))[-1]
    # an interactive launch has no process start: it counts to its tick's end
    assert [(w["subject"], w["ready"], w["from"], w["seconds"]) for w in line[history.WAITS]] == [
        (None, at(5).isoformat(), "seen", 30)
    ]


# -- S-138-17: the docs


DOCS = (
    ("skills", "shipmill-setup", "SKILL.md"),
    ("skills", "github-ship-watch", "SKILL.md"),
    ("docs", "install.md"),
    ("docs", "gate-walk.md"),
)


@pytest.mark.parametrize("doc", DOCS, ids=["/".join(d) for d in DOCS])
def test_s138_17_the_docs_say_a_move_runs_the_change_check_on_the_same_tick(doc: tuple[str, ...]) -> None:
    text = " ".join(ROOT.joinpath(*doc).read_text(encoding="utf-8").split())
    assert "a pre-check move runs the change check on the same tick" in text
    for wait in (
        "at most once in any `--every` minutes",
        "at most once every `--every` minutes",
        "change seen at",
        "once `--every` is due",
        "a move is pending",
        "trusted person's comment while no session",
        "`--every` (5 to 1440, default 15)",
        "launchd <owner/repo> --every",
    ):
        assert wait not in text, wait
