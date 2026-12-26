"""Spec 103, Part 1: a gate tick first runs a cheap pre-check, conditional REST reads each
reduced to a digest, and runs the GraphQL change check only on a move, a change due on the
gate's side (the sweep the floor), or, while the last change check found a wait on another
repo's item, 60 minutes after it (#2483), on the tick that sees it (spec 138). A fake forge answers
the pre-check's reads with ETags and counts them; the fake source of test_gate_walk logs the
change check and every tier read, each a GraphQL request or a watch_state.py run"""

import datetime as dt
import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.agents import AgentsConfig, Mode
from shipmill.autonomy import Hold
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.credential_pause import LOGIN
from shipmill.domain.gate.credential_pause import CredentialPause as Pause
from shipmill.domain.gate.gate_records import End, Flight, Hand, Handed, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.host_pause import HostPause
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.walk_records import CURSOR_OVERLAP, SweepFailed, Swept
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.forge import precheck
from shipmill.gate import (
    TICK,
    Action,
    Decision,
    Prechecker,
    load_tick,
    state_dir,
    tick_record,
)
from shipmill.host.git import Git
from shipmill.model import ItemRef
from shipmill.store.credential_pauses import save_pause
from shipmill.store.gate_records import HANDED, save_handed
from shipmill.store.host_pause import HostSeams, save_host_pause
from shipmill.store.precheck import PRECHECK
from shipmill.store.walk_records import CURSOR, SWEEP, SWEEP_FAILED, save_sweep_failed, save_swept

from .test_gate import NO_PRUNE, FakeClaude, checkout, host
from .test_gate_parked_holds import BEFORE, HEAD, SHA, Bodies
from .test_gate_parked_holds import pr as parked_pr
from .test_gate_probe import Probe
from .test_gate_walk import INCIDENT, NOW, ONE, REPO, Source, cfg, dead_launch
from .test_hooks_selftest import BROKEN, PASSED, FakeSelfTest
from .tick_cases import gate

__all__ = ["checkout"]  # the fixture, imported for the tests below

WORKFLOW = "release.yml"
MINUTE = dt.timedelta(minutes=1)


def never(now: dt.datetime) -> bool:
    return False


def at(minutes: float) -> dt.datetime:
    return NOW + dt.timedelta(minutes=minutes)


def stamp(moment: dt.datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Forge:
    """GitHub's REST answers to the pre-check: an ETag over each body (plus salt, a new ETag
    over the same content), a 304 when If-None-Match names it; failing names the reads that
    answer 500. requests logs each read's path"""

    issue: tuple[int, str] = (1, "2026-10-27T11:00:00Z")
    head: str = "h1"
    release: str | None = "v1.0.0"
    workflow: list[tuple[int, str, str | None]] = field(default_factory=lambda: [(10, "completed", "success")])
    runs: list[tuple[int, str, str | None]] = field(default_factory=lambda: [(11, "completed", "success")])
    total: int = 1
    salt: str = ""
    failing: set[str] = field(default_factory=set)
    requests: list[str] = field(default_factory=list)
    # the attribution read's newest comment (#2209): its item, updated_at, login, author_association
    comment: tuple[int, str, str, str] | None = None
    garbled: bool = False  # the attribution read answers 200 with a body that isn't its JSON

    def body(self, path: str) -> tuple[int, Any]:
        def listed(runs: Sequence[tuple[int, str, str | None]]) -> list[dict[str, Any]]:
            return [{"id": i, "status": s, "conclusion": c, "name": "x"} for i, s, c in runs]

        if "/issues/comments?" in path:
            if self.garbled:
                return 200, {"message": "not a list"}
            if self.comment is None:
                return 200, []
            number, updated, login, association = self.comment
            url = f"https://api.github.com/repos/{REPO}/issues/{number}"
            found = {"issue_url": url, "updated_at": updated, "user": {"login": login}}
            return 200, [{**found, "author_association": association, "body": "an answer"}]
        if "/issues?" in path:
            number, updated = self.issue
            return 200, [{"number": number, "updated_at": updated, "title": "t"}]
        if "/git/ref/heads/" in path:
            return 200, {"ref": "refs/heads/main", "object": {"sha": self.head}}
        if path.endswith("releases/latest"):
            return (404, {"message": "Not Found"}) if self.release is None else (200, {"tag_name": self.release})
        if "/actions/workflows/" in path:
            return 200, {"total_count": 99, "workflow_runs": listed(self.workflow)}
        return 200, {"total_count": self.total, "workflow_runs": listed(self.runs)}

    def __call__(self, path: str, etag: str | None) -> tuple[int, str | None, str]:
        self.requests.append(path)
        if any(f in path for f in self.failing):
            return 500, None, '{"message": "Server Error"}'
        status, found = self.body(path)
        text = json.dumps(found)
        tag = f'W/"{hashlib.sha256(text.encode()).hexdigest()[:12]}{self.salt}"'
        if status == 200 and etag == tag:
            return 304, tag, ""
        return status, tag, text

    def updated(self, moment: dt.datetime, number: int = 1) -> None:
        self.issue = (number, stamp(moment))


@dataclass
class Holds:
    """The hold read: the open shipmill-hold issues, and how many times it was read"""

    issues: list[str] = field(default_factory=list)
    calls: int = 0

    def __call__(self) -> Hold:
        self.calls += 1
        return Hold(tuple(self.issues))


def prechecker(forge: Forge, queued: Any = never) -> Prechecker:
    return Prechecker(forge, lambda: (WORKFLOW,), lambda: "main", queued)


def tick(
    git: Git,
    source: Source,
    forge: Forge,
    now: dt.datetime,
    holds: Holds | None = None,
    agents: AgentsConfig | None = None,
    queued: Any = never,
    claude: FakeClaude | None = None,
    **flags: Any,
) -> Decision:
    decision, _, _, _ = gate(
        git,
        REPO,
        lambda: agents or cfg(),
        claude or FakeClaude(),
        lambda _: source,
        now,
        holds or Holds(),
        NO_PRUNE,
        login=host,
        started=lambda pid: None,
        new_session=lambda: ONE,
        precheck=prechecker(forge, queued),
        **flags,
    )
    return decision


def kept(git: Git) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((state_dir(git) / PRECHECK).read_text())
    return found


def paths() -> list[str]:
    found: list[str] = precheck.paths(REPO, "main", (WORKFLOW,))
    return found


def first(git: Git, source: Source, forge: Forge, holds: Holds | None = None) -> None:
    """The first tick, at NOW: no precheck.json, so it runs the change check and walks"""
    tick(git, source, forge, NOW, holds)
    assert "changes" in source.reads
    source.reads.clear()
    forge.requests.clear()


# -- what it reads


def test_s103_1_an_unchanged_pre_check_reads_nothing_else_and_is_quiet(checkout: Git) -> None:
    source, forge, holds = Source(), Forge(), Holds()
    first(checkout, source, forge, holds)
    decision = tick(checkout, source, forge, at(5), holds, refresh_checkout=True)  # no --refresh fetch either
    cursor = (NOW - CURSOR_OVERLAP).isoformat(timespec="minutes")
    assert (decision.action, decision.reason) == (Action.QUIET, f"no change since {cursor}; pre-check unchanged")
    assert source.reads == [] and holds.calls == 1  # no GraphQL: no change check, no tier, no hold read
    assert sorted(forge.requests) == sorted(paths())  # no REST request but the pre-check's, read at once (#2482)
    assert decision.walk is not None and decision.walk.precheck is not None
    assert (decision.walk.precheck.requests, decision.walk.precheck.not_modified) == (5, 5)


def test_s103_1_the_quiet_line_ends_with_what_was_in_flight_at_the_last_change_check(checkout: Git) -> None:
    @dataclass
    class Flying(Source):
        def changes(self, since: dt.datetime | None) -> Changes:
            self.reads.append("changes")
            return Changes("sig", known={"default_branch": "main"}, flight=flight)

    flight = Flight(ci=(7,))
    source, forge = Flying(), Forge()
    first(checkout, source, forge)
    assert kept(checkout)["default"] == "main"  # the default branch the change check read
    decision = tick(checkout, source, forge, at(5))
    assert decision.reason.endswith(
        "pre-check unchanged; in flight: 1 waits on CI (#7); no landed pull request in the last 10 commits;"
        " no session has ended with a result yet"
    )


MOVES: dict[str, Callable[[Forge], None]] = {
    "issue": lambda f: f.updated(at(10)),
    "head": lambda f: setattr(f, "head", "h2"),
    "release": lambda f: setattr(f, "release", "v1.1.0"),
    "watched run": lambda f: setattr(f, "workflow", [(10, "completed", "failure")]),
    "total_count": lambda f: setattr(f, "total", 2),
    "repo run": lambda f: setattr(f, "runs", [(12, "in_progress", None)]),
}
MOVED = {
    "issue": 0,
    "head": 1,
    "release": 2,
    "watched run": 3,
    "total_count": 4,
    "repo run": 4,
}


@pytest.mark.parametrize("move", list(MOVES))
def test_s103_2_each_move_runs_the_change_check_once_every_has_passed(checkout: Git, move: str) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    MOVES[move](forge)
    decision = tick(checkout, source, forge, at(15))
    assert "changes" in source.reads
    assert decision.walk is not None and decision.walk.precheck is not None
    assert decision.walk.precheck.moved == (paths()[MOVED[move]],)


def test_s103_2_a_new_release_after_none_is_a_move(checkout: Git) -> None:
    source, forge = Source(), Forge(release=None)
    first(checkout, source, forge)
    assert tick(checkout, source, forge, at(15)).reason.endswith("pre-check unchanged")  # a 404 again: no move
    forge.release = "v1.0.0"
    tick(checkout, source, forge, at(20))
    assert "changes" in source.reads


def test_s103_3_a_new_etag_over_the_same_digest_is_no_move(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    forge.salt = "x"  # another token, a header GitHub changed: 200s with the same content
    decision = tick(checkout, source, forge, at(15))
    assert decision.reason.endswith("pre-check unchanged") and source.reads == []
    assert decision.walk is not None and decision.walk.precheck is not None
    assert decision.walk.precheck.not_modified == 0 and decision.walk.precheck.moved == ()


@pytest.mark.parametrize("failing", ["/issues?", "releases/latest", "/actions/runs"])
def test_s103_3_a_failed_pre_check_read_is_a_move(checkout: Git, failing: str) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    forge.failing = {failing}
    decision = tick(checkout, source, forge, at(15))
    assert "changes" in source.reads
    assert decision.walk is not None and decision.walk.precheck is not None
    assert [p for p in decision.walk.precheck.moved if failing in p] == list(decision.walk.precheck.moved)


def test_s103_3_gh_api_i_output_reads_as_its_status_etag_and_body() -> None:
    """gh exits 1 on a 304 or a 404, so the status comes from what `gh api -i` printed"""
    ok = 'HTTP/2.0 200 OK\r\nEtag: W/"abc"\r\nX-Other: 1\r\n\r\n{"tag_name": "v1"}'
    assert precheck.parse_include(ok) == (200, 'W/"abc"', '{"tag_name": "v1"}')
    assert precheck.parse_include('HTTP/2.0 304 Not Modified\nETag: "x"\n\n') == (304, '"x"', "")
    assert precheck.parse_include("gh: not logged in")[0] == 0  # no answer: a failed read, so a move


# -- when the change check runs (spec 138 took the --every window out: tests/test_gate_precheck_move.py)


def hand_past_retry(git: Git) -> None:
    save_handed(
        state_dir(git) / HANDED, Handed({item_key(INCIDENT): Hand(GateSession("s0"), NOW - dt.timedelta(hours=25))})
    )


def sweep_due(git: Git) -> None:
    save_swept(state_dir(git) / SWEEP, Swept(NOW - dt.timedelta(hours=7), (), None))


def idle_hand_due(git: Git) -> None:
    """Spec 092 (S-092-5): an idle hand naming nothing to wait on, idle_days old, is due"""
    old = NOW - dt.timedelta(days=cfg().idle_days + 1)
    save_handed(state_dir(git) / HANDED, Handed({"PRS_OPEN #5": Hand(GateSession("s0"), old, idle=True)}))


GATE_SIDE: dict[str, Callable[[Git], None]] = {
    "no cursor.json": lambda git: (state_dir(git) / CURSOR).unlink(),
    "a hand past retry_hours": hand_past_retry,
    "an idle hand due after idle_days": idle_hand_due,
    "a dead last session": lambda git: dead_launch(git, INCIDENT, None),
    "a sweep due": sweep_due,
    "a pull request queued for the land window": lambda git: None,
}


@pytest.mark.parametrize("change", list(GATE_SIDE))
def test_s103_5_a_change_due_on_the_gates_side_is_wanted_without_a_move(checkout: Git, change: str) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    assert tick(checkout, source, forge, at(15)).reason.endswith("pre-check unchanged")  # nothing due yet
    GATE_SIDE[change](checkout)
    queued = (lambda now: True) if change.endswith("land window") else never
    tick(checkout, source, forge, at(30), agents=cfg(Mode.HEADLESS), queued=queued)
    assert "changes" in source.reads


@pytest.mark.parametrize(("failed_at", "wanted"), [(-60, True), (20, False)])
def test_s112_14_a_sweep_backing_off_is_wanted_only_once_the_back_off_passed(
    checkout: Git, failed_at: int, wanted: bool
) -> None:
    """The pre-check reads a sweep due as the tick does: at the repo's phase point and past a
    failed sweep's back-off, 30 minutes after a second failure in a row"""
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    sweep_due(checkout)
    save_sweep_failed(state_dir(checkout) / SWEEP_FAILED, SweepFailed(at(failed_at), 2, "boom"))
    tick(checkout, source, forge, at(30), agents=cfg(Mode.HEADLESS))
    assert ("changes" in source.reads) is wanted


def test_s103_5_a_quiet_gate_runs_no_change_check_on_elapsed_time_alone(checkout: Git) -> None:
    """#2483: no 60-minute floor; two hours after the last change check, with the pre-check
    unchanged and nothing due on the gate's side, the tick makes no GraphQL request"""
    source, forge, holds = Source(), Forge(), Holds()
    first(checkout, source, forge, holds)
    assert kept(checkout)["outside"] is False  # the change check found no wait on another repo's item
    decision = tick(checkout, source, forge, at(120), holds)
    assert (decision.action, decision.reason.endswith("pre-check unchanged")) == (Action.QUIET, True)
    assert source.reads == [] and holds.calls == 1 and sorted(forge.requests) == sorted(paths())  # read at once


def test_s103_5_after_two_quiet_hours_a_sweep_due_still_runs_the_change_check(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    sweep_due(checkout)  # the sweep is the floor (#2483)
    tick(checkout, source, forge, at(120), agents=cfg(Mode.HEADLESS))
    assert "changes" in source.reads


def outside_hold(git: Git) -> Bodies:
    """An open pull request that depends on another repo's item (S-092-17, S-160-23)"""
    return Bodies(prs=[parked_pr(4, ("o/lib#12",))])


def outside_wait(git: Git) -> Bodies:
    """An idle hand waiting on another repo's item (S-092-2), as a walk keeps it"""
    waits = ItemRef("o/r", 5)
    save_handed(
        state_dir(git) / HANDED, Handed({"PRS_OPEN #3": Hand(GateSession("s0"), BEFORE, HEAD, idle=True, waits=waits)})
    )
    source = Bodies({3: [Finding("PRS_OPEN", REPO, "#3", False, ((3, SHA),), "land")]}, prs=[parked_pr(3)])
    source.named[3] = waits
    source.items[waits] = WaitedItem(BEFORE, False)
    return source


def own_hold(git: Git) -> Bodies:
    """A dependency on the gate's own repo's item, whose close the pre-check sees"""
    return Bodies(prs=[parked_pr(4, (f"{REPO}#40",))])


OUTSIDE_WAITS: dict[str, Callable[[Git], Bodies]] = {
    "a pull request's dependency": outside_hold,
    "an idle hand's waits": outside_wait,
}


@pytest.mark.parametrize("wait", list(OUTSIDE_WAITS))
def test_s103_5_a_wait_on_another_repos_item_keeps_the_60_minute_floor(checkout: Git, wait: str) -> None:
    """#2483, D-135: while the last change check found a wait on another repo's item, it runs
    60 minutes after the last one with the pre-check unchanged"""
    source, forge = OUTSIDE_WAITS[wait](checkout), Forge()
    first(checkout, source, forge)
    assert kept(checkout)["outside"] is True
    assert tick(checkout, source, forge, at(59)).reason.endswith("pre-check unchanged")
    assert source.reads == []
    tick(checkout, source, forge, at(60))
    assert source.reads[0] == "changes"


def test_s103_5_a_wait_on_the_gates_own_repo_drops_the_floor(checkout: Git) -> None:
    source, forge = own_hold(checkout), Forge()
    first(checkout, source, forge)
    assert kept(checkout)["outside"] is False
    assert tick(checkout, source, forge, at(120)).reason.endswith("pre-check unchanged")
    assert source.reads == []


def test_s103_8_a_precheck_json_without_outside_keeps_the_floor_until_a_change_check(checkout: Git) -> None:
    """#2483: a precheck.json written before it loads with no malformed error and keeps the
    60-minute floor once, until the change check records outside"""
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    old = kept(checkout)
    del old["outside"]  # as a gate before #2483 wrote it
    (state_dir(checkout) / PRECHECK).write_text(json.dumps(old))
    tick(checkout, source, forge, at(60))
    assert source.reads[0] == "changes" and kept(checkout)["outside"] is False


# -- the hold


def test_s103_7_a_tick_without_a_change_check_decides_held_from_the_kept_hold(checkout: Git) -> None:
    source, forge, holds = Source(), Forge(), Holds()
    first(checkout, source, forge, holds)
    holds.issues.append("#9 freeze")
    forge.updated(at(3))  # opening the hold issue moves the issues read
    held = tick(checkout, source, forge, at(5), holds)
    assert held.action is Action.HELD and holds.calls == 2  # read first, before the change check
    assert kept(checkout)["hold"] == ["#9 freeze"] and source.reads == []
    again = tick(checkout, source, forge, at(10), holds)
    assert (again.action, holds.calls) == (Action.HELD, 2)  # no move: no hold read from GitHub
    assert again.reason.startswith("held by shipmill-hold #9")
    holds.issues.clear()
    forge.updated(at(14))  # closing it moves the issues read again
    assert tick(checkout, source, forge, at(15), holds).action is not Action.HELD
    assert holds.calls == 3 and source.reads[0] == "changes"


def test_s103_7_no_launch_follows_a_tick_that_read_no_hold(checkout: Git) -> None:
    holds, forge, claude = Holds(), Forge(), FakeClaude()
    rows: list[Finding] = [INCIDENT]
    launches = 0
    for minute in range(0, 120, 5):
        forge.updated(at(minute))
        before = holds.calls
        source = Source({1: list(rows)}, signature=f"s{minute // 20}")
        decision = tick(checkout, source, forge, at(minute), holds, claude=claude)
        if decision.action is Action.LAUNCH:
            launches += 1
            assert holds.calls == before + 1
            (state_dir(checkout) / "gate.json").unlink()  # the session ended
            rows = [Finding("INCIDENT_OPEN", f"#{minute}", "down", True, (), "resolve")]
    assert launches >= 2


# -- what it keeps


@dataclass
class Failing(Source):
    """A source whose change check fails while fail is set"""

    fail: bool = False

    def changes(self, since: dt.datetime | None) -> Changes:
        if self.fail:
            raise ReleaseError("gh api graphql failed")
        return super().changes(since)


def test_s103_8_a_change_check_sets_checked(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    assert kept(checkout)["checked"] == NOW.isoformat()


def test_s103_8_a_failed_change_check_changes_neither(checkout: Git) -> None:
    source, forge = Failing(), Forge()
    first(checkout, source, forge)
    before = kept(checkout)
    forge.head = "h2"
    source.fail = True
    with pytest.raises(ReleaseError, match="graphql failed"):
        tick(checkout, source, forge, at(5))
    assert (kept(checkout)["checked"], kept(checkout)["reads"]) == (NOW.isoformat(), before["reads"])


def test_s103_8_a_dry_run_writes_no_precheck_json(checkout: Git) -> None:
    tick(checkout, Source(), Forge(), NOW, dry_run=True)
    assert not (state_dir(checkout) / PRECHECK).exists()


def stopped_by(stop: str, git: Git, passing: bool) -> dict[str, Any]:
    """#2200: a preflight that stops the tick's LAUNCH after its walk, or lets it start; D-164
    took PYPI_WAIT out of the preflights"""
    assert stop == "HOOKS_FAILED"
    return {"agents": cfg(Mode.HEADLESS), "hooks": FakeSelfTest(PASSED if passing else BROKEN)}


@pytest.mark.parametrize("stop", ["HOOKS_FAILED"])
def test_2200_a_walk_whose_launch_a_preflight_stopped_leaves_the_change_unread(checkout: Git, stop: str) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    before = kept(checkout)
    forge.updated(at(14))
    source.tiers[1] = [INCIDENT]
    source.signature = "s2"
    held = tick(checkout, source, forge, at(15), **stopped_by(stop, checkout, passing=False))
    assert held.action is Action[stop] and source.reads[0] == "changes"
    assert (kept(checkout)["checked"], kept(checkout)["reads"]) == (NOW.isoformat(), before["reads"])  # S-138-13
    source.reads.clear()
    again = tick(checkout, source, forge, at(20), **stopped_by(stop, checkout, passing=True))  # the same move
    assert again.action is Action.LAUNCH and source.reads[0] == "changes"
    assert kept(checkout)["checked"] == at(20).isoformat()


def test_2200_a_dry_run_whose_launch_a_preflight_stopped_writes_no_precheck_json(checkout: Git) -> None:
    source = Source({1: [INCIDENT]})
    held = tick(checkout, source, Forge(), NOW, dry_run=True, **stopped_by("HOOKS_FAILED", checkout, passing=False))
    assert held.action is Action.HOOKS_FAILED
    assert not (state_dir(checkout) / PRECHECK).exists()


def test_s103_8_a_deleted_precheck_json_runs_the_change_check(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    (state_dir(checkout) / PRECHECK).unlink()
    decision = tick(checkout, source, forge, at(5))
    assert "changes" in source.reads
    assert decision.walk is not None and decision.walk.precheck is not None
    assert decision.walk.precheck.moved == tuple(paths())  # every answer reads as a move


def test_s103_8_a_malformed_precheck_json_fails_the_tick_naming_its_fix(checkout: Git) -> None:
    first(checkout, Source(), Forge())
    (state_dir(checkout) / PRECHECK).write_text("{}")
    with pytest.raises(ReleaseError, match="precheck.json is malformed") as raised:
        tick(checkout, Source(), Forge(), at(5))
    assert raised.value.fix == f"rm {state_dir(checkout) / PRECHECK}"


# -- what it records


def test_s103_11_tick_json_and_json_record_the_pre_check(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    forge.head = "h2"
    decision = tick(checkout, source, forge, at(5))
    record = load_tick(state_dir(checkout) / TICK)
    assert record is not None and record.precheck is not None
    expected = {"moved": [paths()[1]], "requests": 5, "not_modified": 4, "why": ["moved"]}
    assert record.record()["precheck"] == expected
    printed = tick_record(decision, None, (), (), False)["walk"]
    assert isinstance(printed, dict) and printed["precheck"] == expected


@pytest.mark.parametrize("flag", ["walk_now", "sweep_now"])
def test_s103_11_walk_and_sweep_run_the_change_check_whatever_checked_says(checkout: Git, flag: str) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    flags: dict[str, Any] = {flag: True}
    tick(checkout, source, forge, at(1), **flags)
    assert "changes" in source.reads


def test_s103_11_a_tick_without_a_change_check_runs_no_usage_probe_and_no_host_check(
    checkout: Git, tmp_path: Path
) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    pauses, host_folder = tmp_path / "pauses", tmp_path / "host"
    save_pause(pauses, LOGIN, Pause(End.LIMIT, "s0", NOW, at(180)))
    save_host_pause(host_folder, HostPause(End.DISK, "s0", NOW))
    probe, frees = Probe(False), []

    def free(folder: Path) -> int:
        frees.append(folder)
        return 0

    seams = HostSeams(host_folder, lambda _: None, free)
    quiet = tick(checkout, source, forge, at(5), pauses=pauses, usage=probe, host_seams=seams)
    assert quiet.action is Action.QUIET and probe.tokens == [] and frees == []
    forge.head = "h2"
    paused = tick(checkout, source, forge, at(15), pauses=pauses, usage=probe, host_seams=seams)
    assert paused.action is Action.PAUSED and probe.tokens == [None]
