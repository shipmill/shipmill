"""What a tick launches beside its first session, and what it journals of a session's end, where no other golden
case goes (spec 173, slice 17), recorded from v0.417.0's gate. proves: S-173-23, S-173-24"""

import datetime as dt
import json
import os
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.autonomy import Hold
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.hooks import HookTest
from shipmill.host.git import Git
from shipmill.host.git import state_dir as state_of
from shipmill.plugin import Switch
from shipmill.roles import resolve
from shipmill.version import Version

from .claims_hub import FakeHub
from .test_gate import FakeClaude, bg, host
from .test_gate_claims import Raced, claimed
from .test_gate_hands import Again
from .test_gate_headless import STARTED
from .test_gate_live_launches import MINUTE, NEWEST, OTHER, running
from .test_gate_max_sessions import FIRST, NEW_ONE, NEW_TWO, SECOND, checkout, headless, one_live, tick, two_live
from .test_gate_not_taken import SUMMARY, WAITING, keep
from .test_gate_precheck import Forge, prechecker
from .test_gate_verify import COMMANDS, Planner
from .test_gate_walk import INCIDENT, NOW, REPO, Source, dead_launch
from .tick_cases import gate

__all__ = ["checkout"]

BEGUN = NOW - dt.timedelta(hours=1)
OLD = dt.timedelta(days=31)  # past the 30 days a log is kept
RESULT = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.5, "result": "Done"}


def alive(pid: int) -> str:
    return STARTED


def line(action: str, at: dt.datetime, **more: object) -> dict[str, object]:
    """A line of ticks.jsonl"""
    record = {"at": at.isoformat(), "action": action, "reason": "work", "fix": None, "failing": None}
    ended: dict[str, object] = {"ended": at.isoformat(), "session": None, "item": None, "tier": None, "findings": []}
    return record | ended | more


def journalled(git: Git, *lines: Mapping[str, object]) -> Path:
    state = state_of(git)
    state.mkdir(parents=True, exist_ok=True)
    (state / "ticks.jsonl").write_text("".join(json.dumps(one) + "\n" for one in lines), encoding="utf-8")
    return state


def launched(session: object, **more: object) -> dict[str, object]:
    return line("LAUNCH", BEGUN, session=str(session), item="ISSUES NEW #5", tier=6, **more)


def log(state: Path, session: object, *events: object, written: dt.datetime) -> Path:
    path = state / "sessions" / f"{session}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    os.utime(path, (written.timestamp(), written.timestamp()))
    return path


def ends(state: Path) -> list[dict[str, Any]]:
    path = state / "sessions.jsonl"
    return [json.loads(one) for one in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


def draft(git: Git) -> Path:
    path = git.root / "tmp" / "comment.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text("a draft", encoding="utf-8")
    return path


# -- the launch


@dataclass
class Drafts(FakeClaude):
    """FakeClaude whose first session leaves a draft in the checkout as it starts"""

    git: Git | None = None

    def start(self, *args: Any, **kwargs: Any) -> int:
        if not self.started and self.git is not None:
            draft(self.git)
        return super().start(*args, **kwargs)


def test_s173_23_only_the_first_of_two_launches_clears_drafts_checks_and_stops(checkout: Git) -> None:
    before = draft(checkout)
    claude = Drafts([bg("a", "idle", "done")], git=checkout)
    planner = Planner(claude)

    decision, session = tick(
        checkout,
        Source({6: [NEW_TWO]}),
        replace(headless(2), verify=COMMANDS),
        started=alive,
        claude=claude,
        verify=planner,
    )

    assert (decision.action, session, len(claude.started)) == (Action.LAUNCH, str(FIRST), 2)
    assert before.is_file()  # the first session's own
    assert (planner.ran, len(planner.planned), claude.stopped) == (1, 1, ["a"])


def test_s173_23_a_launch_beside_a_live_session_leaves_the_drafts(checkout: Git) -> None:
    one_live(checkout, checkout.root.absolute())
    kept = draft(checkout)

    decision, _ = tick(checkout, Source({6: [NEW_ONE]}), headless(2), started=running(NEWEST))

    assert decision.action is Action.LAUNCH and kept.is_file()


def test_s173_23_the_second_launch_stops_the_finished_sessions_when_the_first_lost_its_claim(checkout: Git) -> None:
    hub, claude = Raced(), FakeClaude([bg("a", "idle", "done")])
    claimed(hub, 5)

    _, session = tick(checkout, Source({6: [NEW_TWO]}), headless(2), started=alive, claude=claude, hub=hub)

    assert (session, claude.stopped) == (str(SECOND), ["a"])


def test_s173_23_two_hand_offs_share_one_read_again(checkout: Git) -> None:
    four, five = (Finding("ISSUES", REPO, f"HANDOFF_DUE #{n}", True, (), "triage") for n in (4, 5))
    source, claude = Again({6: [four, five]}, again=[four, five]), FakeClaude()

    decision, _ = tick(checkout, source, headless(2), started=alive, claude=claude)

    assert decision.action is Action.LAUNCH and len(claude.started) == 2 and source.reads.count("tier 6") == 2


def test_s173_23_only_the_first_of_two_launches_names_the_session_that_died(checkout: Git) -> None:
    dead_launch(checkout, INCIDENT, None)

    claude = FakeClaude()

    decision, _ = tick(
        checkout,
        Source({6: [NEW_TWO]}),
        headless(2),
        started=lambda pid: None,
        claude=claude,
        now=NOW + dt.timedelta(hours=1),
    )

    assert decision.action is Action.SESSION_DEAD and len(claude.started) == 2
    assert decision.reason.count(f"session {NEWEST} ended") == 1 and "; also session " in decision.reason


def test_s173_23_a_second_launch_that_leads_names_no_death(checkout: Git) -> None:
    dead_launch(checkout, INCIDENT, None)
    hub = Raced()
    claimed(hub, 5, minutes=120)

    decision, session = tick(
        checkout,
        Source({6: [NEW_TWO]}),
        headless(2),
        started=lambda pid: None,
        hub=hub,
        now=NOW + dt.timedelta(hours=1),
    )

    assert (decision.action, session) == (Action.LAUNCH, str(SECOND)) and "#5 claimed by" in decision.reason


@dataclass
class Slow(FakeHub):
    """GitHub whose every write of a claim's commit takes 7 seconds of the tick's timer"""

    seconds: float = 0.0

    def create_commit(self, message: str, parents: Sequence[str]) -> str:
        self.seconds += 7
        return super().create_commit(message, parents)


def test_s173_23_the_seconds_a_launch_takes_to_claim_are_the_claims_phase(checkout: Git) -> None:
    hub = Slow()

    tick(checkout, Source({6: [NEW_TWO]}), headless(2), started=alive, hub=hub, timer=lambda: hub.seconds)

    record = json.loads((state_of(checkout) / "tick.json").read_text(encoding="utf-8"))
    assert record["phases"]["claims"] == 14  # a commit for each of the two launches


def test_s173_23_a_launch_lost_to_a_claim_leaves_the_pre_check_wanting_a_walk(checkout: Git) -> None:
    hub, forge = Raced(), Forge()
    claimed(hub, 5)

    decision, session = tick(
        checkout, Source({6: [NEW_ONE]}), headless(1), started=alive, hub=hub, precheck=prechecker(forge)
    )

    assert (decision.action, session) == (Action.QUIET, None)


def test_s173_23_a_launch_at_max_sessions_1_keeps_what_gate_json_held_beside_the_newest(checkout: Git) -> None:
    two_live(checkout, checkout.root.absolute())
    for session in (NEWEST, OTHER):
        log(state_of(checkout), session, RESULT, written=NOW - 5 * MINUTE)

    decision, _ = tick(checkout, Source({6: [NEW_ONE]}), headless(1), started=lambda pid: None)

    assert decision.action is Action.LAUNCH


def test_s173_23_a_session_whose_process_start_is_unread_waited_to_the_ticks_end(checkout: Git) -> None:
    clock: Iterator[dt.datetime] = iter([NOW + k * MINUTE for k in range(1, 20)])

    decision, _ = tick(
        checkout, Source({6: [NEW_ONE]}), headless(1), started=lambda pid: None, clock=lambda: next(clock)
    )

    assert decision.action is Action.LAUNCH


# -- the journal


def test_s173_24_a_sessions_end_is_its_last_result_from_its_own_start(checkout: Git) -> None:
    start, written = BEGUN + 5 * MINUTE, NOW - 5 * MINUTE
    state = journalled(checkout, launched(NEWEST, starts={str(NEWEST): start.isoformat()}))
    last = RESULT | {"total_cost_usd": 2.5, "result": "\n## " + "word " * 60}
    log(state, NEWEST, RESULT | {"subtype": "error_max_turns"}, last, written=written)

    decision, _ = tick(checkout, Source({}), headless(1), started=lambda pid: None)

    [end] = ends(state)
    assert decision.history_error is None
    assert (end["subtype"], end["cost_usd"], end["seconds"]) == ("success", 2.5, 50 * 60)
    assert len(end["summary"]) == 200 and end["summary"].endswith("…")


@pytest.mark.parametrize("wrong", [{"subtype": 5}, {"total_cost_usd": "2"}, {"is_error": "no"}, {"result": 5}])
def test_s173_24_a_malformed_result_is_the_history_error_alone(checkout: Git, wrong: dict[str, object]) -> None:
    state = journalled(checkout, launched(NEWEST))
    log(state, NEWEST, RESULT | wrong, written=NOW - 5 * MINUTE)

    decision, _ = tick(checkout, Source({}), headless(1), started=lambda pid: None)

    assert decision.action is Action.QUIET and decision.history_error is not None and ends(state) == []


def test_s173_24_a_session_a_stalled_tick_named_ended_stopped(checkout: Git) -> None:
    waited = {"session": str(NEWEST), "minutes": 40, "log_grew": 40}
    state = journalled(checkout, launched(NEWEST), line("STALLED", NOW - 10 * MINUTE, running=waited))
    log(state, NEWEST, RESULT, written=NOW - 12 * MINUTE)

    decision, _ = tick(checkout, Source({}), headless(1), started=lambda pid: None)

    assert decision.history_error is None and [end["end"] for end in ends(state)] == ["stopped"]


def test_s173_24_a_session_gate_json_says_was_stopped_ended_stopped(checkout: Git) -> None:
    one_live(checkout, checkout.root.absolute())
    state = journalled(checkout, launched(NEWEST))
    path = state / "gate.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(held | {"stopped": (NOW - 10 * MINUTE).isoformat()}), encoding="utf-8")
    log(state, NEWEST, RESULT, written=NOW - 12 * MINUTE)

    tick(checkout, Source({}), headless(1), started=lambda pid: None)

    assert [end["end"] for end in ends(state)] == ["stopped"]


def test_s173_24_a_tick_whose_hooks_fail_still_journals_an_end(checkout: Git) -> None:
    state = journalled(checkout, launched(OTHER))
    log(state, OTHER, RESULT, written=NOW - 12 * MINUTE)

    decision, _ = tick(
        checkout,
        Source({6: [NEW_ONE]}),
        headless(1),
        started=lambda pid: None,
        hooks=lambda: HookTest("the hook refused nothing", "update the plugin", "self-test: failed"),
    )

    assert decision.action is Action.HOOKS_FAILED and [end["session"] for end in ends(state)] == [str(OTHER)]


def test_s173_24_an_old_log_stays_while_handed_json_names_its_session(checkout: Git) -> None:
    state = journalled(checkout)
    hand = {"session": str(OTHER), "at": (NOW - MINUTE).isoformat()}
    (state / "handed.json").write_text(json.dumps({"ISSUES NEW #5": hand}), encoding="utf-8")
    named, stale = (log(state, one, RESULT, written=NOW - OLD) for one in (OTHER, NEWEST))

    decision, _ = tick(checkout, Source({6: [NEW_ONE]}), headless(1), started=lambda pid: None)

    assert decision.action is Action.UNCHANGED and named.is_file() and not stale.exists()


# -- the record


def test_s173_24_a_tick_that_fails_after_a_switch_records_it(checkout: Git) -> None:
    switched = Switch(Version.parse("9000.0.0"), Version.parse("9000.1.0"))

    @dataclass
    class Unread(Source):
        def tier(self, number: int, changes: Any) -> list[Finding]:
            raise ReleaseError(f"tier {number} could not be read")

    with pytest.raises(ReleaseError, match="could not be read"):
        tick(checkout, Unread({}), headless(1), started=alive, switched=switched)

    record = json.loads((state_of(checkout) / "tick.json").read_text(encoding="utf-8"))
    assert record["action"] == "ERROR" and record["switched"]["to"] == "9000.1.0"


def test_s173_24_an_unchanged_tick_names_what_waits_too(checkout: Git) -> None:
    ended: dict[str, Any] = {"started": lambda pid: None, "roles": resolve}
    tick(checkout, Source({6: [NEW_ONE]}), headless(1), **ended)
    log(state_of(checkout), FIRST, RESULT, written=NOW + 2 * MINUTE)
    keep(checkout, WAITING, NOW + 5 * MINUTE)

    decision, _ = tick(checkout, Source({6: [NEW_ONE]}), headless(1), now=NOW + 5 * MINUTE, walk_now=True, **ended)

    assert decision.action is Action.UNCHANGED and f"; waiting: {SUMMARY}" in decision.reason


# -- the prune


def pruned(git: Git, text: str | None, prune: Any) -> dict[str, Any] | None:
    """prune.json after a tick that found text there"""
    state = state_of(git)
    state.mkdir(parents=True, exist_ok=True)
    path = state / "prune.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    agents = headless(1)
    decision, *_ = gate(git, REPO, lambda: agents, FakeClaude(), lambda _: Source({}), NOW, Hold, prune, login=host)
    assert decision.action is Action.QUIET and decision.prune is not None and decision.prune.error is not None
    try:
        found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return found


def fails(now: dt.datetime, dry_run: bool) -> list[Any]:
    raise ReleaseError("git worktree list failed")


def test_s173_24_a_prune_failing_again_keeps_when_it_began(checkout: Git) -> None:
    since = (NOW - dt.timedelta(days=2)).isoformat()
    last = {"at": since, "ok": False, "error": "it failed", "failing_since": since, "removed": 0}

    found = pruned(checkout, json.dumps(last), fails)

    assert found is not None and found["failing_since"] == since


def test_s173_24_a_malformed_prune_json_is_the_prunes_error_and_stays(checkout: Git) -> None:
    assert pruned(checkout, "{", fails) is None
