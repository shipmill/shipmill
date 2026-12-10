"""Spec 103, Part 1: a gate tick first runs a cheap pre-check, conditional REST reads each
reduced to a digest, and runs the GraphQL change check only on a move, a change due on the
gate's side (the sweep the floor), or, while the last change check found a wait on another
repo's item, 60 minutes after it (#2483), at most once every --every minutes. A fake forge answers
the pre-check's reads with ETags and counts them; the fake source of test_gate_walk logs the
change check and every tier read, each a GraphQL request or a watch_state.py run"""

import datetime as dt
import hashlib
import json
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.agents import AgentsConfig, Mode, WriteAs
from shipmill.app import Identity
from shipmill.autonomy import Hold
from shipmill.claude_pause import LOGIN, Pause, save_pause
from shipmill.errors import ReleaseError
from shipmill.findings import Finding
from shipmill.gate import (
    PRECHECK,
    TICK,
    Action,
    Decision,
    Every,
    Prechecker,
    gate,
    load_tick,
    never,
    precheck_script,
    state_dir,
    tick_record,
)
from shipmill.gitrepo import Git
from shipmill.host_pause import HostPause, HostSeams, save_host_pause
from shipmill.walk import (
    CURSOR,
    CURSOR_OVERLAP,
    HANDED,
    SWEEP,
    SWEEP_FAILED,
    Changes,
    End,
    Flight,
    Hand,
    Handed,
    SweepFailed,
    Swept,
    Waited,
    WaitedItem,
    item_key,
)

from .test_gate import HOST, NO_PRUNE, FakeClaude, FakeNotifier, bg, checkout, host
from .test_gate_parked_holds import BEFORE, HEAD, SHA, Bodies
from .test_gate_parked_holds import pr as parked_pr
from .test_gate_plugin import FakePyPI, FakeRunner, plugin_host
from .test_gate_probe import Probe
from .test_gate_walk import INCIDENT, NOW, ONE, REPO, Source, cfg, dead_launch
from .test_hooks_selftest import BROKEN, PASSED, FakeSelfTest

__all__ = ["checkout"]  # the fixture, imported for the tests below

WORKFLOW = "release.yml"
MINUTE = dt.timedelta(minutes=1)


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


def prechecker(forge: Forge, every: int = 15, queued: Any = never) -> Prechecker:
    return Prechecker(forge, Every(every), lambda: (WORKFLOW,), lambda: "main", queued)


def tick(
    git: Git,
    source: Source,
    forge: Forge,
    now: dt.datetime,
    holds: Holds | None = None,
    agents: AgentsConfig | None = None,
    every: int = 15,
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
        FakeNotifier(),
        NO_PRUNE,
        login=host,
        started=lambda pid: None,
        new_session=lambda: ONE,
        precheck=prechecker(forge, every, queued),
        **flags,
    )
    return decision


def kept(git: Git) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((state_dir(git) / PRECHECK).read_text())
    return found


def paths() -> list[str]:
    found: list[str] = precheck_script().paths(REPO, "main", (WORKFLOW,))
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
    script = precheck_script()
    ok = 'HTTP/2.0 200 OK\r\nEtag: W/"abc"\r\nX-Other: 1\r\n\r\n{"tag_name": "v1"}'
    assert script.parse_include(ok) == (200, 'W/"abc"', '{"tag_name": "v1"}')
    assert script.parse_include('HTTP/2.0 304 Not Modified\nETag: "x"\n\n') == (304, '"x"', "")
    assert script.parse_include("gh: not logged in")[0] == 0  # no answer: a failed read, so a move


def test_precheck_py_runs_on_python_3_10() -> None:
    """A skill script stays Python 3.10: watch_state.py imports precheck.py there too (spec 103)"""
    uv = shutil.which("uv")
    assert uv is not None, "uv runs the skill scripts"
    script = str(precheck_script().__file__)
    command = [uv, "run", "--no-project", "--python", "3.10", "python", script, "--help"]
    ran = subprocess.run(command, capture_output=True, text=True, check=False)
    assert ran.returncode == 0, ran.stderr


# -- when the change check runs


def test_s103_4_a_move_seen_too_early_waits_for_every_and_then_runs(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    forge.updated(at(4))
    early = tick(checkout, source, forge, at(5))
    line = "change seen at 12:05; the change check runs at 12:15 (--every 15)"
    assert (early.action, early.reason, source.reads) == (Action.QUIET, line, [])
    assert kept(checkout)["pending"] == at(5).isoformat()
    record = load_tick(state_dir(checkout) / TICK)
    assert record is not None and record.precheck is not None and record.precheck.due == at(15)
    still = tick(checkout, source, forge, at(10))  # every answer 304 now: the move is pending
    assert (still.reason, source.reads) == (line, [])
    tick(checkout, source, forge, at(15))
    assert source.reads[0] == "changes"
    assert (kept(checkout)["checked"], kept(checkout)["pending"]) == (at(15).isoformat(), None)


def test_s103_4_every_sets_the_spacing(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    forge.head = "h2"
    assert tick(checkout, source, forge, at(4), every=5).reason.endswith("runs at 12:05 (--every 5)")
    tick(checkout, source, forge, at(5), every=5)
    assert "changes" in source.reads


def hand_past_retry(git: Git) -> None:
    Handed({item_key(INCIDENT): Hand("s0", NOW - dt.timedelta(hours=25))}).save(state_dir(git) / HANDED)


def sweep_due(git: Git) -> None:
    Swept(NOW - dt.timedelta(hours=7), (), None).save(state_dir(git) / SWEEP)


def idle_hand_due(git: Git) -> None:
    """Spec 092 (S-092-5): an idle hand naming nothing to wait on, idle_days old, is due"""
    old = NOW - dt.timedelta(days=cfg().idle_days + 1)
    Handed({"PRS_OPEN #5": Hand("s0", old, idle=True)}).save(state_dir(git) / HANDED)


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
    SweepFailed(at(failed_at), 2, "boom").save(state_dir(checkout) / SWEEP_FAILED)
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
    """An open pull request whose Depends on line names another repo's item (S-092-17)"""
    return Bodies(prs=[parked_pr(4, "Depends on o/lib#12")])


def outside_wait(git: Git) -> Bodies:
    """An idle hand waiting on another repo's item (S-092-2), as a walk keeps it"""
    waits = Waited("o/r", 5)
    Handed({"PRS_OPEN #3": Hand("s0", BEFORE, HEAD, idle=True, waits=waits)}).save(state_dir(git) / HANDED)
    source = Bodies({3: [Finding("PRS_OPEN", REPO, "#3", False, ((3, SHA),), "land")]}, prs=[parked_pr(3)])
    source.named[3] = waits
    source.items[waits] = WaitedItem(BEFORE, False)
    return source


def own_hold(git: Git) -> Bodies:
    """A Depends on line naming the gate's own repo's item, whose close the pre-check sees"""
    return Bodies(prs=[parked_pr(4, "Depends on #40")])


OUTSIDE_WAITS: dict[str, Callable[[Git], Bodies]] = {
    "a pull request's Depends on line": outside_hold,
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


# -- GraphQL over an hour


@dataclass
class Live(Source):
    """The forge's issue #1 updated at each of updates, as the change check reads it at the
    simulated now; checks logs when each change check ran"""

    updates: list[dt.datetime] = field(default_factory=list)
    now: dt.datetime = NOW
    checks: list[dt.datetime] = field(default_factory=list)

    def changes(self, since: dt.datetime | None) -> Changes:
        self.reads.append("changes")
        self.checks.append(self.now)
        seen = [u for u in self.updates if u <= self.now and (since is None or u >= since)]
        return Changes(self.signature, (1,) if seen else ())


def simulate(git: Git, updates: list[dt.datetime], cadence: int | None) -> tuple[int, list[dt.datetime]]:
    """60 simulated minutes of ticks every cadence minutes with the pre-check, or with None
    today's ticks every 15 minutes without it: the GraphQL requests (the change check, each tier
    and sweep read, each hold read) and when each change check ran"""
    source, forge, holds = Live(updates=updates), Forge(), Holds()
    step = cadence or 15
    for minute in range(0, 60, step):
        now = at(minute)
        source.now = now
        done = [u for u in updates if u <= now]
        if done:
            forge.updated(max(done))
        if cadence is None:
            gate(git, REPO, cfg, FakeClaude(), lambda _: source, now, holds, FakeNotifier(), NO_PRUNE, login=host)
        else:
            tick(git, source, forge, now, holds)
    return len(source.reads) + holds.calls, source.checks


def fresh(tmp_path: Path, name: str) -> Git:
    root = tmp_path / name
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", "https://github.com/romamo/demo.git")
    return git


SCENARIOS = {
    "nothing changes": [],
    "one issue updated at minute 7": [at(7)],
    "an issue updated every minute": [at(m) for m in range(1, 60)],
}


@pytest.mark.parametrize("scenario", list(SCENARIOS))
def test_s103_6_ticks_every_5_or_1_minutes_make_no_more_graphql_requests_than_todays(
    tmp_path: Path, scenario: str
) -> None:
    updates = SCENARIOS[scenario]
    today, _ = simulate(fresh(tmp_path, "today"), updates, None)
    for cadence in (5, 1):
        made, checks = simulate(fresh(tmp_path, f"every-{cadence}"), updates, cadence)
        assert made <= today, (cadence, made, today)
        assert all(b - a >= dt.timedelta(minutes=15) for a, b in zip(checks, checks[1:], strict=False)), checks


# -- the hold


def test_s103_7_a_tick_without_a_change_check_decides_held_from_the_kept_hold(checkout: Git) -> None:
    source, forge, holds = Source(), Forge(), Holds(["#9 freeze"])
    held = tick(checkout, source, forge, NOW, holds)
    assert held.action is Action.HELD and holds.calls == 1  # read first, before the change check
    assert kept(checkout)["hold"] == ["#9 freeze"]
    again = tick(checkout, source, forge, at(5), holds)
    assert (again.action, holds.calls) == (Action.HELD, 1)  # no hold read from GitHub
    assert again.reason.startswith("held by shipmill-hold #9")
    assert tick(checkout, source, forge, at(10), holds).action is Action.HELD and holds.calls == 1
    tick(checkout, source, forge, at(15), holds)  # --every after the last read: read again, no oftener
    assert holds.calls == 2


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


def test_s103_8_a_change_check_sets_checked_and_clears_pending(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    assert (kept(checkout)["checked"], kept(checkout)["pending"]) == (NOW.isoformat(), None)


def test_s103_8_a_failed_change_check_changes_neither(checkout: Git) -> None:
    @dataclass
    class Failing(Source):
        fail: bool = False

        def changes(self, since: dt.datetime | None) -> Changes:
            if self.fail:
                raise ReleaseError("gh api graphql failed")
            return super().changes(since)

    source, forge = Failing(), Forge()
    first(checkout, source, forge)
    forge.head = "h2"
    tick(checkout, source, forge, at(5))
    source.fail = True
    with pytest.raises(ReleaseError, match="graphql failed"):
        tick(checkout, source, forge, at(15))
    assert (kept(checkout)["checked"], kept(checkout)["pending"]) == (NOW.isoformat(), at(5).isoformat())
    source.fail = False
    wait = tick(checkout, source, forge, at(16))  # the next tick that may tries again, --every after the try
    assert wait.reason == "change seen at 12:05; the change check runs at 12:30 (--every 15)"
    tick(checkout, source, forge, at(30))  # every answer 304, the move still pending
    assert (kept(checkout)["checked"], kept(checkout)["pending"]) == (at(30).isoformat(), None)


def test_s103_8_a_dry_run_writes_no_precheck_json(checkout: Git) -> None:
    tick(checkout, Source(), Forge(), NOW, dry_run=True)
    assert not (state_dir(checkout) / PRECHECK).exists()


def stopped_by(stop: str, git: Git, passing: bool) -> dict[str, Any]:
    """#2200: a preflight that stops the tick's LAUNCH after its walk, or lets it start"""
    if stop == "HOOKS_FAILED":
        return {"agents": cfg(Mode.HEADLESS), "hooks": FakeSelfTest(PASSED if passing else BROKEN)}
    runner = FakeRunner(git.root, version=None, user="0.32.2")
    pypi = FakePyPI(status=200 if passing else 404)
    return {"plugin": plugin_host(runner, git.root.parent / "markers", pypi=pypi)}


@pytest.mark.parametrize("stop", ["HOOKS_FAILED", "PYPI_WAIT"])
def test_2200_a_walk_whose_launch_a_preflight_stopped_leaves_the_change_pending(checkout: Git, stop: str) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)
    forge.updated(at(14))
    source.tiers[1] = [INCIDENT]
    source.signature = "s2"
    held = tick(checkout, source, forge, at(15), **stopped_by(stop, checkout, passing=False))
    assert held.action is Action[stop] and source.reads[0] == "changes"
    assert (kept(checkout)["checked"], kept(checkout)["pending"]) == (at(15).isoformat(), at(15).isoformat())
    source.reads.clear()
    between = tick(checkout, source, forge, at(20), **stopped_by(stop, checkout, passing=False))  # every answer 304
    line = "change seen at 12:15; the change check runs at 12:30 (--every 15)"
    assert (between.action, between.reason, source.reads) == (Action.QUIET, line, [])
    again = tick(checkout, source, forge, at(30), **stopped_by(stop, checkout, passing=True))
    assert again.action is Action.LAUNCH and source.reads[0] == "changes"
    assert (kept(checkout)["checked"], kept(checkout)["pending"]) == (at(30).isoformat(), None)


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
    expected = {"moved": [paths()[1]], "requests": 5, "not_modified": 4, "due": at(15).isoformat()}
    assert record.record()["precheck"] == expected
    printed = tick_record(decision, None, (), (), False)["walk"]
    assert isinstance(printed, dict) and printed["precheck"] == expected
    tick(checkout, source, forge, at(15))
    found = json.loads((state_dir(checkout) / TICK).read_text())
    assert found["precheck"]["due"] is None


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


# -- spec 103 amended in #2209: a trusted person's comment on an idle gate runs it at once

APP = Identity(7, "demo-agent", 99, Path("/k.pem"))
AS_HOST = cfg(identity=WriteAs.HOST)  # the gate's writer is the host's gh login, HOST
ANSWERER = "bob"  # a trusted person other than the writer
ATTRIBUTION = f"repos/{REPO}/issues/comments?sort=updated&direction=desc&per_page=1"
WAITS = "change seen at 12:03; the change check runs at 12:15 (--every 15)"


def answered(
    forge: Forge,
    minute: float,
    login: str = ANSWERER,
    association: str = "OWNER",
    number: int = 1,
    before: dt.timedelta = dt.timedelta(0),
) -> None:
    """Issue #1 updated at minute by a comment on number, stamped before ahead of the item"""
    forge.updated(at(minute))
    forge.comment = (number, stamp(at(minute) - before), login, association)


def first_as_host(git: Git, source: Source, forge: Forge, holds: Holds | None = None) -> None:
    """The first tick, at NOW, under identity = "host": it runs the change check and keeps the writer"""
    tick(git, source, forge, NOW, holds, agents=AS_HOST)
    assert "changes" in source.reads and kept(git)["writer"] == HOST
    source.reads.clear()
    forge.requests.clear()


@pytest.mark.parametrize(("association", "before"), [("OWNER", 0), ("MEMBER", 5), ("COLLABORATOR", 2)])
def test_s103_25_a_trusted_persons_comment_on_an_idle_gate_runs_the_change_check_at_once(
    checkout: Git, association: str, before: int
) -> None:
    source, forge, holds = Source(), Forge(), Holds()
    first_as_host(checkout, source, forge, holds)
    answered(forge, 3, association=association, before=dt.timedelta(seconds=before))
    decision = tick(checkout, source, forge, at(3), holds, agents=AS_HOST)
    assert decision.reason != WAITS
    assert holds.calls == 2  # the hold read first (S-103-7)
    assert source.reads[0] == "changes"  # then the change check and the walk
    assert (kept(checkout)["checked"], kept(checkout)["pending"]) == (at(3).isoformat(), None)
    assert kept(checkout)["tried"] == at(3).isoformat()


def answered_failing(forge: Forge, read: str) -> None:
    """A trusted answer at minute 3 whose read named by read answers 500"""
    answered(forge, 3)
    forge.failing.add(read)


def answered_garbled(forge: Forge) -> None:
    """A trusted answer at minute 3 whose attribution read answers 200 with another shape"""
    answered(forge, 3)
    forge.garbled = True


def commented_quietly(forge: Forge, head: str | None = None) -> None:
    """A trusted comment at minute 3 that the issues read doesn't see move; head moves the
    default head"""
    forge.comment = (1, stamp(at(3)), ANSWERER, "OWNER")
    if head is not None:
        forge.head = head


WINDOW_KEPT: dict[str, Callable[[Forge], None]] = {
    "a comment by the kept writer": lambda f: answered(f, 3, login=HOST),
    "an untrusted author (CONTRIBUTOR)": lambda f: answered(f, 3, association="CONTRIBUTOR"),
    "an untrusted author (NONE)": lambda f: answered(f, 3, association="NONE"),
    "a comment on another item": lambda f: answered(f, 3, number=2),
    "a comment 6 seconds before the item": lambda f: answered(f, 3, before=dt.timedelta(seconds=6)),
    # a comment stamped after the item it moved (an edit the item's updated_at didn't take) isn't before it
    "a comment a minute after the item": lambda f: answered(f, 3, before=dt.timedelta(seconds=-60)),
    "a failed attribution read": lambda f: answered_failing(f, "/issues/comments"),
    "an unreadable attribution read": answered_garbled,
    "a repo with no comment": lambda f: f.updated(at(3)),
}


@pytest.mark.parametrize("case", list(WINDOW_KEPT))
def test_s103_26_every_other_move_keeps_the_window(checkout: Git, case: str) -> None:
    source, forge, holds = Source(), Forge(), Holds()
    first_as_host(checkout, source, forge, holds)
    WINDOW_KEPT[case](forge)
    decision = tick(checkout, source, forge, at(3), holds, agents=AS_HOST)
    assert (decision.action, decision.reason, source.reads, holds.calls) == (Action.QUIET, WAITS, [], 1)
    assert kept(checkout)["pending"] == at(3).isoformat()
    assert ATTRIBUTION in forge.requests  # the read was made, and couldn't tell or told otherwise


def test_s103_26_no_writer_kept_keeps_the_window(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first(checkout, source, forge)  # identity = "app" with no app_id: no writer
    assert kept(checkout)["writer"] is None
    answered(forge, 3)
    decision = tick(checkout, source, forge, at(3))
    assert (decision.action, decision.reason, source.reads) == (Action.QUIET, WAITS, [])
    assert kept(checkout)["pending"] == at(3).isoformat()


def test_s103_27_the_attribution_read_is_one_rest_request_counted_in_requests(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first_as_host(checkout, source, forge)
    answered(forge, 3)
    decision = tick(checkout, source, forge, at(3), agents=AS_HOST)
    *prechecks, last = forge.requests  # the pre-check's reads run at once (#2482), in any order
    assert (sorted(prechecks), last) == (sorted(paths()), ATTRIBUTION)  # one REST read, unconditional, after them
    assert decision.walk is not None and decision.walk.precheck is not None
    assert decision.walk.precheck.requests == 6
    assert decision.walk.precheck.moved == (paths()[0],)  # not a move of its own


NO_ATTRIBUTION: dict[str, Callable[[Forge], None]] = {
    "nothing moved (S-103-1)": commented_quietly,
    "only the default head moved": lambda f: commented_quietly(f, head="h2"),
    "the issues read failed": lambda f: answered_failing(f, "/issues?"),
}


@pytest.mark.parametrize("case", list(NO_ATTRIBUTION))
def test_s103_27_a_tick_whose_issues_read_didnt_move_makes_no_attribution_read(checkout: Git, case: str) -> None:
    source, forge = Source(), Forge()
    first_as_host(checkout, source, forge)
    NO_ATTRIBUTION[case](forge)
    decision = tick(checkout, source, forge, at(3), agents=AS_HOST)
    assert ATTRIBUTION not in forge.requests and source.reads == []
    assert decision.walk is not None and decision.walk.precheck is not None
    assert decision.walk.precheck.requests == 5


@pytest.mark.parametrize(("status", "state"), [("busy", "working"), ("idle", "blocked")])
def test_s103_27_a_tick_whose_session_works_or_waits_makes_no_attribution_read(
    checkout: Git, status: str, state: str
) -> None:
    source, forge = Source(), Forge()
    first_as_host(checkout, source, forge)
    answered(forge, 3)
    claude = FakeClaude([bg("s9", status, state)])
    decision = tick(checkout, source, forge, at(3), agents=AS_HOST, claude=claude)
    assert decision.action in (Action.RUNNING, Action.WAITING)
    assert ATTRIBUTION not in forge.requests and source.reads == []


def test_s103_27_a_change_check_due_anyway_makes_no_attribution_read(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first_as_host(checkout, source, forge)
    answered(forge, 15)
    tick(checkout, source, forge, at(15), agents=AS_HOST)
    assert "changes" in source.reads and ATTRIBUTION not in forge.requests


def test_s103_28_a_change_check_keeps_the_writer_the_sessions_write_as(checkout: Git) -> None:
    source, forge = Source(), Forge()
    tick(checkout, source, forge, NOW, agents=cfg(app_id=7), app=lambda app_id: APP)
    assert kept(checkout)["writer"] == "demo-agent[bot]"  # the App's login with app_id
    forge.head = "h2"  # a move runs each change check: no 60-minute floor (#2483)
    tick(checkout, source, forge, at(60), agents=AS_HOST)
    assert kept(checkout)["writer"] == HOST  # the host's gh login under identity = "host"
    forge.head = "h3"
    tick(checkout, source, forge, at(120), agents=cfg(identity=WriteAs.NONE))
    assert kept(checkout)["writer"] is None  # null under identity = "none"


def test_s103_28_a_precheck_json_without_writer_loads_with_writer_null(checkout: Git) -> None:
    source, forge = Source(), Forge()
    first_as_host(checkout, source, forge)
    path = state_dir(checkout) / PRECHECK
    old = kept(checkout)
    del old["writer"]  # as a gate before #2209 wrote it
    path.write_text(json.dumps(old))
    answered(forge, 3)
    decision = tick(checkout, source, forge, at(3), agents=AS_HOST)  # no malformed error
    assert (decision.reason, source.reads) == (WAITS, [])  # no writer kept: the window holds
    assert ATTRIBUTION not in forge.requests
    assert kept(checkout)["writer"] is None


def test_s103_28_a_dry_run_writes_no_writer(checkout: Git) -> None:
    tick(checkout, Source(), Forge(), NOW, agents=AS_HOST, dry_run=True)
    assert not (state_dir(checkout) / PRECHECK).exists()


# the newest comment's (login, association) on issue #1 as it moves at a minute; None: no comment
Comments = Callable[[float], tuple[str, str] | None]


def simulate_comments(
    git: Git, updates: list[dt.datetime], cadence: int, comments: Comments
) -> tuple[int, list[dt.datetime], int]:
    """S-103-6's simulation under identity = "host", the newest comment on issue #1 as comments
    gives its author at each update: the GraphQL requests, when each change check ran, and the
    most any one tick made"""
    source, forge, holds = Live(updates=updates), Forge(), Holds()
    most = 0
    for minute in range(0, 60, cadence):
        now = at(minute)
        source.now = now
        done = [u for u in updates if u <= now]
        if done:
            newest = max(done)
            forge.updated(newest)
            author = comments((newest - NOW) / MINUTE)
            forge.comment = None if author is None else (1, stamp(newest), *author)
        before = len(source.reads) + holds.calls
        tick(git, source, forge, now, holds, agents=AS_HOST)
        most = max(most, len(source.reads) + holds.calls - before)
    return len(source.reads) + holds.calls, source.checks, most


UNTRUSTED_SCENARIOS: dict[str, Comments] = {
    "every comment by the writer": lambda minute: (HOST, "OWNER"),
    "every comment by an untrusted author": lambda minute: ("eve", "NONE"),
    "every move other than a comment": lambda minute: None,
}


@pytest.mark.parametrize("comments", list(UNTRUSTED_SCENARIOS))
@pytest.mark.parametrize("scenario", list(SCENARIOS))
def test_s103_29_moves_the_window_keeps_make_no_more_graphql_requests_than_s103_6_allows(
    tmp_path: Path, scenario: str, comments: str
) -> None:
    updates = SCENARIOS[scenario]
    today, _ = simulate(fresh(tmp_path, "today"), updates, None)
    for cadence in (5, 1):
        made, checks, _ = simulate_comments(
            fresh(tmp_path, f"every-{cadence}"), updates, cadence, UNTRUSTED_SCENARIOS[comments]
        )
        assert made <= today, (cadence, made, today)
        assert all(b - a >= dt.timedelta(minutes=15) for a, b in zip(checks, checks[1:], strict=False)), checks


def test_s103_29_a_trusted_comment_at_minute_7_runs_the_change_check_on_the_next_tick(tmp_path: Path) -> None:
    def trusted(minute: float) -> tuple[str, str]:
        return (ANSWERER, "MEMBER")

    def writer(minute: float) -> tuple[str, str]:
        return (HOST, "OWNER")

    for cadence in (5, 1):
        made, checks, most = simulate_comments(fresh(tmp_path, f"trusted-{cadence}"), [at(7)], cadence, trusted)
        without, _, _ = simulate_comments(fresh(tmp_path, f"writer-{cadence}"), [at(7)], cadence, writer)
        first_tick = next(at(m) for m in range(0, 60, cadence) if at(m) >= at(7))
        assert first_tick in checks, (cadence, checks)
        assert made - without <= most, (cadence, made, without, most)  # at most one change check's


def test_s103_29_a_trusted_comment_on_every_tick_runs_the_change_check_at_most_once_a_tick(tmp_path: Path) -> None:
    for cadence in (5, 1):
        updates = [at(m) for m in range(1, 60)]
        _, checks, _ = simulate_comments(
            fresh(tmp_path, f"every-{cadence}"), updates, cadence, lambda m: (ANSWERER, "OWNER")
        )
        assert len(checks) == len(set(checks)) and len(checks) <= len(range(0, 60, cadence))


def test_s103_30_the_docs_say_a_trusted_comment_on_an_idle_gate_runs_the_change_check_on_the_next_tick() -> None:
    root = Path(__file__).resolve().parents[1]
    line = (
        "runs at most once in any `--every` minutes save on a trusted person's comment while no session of"
        " the gate works, which runs it on the next tick"
    )
    for doc in (
        ("skills", "shipmill-setup", "SKILL.md"),
        ("docs", "install.md"),
        ("skills", "github-ship-watch", "SKILL.md"),
    ):
        text = " ".join(root.joinpath(*doc).read_text(encoding="utf-8").split())
        assert line in text, doc
