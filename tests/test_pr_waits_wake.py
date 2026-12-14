"""Spec 137: a pull request subject's hand ends when every item its strict Depends on lines name
closed after the hand, or when a push to it finished its checks after its session ended ok;
otherwise it holds for retry_hours and is read idle as before (S-137-7 to S-137-14)"""

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.autonomy import Autonomy
from shipmill.findings import Finding
from shipmill.gate import Action, Decision, cleared_pulls, state_dir, tick_walk
from shipmill.gitrepo import Git
from shipmill.model import ItemRef
from shipmill.walk import (
    CURSOR,
    CURSOR_OVERLAP,
    HAND_EXTRA,
    HAND_KEYS,
    HANDED,
    PULL_KEYS,
    Changes,
    Cursor,
    End,
    Hand,
    Handed,
    Head,
    Live,
    Pull,
    Swept,
    WaitedItem,
    walk,
)

from .test_chains import Forge, link
from .test_chains import ch as ch  # noqa: F401  (the fixture)
from .test_gate import checkout
from .test_gate_parked_holds import pr
from .test_gate_walk import NOW, REPO, Source, cfg, handed, tick
from .test_shipmill_link import unlink
from .test_status_picture import checked, facts, gate, job

__all__ = ["checkout"]  # the fixture, imported for the tests below

OLD = "a" * 40  # the head the hand recorded
NEW = "b" * 40  # a head pushed after it
RETRY = dt.timedelta(hours=24)
WITHIN = NOW - dt.timedelta(hours=2)  # a hand within retry_hours
BEFORE = NOW - dt.timedelta(hours=25)  # a hand past them
UPSTREAM = ItemRef("o/lib", 12)
OWN = ItemRef(REPO, 40)  # an issue, or a merged pull request, of the gate's own repo
OPENED = Finding("PRS_OPEN", REPO, "#4", False, ((4, OLD),), "land")


@dataclass
class Bodies(Source):
    """A state read whose change check lists pull request #4 with this body and head, updated
    before every hand below unless told otherwise"""

    body: str = "Depends on o/lib#12 and #40"
    head: Head = field(default_factory=lambda: Head(OLD, "SUCCESS"))
    pull_updated: dt.datetime = BEFORE - dt.timedelta(hours=1)

    def changes(self, since: dt.datetime | None) -> Changes:
        self.reads.append("changes")
        pulls = {4: Pull(self.head, self.pull_updated)}
        return Changes(self.signature, self.updated, tag=self.tag, known={"prs": [pr(4, self.body)]}, pulls=pulls)


def seed(git: Git, hand: Hand) -> None:
    Handed({"PRS_OPEN #4": hand}).save(state_dir(git) / HANDED)


def closed(at: dt.datetime) -> WaitedItem:
    return WaitedItem(at, True, at)


def source(*, items: dict[ItemRef, WaitedItem] | None = None, **keys: Any) -> Bodies:
    found = Bodies({3: [OPENED]}, **keys)
    found.items |= items or {}
    return found


def run(git: Git, hand: Hand, found: Bodies) -> Decision:
    seed(git, hand)
    return tick(git, found, NOW, cfg(sweep_hours=48))


def ok(at: dt.datetime, head: str = OLD) -> Hand:
    return Hand("s0", at, Head(head, "SUCCESS"), ended=End.OK)


def again(at: dt.datetime) -> str:
    return (at + RETRY).isoformat(timespec="minutes")


# -- S-137-7, S-137-8, S-137-9: the wake when the wait clears


@pytest.mark.parametrize("body", ["Depends on o/lib#12 and #40", "Depends on #40"], ids=["two-items", "one-item"])
def test_s137_7_a_hand_within_retry_hours_ends_once_every_waited_item_closed_after_it(checkout: Git, body: str) -> None:
    items = {UPSTREAM: closed(WITHIN - dt.timedelta(hours=1)), OWN: closed(WITHIN + dt.timedelta(minutes=30))}
    decision = run(checkout, ok(WITHIN), source(body=body, items=items))
    assert decision.action is Action.LAUNCH
    assert handed(checkout)["PRS_OPEN #4"] == {"session": "s1", "at": NOW.isoformat(), "head": OLD, "rollup": "SUCCESS"}


@pytest.mark.parametrize(
    "items",
    [
        {UPSTREAM: closed(WITHIN + dt.timedelta(minutes=30)), OWN: WaitedItem(NOW, False)},  # one still open
        {UPSTREAM: closed(WITHIN + dt.timedelta(minutes=30))},  # one GitHub answered null for
    ],
    ids=["one-open", "one-unread"],
)
def test_s137_7_a_hand_whose_lines_still_name_an_item_not_read_closed_holds(
    checkout: Git, items: dict[ItemRef, WaitedItem]
) -> None:
    decision = run(checkout, ok(WITHIN), source(items=items))
    assert decision.action is Action.UNCHANGED
    assert f"retried after {again(WITHIN)}; read" in decision.reason
    assert handed(checkout)["PRS_OPEN #4"]["session"] == "s0"


def test_s137_7_cleared_pulls_reads_the_latest_close_of_open_non_draft_pull_requests_lines() -> None:
    late, early = NOW - dt.timedelta(hours=1), NOW - dt.timedelta(hours=3)
    read = {UPSTREAM: closed(early), OWN: closed(late), ItemRef("x/y", 7): WaitedItem(NOW, False)}
    prs = [pr(4, "Depends on o/lib#12 and #40"), pr(5, "Depends on o/lib#12, x/y#7"), pr(6, "No line")]
    prs += [pr(7, "Depends on #40", draft=True), pr(8, "Depends on #40", fork=True), pr(9, "Depends on #4")]
    pulls = {int(p["number"]): Pull(Head(OLD, "SUCCESS"), NOW) for p in prs}
    # #5 names an open item, #6 none, #7 is a draft, #8 a fork's (D-16), #9 an open pull request the check lists
    assert cleared_pulls(Changes("sig", known={"prs": prs}, pulls=pulls), REPO, read) == {4: late}


def test_s153_8_a_line_naming_hash_zero_names_no_close_as_on_main() -> None:
    # a #0 is a name held_items leaves out, so it names no close (S-137-7), though no ItemRef holds it
    read = {UPSTREAM: closed(NOW - dt.timedelta(hours=3))}
    prs = [pr(4, "Depends on o/lib#12 and #0"), pr(5, "Depends on #0")]
    pulls = {int(p["number"]): Pull(Head(OLD, "SUCCESS"), NOW) for p in prs}
    assert cleared_pulls(Changes("sig", known={"prs": prs}, pulls=pulls), REPO, read) == {}


@pytest.mark.parametrize("idle", [False, True], ids=["unmarked", "marked-idle-before-the-close"])
def test_s137_8_a_hand_past_retry_hours_reading_idle_is_handed_once_its_items_closed_after_it(
    checkout: Git, idle: bool
) -> None:
    items = {UPSTREAM: closed(BEFORE + dt.timedelta(hours=1)), OWN: closed(BEFORE - dt.timedelta(hours=1))}
    hand = Hand("s0", BEFORE, Head(OLD, "SUCCESS"), idle=idle, ended=End.OK)
    decision = run(checkout, hand, source(items=items))
    assert decision.action is Action.LAUNCH
    assert handed(checkout)["PRS_OPEN #4"] == {"session": "s1", "at": NOW.isoformat(), "head": OLD, "rollup": "SUCCESS"}


def test_s137_8_without_that_close_the_same_subject_reads_idle(checkout: Git) -> None:
    items = {UPSTREAM: closed(BEFORE - dt.timedelta(hours=2)), OWN: closed(BEFORE - dt.timedelta(hours=1))}
    decision = run(checkout, ok(BEFORE), source(items=items))
    assert decision.action is Action.UNCHANGED and "which wrote nothing on it; it waits for a change" in decision.reason
    assert handed(checkout)["PRS_OPEN #4"]["idle"] is True


@pytest.mark.parametrize(("at", "idle"), [(WITHIN, False), (BEFORE, True)], ids=["within", "past"])
def test_s137_9_items_closed_before_the_hand_change_nothing(checkout: Git, at: dt.datetime, idle: bool) -> None:
    items = {UPSTREAM: closed(at - dt.timedelta(hours=2)), OWN: closed(at - dt.timedelta(minutes=1))}
    decision = run(checkout, ok(at), source(items=items))
    assert decision.action is Action.UNCHANGED
    if idle:
        assert "which wrote nothing on it" in decision.reason
        assert handed(checkout)["PRS_OPEN #4"]["idle"] is True
    else:
        assert f"retried after {again(at)}; read" in decision.reason
        assert "idle" not in handed(checkout)["PRS_OPEN #4"]


# -- S-137-10, S-137-11, S-137-12: the review after a push


def pushed(rollup: str | None) -> Bodies:
    """#4 with no Depends on line, pushed to NEW since its hand, updated after it"""
    return source(body="", head=Head(NEW, rollup), pull_updated=NOW - dt.timedelta(minutes=30))


@pytest.mark.parametrize("rollup", ["SUCCESS", "FAILURE", "ERROR"])
def test_s137_10_a_new_head_whose_checks_finished_after_an_ok_end_is_handed(checkout: Git, rollup: str) -> None:
    decision = run(checkout, ok(WITHIN), pushed(rollup))
    assert decision.action is Action.LAUNCH
    assert handed(checkout)["PRS_OPEN #4"] == {"session": "s1", "at": NOW.isoformat(), "head": NEW, "rollup": rollup}


def test_s137_10_the_tick_recording_its_ok_end_is_a_change_once(tmp_path: Path) -> None:
    """At max_sessions above 1 the checks' own change may be read while the session still ran:
    the tick that records its ok end walks, and hands it"""
    Handed({"PRS_OPEN #4": Hand("s0", WITHIN, Head(OLD, "SUCCESS"))}).save(tmp_path / HANDED)
    Cursor(NOW - CURSOR_OVERLAP, "sig").save(tmp_path / CURSOR)

    def ticked(ended: End | None) -> Decision:
        found = tick_walk(
            pushed("SUCCESS"),
            tmp_path,
            (),
            None,
            None,
            False,
            NOW,
            RETRY,
            48,
            Autonomy.PROPOSE,
            ends=lambda session: ended,
            repo=REPO,
        )
        return found.decision

    unended = ticked(None)
    assert unended.walk is not None and not unended.walk.change and unended.action is Action.UNCHANGED
    done = ticked(End.OK)
    assert done.walk is not None and done.walk.change and done.action is Action.LAUNCH


@pytest.mark.parametrize("rollup", ["PENDING", "EXPECTED", None])
def test_s137_11_a_new_head_whose_checks_run_holds_and_the_line_names_it(checkout: Git, rollup: str | None) -> None:
    decision = run(checkout, ok(WITHIN), pushed(rollup))
    assert decision.action is Action.UNCHANGED
    when = again(WITHIN)
    assert f"; retried after {when} (or once the checks on {NEW[:7]} finish); read tiers" in decision.reason
    assert handed(checkout)["PRS_OPEN #4"]["session"] == "s0"
    line = f"UNCHANGED: {decision.reason}"
    assert f"  gate           cooldown: same findings, retry {when}, launchd every 15 min" in checked(
        facts(gate=gate(job=job(last=line)))
    )


@pytest.mark.parametrize(
    "hand",
    [
        Hand("s0", WITHIN, Head(OLD, "SUCCESS")),  # still running, or an end not read
        Hand("s0", WITHIN, Head(OLD, "SUCCESS"), ended=End.ERROR, errors=1, until=NOW + dt.timedelta(minutes=10)),
        *(Hand("s0", WITHIN, Head(OLD, "SUCCESS"), ended=e) for e in (End.LIMIT, End.AUTH, End.GITHUB_LIMIT, End.DISK)),
    ],
    ids=["running", "error", "limit", "auth", "github_limit", "disk"],
)
def test_s137_12_a_session_running_or_not_ended_ok_is_not_handed_by_its_new_head(checkout: Git, hand: Hand) -> None:
    decision = run(checkout, hand, pushed("SUCCESS"))
    assert decision.action is Action.UNCHANGED
    assert "or once the checks" not in decision.reason
    assert handed(checkout)["PRS_OPEN #4"]["session"] == "s0"


def test_s137_12_a_live_sessions_subject_is_not_handed_by_its_new_head() -> None:
    hands = Handed({"PRS_OPEN #4": ok(WITHIN)})
    changes = Changes("sig", pulls={4: Pull(Head(NEW, "SUCCESS"), NOW)})
    found = walk(
        Source({3: [OPENED]}),
        changes,
        Swept(NOW, (), None),
        hands,
        NOW,
        RETRY,
        True,
        live=Live({"s0": WITHIN}, numbers={4: "s0"}),
        cleared={4: NOW - dt.timedelta(minutes=5)},
    )
    assert found.item is None and found.taken == OPENED


# -- S-137-13: neither, as before


@pytest.mark.parametrize(("at", "idle"), [(WITHIN, False), (BEFORE, True)], ids=["within", "past"])
def test_s137_13_a_hand_with_its_head_and_no_item_closed_after_it_holds_then_reads_idle(
    checkout: Git, at: dt.datetime, idle: bool
) -> None:
    decision = run(checkout, ok(at), source(body="", head=Head(OLD, "SUCCESS")))
    assert decision.action is Action.UNCHANGED
    assert "or once the checks" not in decision.reason
    if idle:
        assert "which wrote nothing on it; it waits for a change" in decision.reason
    else:
        assert f"retried after {again(at)}; read" in decision.reason
    assert handed(checkout)["PRS_OPEN #4"].get("idle", False) is idle


# -- S-137-14: nothing new is stored, and no label is written


def test_s137_14_handed_json_gains_no_key_or_field(checkout: Git) -> None:
    assert {
        "session",
        "at",
        "head",
        "rollup",
        "idle",
        "waits",
        "wake",
        "ended",
        "errors",
        "until",
    } == HAND_KEYS | PULL_KEYS | HAND_EXTRA
    items = {UPSTREAM: closed(WITHIN + dt.timedelta(minutes=5)), OWN: closed(WITHIN + dt.timedelta(minutes=5))}
    assert run(checkout, ok(WITHIN), source(items=items)).action is Action.LAUNCH
    stored = json.loads((state_dir(checkout) / HANDED).read_text())
    assert list(stored) == ["PRS_OPEN #4"] and set(stored["PRS_OPEN #4"]) == {"session", "at", "head", "rollup"}


def test_s137_14_link_and_unlink_write_no_label_on_a_pull_request(ch: ModuleType) -> None:
    forge = Forge(ch)
    forge.add("o/r#21", "Body", kind="PullRequest")
    forge.add("o/r#25", kind="PullRequest")
    assert link(ch, forge, "o/r#21", "--blocked-by", "o/r#25") == 0
    assert unlink(ch, forge, "o/r#21", "--blocked-by", "o/r#25") == 0
    assert forge.labelled("o/r#21") == set() and forge.labelled("o/r#25") == set()
    assert all(w in ("PATCH", "comment") for w in forge.writes())
