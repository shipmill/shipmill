"""Spec 091: `shipmill status --summary`, the gate's state and who holds the open work"""

import dataclasses
import datetime as dt
import json
import plistlib
import subprocess
from pathlib import Path

import pytest

from shipmill import cli_command
from shipmill.autonomy import Autonomy, AutonomyPolicy
from shipmill.cli import _parser, _status, main
from shipmill.errors import ReleaseError
from shipmill.gate import (
    LAST_RESULT,
    RECORD,
    TICK,
    Dead,
    Deaths,
    LastResult,
    Launch,
    Running,
    TickRecord,
    last_line,
    save_launch,
)
from shipmill.gitrepo import Git
from shipmill.item_status import Condition, Step, Who
from shipmill.launchd import label
from shipmill.status import Facts, Issue, Pull, Row
from shipmill.status_summary import (
    GateState,
    Holder,
    NoTick,
    NoTickReason,
    Split,
    Summary,
    linked,
    own_holder,
    read_gate_state,
    read_no_tick,
    resolve,
    split,
    summarize,
)
from shipmill.walk import End, Landed
from tests import test_app
from tests.test_status_item import NONE, WRITES, Fake
from tests.test_status_picture import REPO, facts, gate, host, repo_with_release

NOW = dt.datetime(2026, 11, 25, 12, 0, tzinfo=dt.UTC)
LANDED_AT = "2026-11-25T11:00:00Z"


def holders(found: Facts) -> Split:
    return split(found, lambda _: NONE, None)


def line_of(found: Split, number: int) -> Holder:
    (holder,) = [h for h in Holder if number in (*found.issues.get(h, ()), *found.pulls.get(h, ()))]
    return holder


class SummaryFake(Fake):
    """Fake's picture, plus the default branch's history, whose newest commit came in by #8"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "api", "graphql"] and "defaultBranchRef" in cmd[4]:
            nodes = [{"associatedPullRequests": {"nodes": [{"number": 8, "mergedAt": LANDED_AT}]}}]
            data = {"data": {"repository": {"defaultBranchRef": {"target": {"history": {"nodes": nodes}}}}}}
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, json.dumps(data), "")
        return super().__call__(cmd)


def configured(root: Path) -> Path:
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(
        '[agents]\nprompt = "/shipmill:github-issue-triage {repo}"\nmode = "headless"\n\n[autonomy]\nland = "act"\n',
        encoding="utf-8",
    )
    return root


def run_summary(
    root: Path,
    capsys: pytest.CaptureFixture[str],
    *args: str,
    platform: str = "linux",
    fake: SummaryFake | None = None,
    now: dt.datetime | None = None,
) -> tuple[int, str, SummaryFake]:
    """The summary on a host of platform whose home is beside the checkout, so no job of the
    machine running the tests is read"""
    found = SummaryFake() if fake is None else fake
    parsed = _parser().parse_args(["--repo", str(root), "status", "--summary", *args])
    api, signer = test_app.FakeApi(), test_app.FakeSigner()
    code = _status(root, parsed, found, api, signer, host, home=root.parent / "home", platform=platform, now=now)
    return code, capsys.readouterr().out, found


def test_s091_1_summary_prints_totals_gate_and_the_four_lines_in_order(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    code, out, _ = run_summary(root, capsys)
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == f"{REPO}: 1 open issue, 1 pull request"
    assert [line.split("  ")[1] for line in lines[1:]] == [
        "gate",
        "waits on you",
        "agent takes it",
        "needs attention",
        "waits on nobody",
    ]
    assert lines[2] == "  waits on you     1 issue, 1 pull request"  # an opportunity; no [agents] for #9
    assert lines[4] == "  needs attention  none"


@pytest.mark.parametrize("other", [["--rows"], ["--item", "4"]])
def test_s091_1_summary_with_rows_or_item_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], other: list[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    fake = SummaryFake()
    with pytest.raises(ReleaseError, match="--summary can't be combined with --rows or --item"):
        main(["--repo", str(root), "status", "--summary", *other], state=fake, login=host)
    assert fake.seen == []  # refused before any read


def write_tick(state: Path, action: str, running: Running | None = None) -> None:
    record = TickRecord(NOW - dt.timedelta(minutes=4), action, "r", None, None, running)
    (state / TICK).write_text(json.dumps(record.record()), encoding="utf-8")


def test_s091_2_the_gate_line_names_tick_session_result_and_landed(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    landed = Landed(1592, NOW - dt.timedelta(hours=1))
    assert read_gate_state(state, True, None).text(NOW) == (
        "no tick recorded; no session runs; no session has ended with a result yet;"
        " no landed pull request in the last 10 commits"
    )
    write_tick(state, "RUNNING", Running("f7a49869-9c91", "ISSUES UNBLOCKED", 3, 0))
    result = LastResult("0b1c2d3e-aaaa", "PRS_OPEN #1599", NOW - dt.timedelta(hours=2))
    (state / LAST_RESULT).write_text(json.dumps(result.record()), encoding="utf-8")
    assert read_gate_state(state, True, landed).text(NOW) == (
        "RUNNING 4 min ago: session f7a49869 on ISSUES UNBLOCKED;"
        " last result 2 h ago (session 0b1c2d3e on PRS_OPEN #1599); last landed #1592 1 h ago"
    )
    write_tick(state, "STALLED", Running("5e5e5e5e-1", "NEW #3", 40, 30))
    assert "STALLED 4 min ago: session 5e5e5e5e on NEW #3;" in read_gate_state(state, True, landed).text(NOW)
    write_tick(state, "LAUNCH")
    save_launch(state / RECORD, Launch("fp", "abcdef1234", NOW, item="NEW #774"))
    assert read_gate_state(state, True, landed).text(NOW).startswith("LAUNCH 4 min ago: session abcdef12 on NEW #774;")
    write_tick(state, "SESSION_DEAD")  # #1668: a reason that names no dead session pairs none
    unnamed = read_gate_state(state, True, landed)
    assert unnamed.text(NOW).startswith(f"unread {TICK}: SESSION_DEAD names no dead session")
    assert unnamed.running is None and unnamed.dead is None
    write_tick(state, "QUIET")
    assert "QUIET 4 min ago: no session runs;" in read_gate_state(state, True, landed).text(NOW)


DEAD_REASON = (
    "session 4bd2a5fd-0000-4000-8000-000000000001 ended 2708 s after its launch;"
    " its log's last line: 'crashed'; starting another for 1 finding(s); fix: tail -n 20 dead.log"
)


def test_s091_2_a_dead_session_is_never_paired_with_the_one_started_after_it(tmp_path: Path) -> None:
    """#1668: a SESSION_DEAD tick names the session that died; gate.json names the one the
    gate started after it, which the line names apart from the dead one"""
    state = tmp_path / "state"
    state.mkdir()
    dead, started = "4bd2a5fd-0000-4000-8000-000000000001", "0c6e63ff-0000-4000-8000-000000000002"
    record = TickRecord(NOW - dt.timedelta(minutes=5), "SESSION_DEAD", DEAD_REASON, None, None)
    (state / TICK).write_text(json.dumps(record.record()), encoding="utf-8")
    save_launch(state / RECORD, Launch("fp", started, NOW - dt.timedelta(minutes=5), item="PRS_OPEN acme/widgets"))
    found = read_gate_state(state, True, None)
    assert found.text(NOW).startswith(
        "SESSION_DEAD 5 min ago: session 4bd2a5fd ended dead,"
        " then the gate started session 0c6e63ff on PRS_OPEN acme/widgets;"
    )
    assert found.record()["dead"] == {"session": dead, "item": None}
    assert found.record()["running"] == {"session": started, "item": "PRS_OPEN acme/widgets"}
    # no session followed: the dead one is gate.json's last launch, and nothing runs
    save_launch(state / RECORD, Launch("fp", dead, NOW - dt.timedelta(minutes=50), item="NEW #3"))
    found = read_gate_state(state, True, None)
    assert found.text(NOW).startswith("SESSION_DEAD 5 min ago: session 4bd2a5fd ended dead on NEW #3; no session runs;")
    assert found.record()["dead"] == {"session": dead, "item": "NEW #3"}
    assert found.record()["running"] is None


def test_s091_3_an_unreadable_state_file_is_its_parts_error(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    (state / TICK).write_text("{", encoding="utf-8")
    (state / LAST_RESULT).write_text('{"session": "s"}', encoding="utf-8")
    found = read_gate_state(state, True, None)
    shown = found.text(NOW)
    assert shown.startswith(f"unread {TICK}: ") and f"; unread {LAST_RESULT}: " in shown
    assert found.record()["tick_error"] and found.record()["result_error"]
    write_tick(state, "LAUNCH")
    (state / RECORD).write_text("[]", encoding="utf-8")
    assert f"LAUNCH 4 min ago: unread {RECORD}: " in read_gate_state(state, True, None).text(NOW)
    assert read_gate_state(state, False, None) == GateState(False)
    assert GateState(False).text(NOW) == "none: no [agents] in .github/shipmill.toml"


def test_s091_3_unreadable_tick_still_prints_the_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    state = Git(root).root / ".git" / "shipmill"
    state.mkdir()
    (state / TICK).write_text("not json", encoding="utf-8")
    code, out, _ = run_summary(root, capsys)
    assert code == 0
    assert out.splitlines()[1].startswith(f"  gate             unread {TICK}: ")


def test_s091_4_every_open_item_counts_on_exactly_one_line() -> None:
    issues = [
        Issue(1, "NEEDS_DECISION"),
        Issue(2, "NEEDS_PR"),
        Issue(3, "POSTPONED"),
        Issue(4, "TRIAGED", verdict="opportunity", proposal=True),
        Issue(5, "CLOSED_STATE_IGNORED", closed=True),
    ]
    found = facts(Row("ISSUES", REPO, "NEEDS_PR #2", True), issues=issues, pulls=[Pull(9, False, "CLEAN", "main")])
    got = holders(found)
    counted = [n for h in Holder for n in (*got.issues.get(h, ()), *got.pulls.get(h, ()))]
    assert sorted(counted) == [1, 2, 3, 4, 9]  # each open item once; the closed one never
    assert [line_of(got, n) for n in (1, 2, 3, 4)] == [
        Holder.MAINTAINER,
        Holder.AGENT,
        Holder.NOBODY,
        Holder.MAINTAINER,
    ]


@pytest.mark.parametrize(
    "row",
    [
        Row("GATE_RETRY", "ISSUES NEEDS_PR #2", "after 2026-11-25T12:15:00+00:00 (1 error end in a row)", False),
        Row("GATE_IDLE", "ISSUES NEEDS_PR #2", "idle since 2026-11-24", False),
        Row("GATE_PAUSED", "limit", "until 2026-11-25T14:00:00+00:00: a usage limit", False),
    ],
)
def test_s091_5_a_gate_row_holding_it_counts_as_needs_attention_first(row: Row) -> None:
    gate_row = Row("ISSUES", REPO, "NEEDS_PR #2", True)
    found = facts(gate_row, row, issues=[Issue(2, "NEEDS_PR")])
    assert line_of(holders(found), 2) is Holder.ATTENTION
    # a maintainer's condition beside it doesn't move it off needs attention
    asked = facts(gate_row, row, Row("HOLD", "#7", "h", False), issues=[Issue(2, "NEEDS_PR")])
    if row.state == "GATE_PAUSED":  # a hold stops the gate's turn, so no pause applies to it
        assert line_of(holders(asked), 2) is not Holder.ATTENTION
    assert line_of(holders(facts(gate_row, issues=[Issue(2, "NEEDS_PR")])), 2) is Holder.AGENT


def test_s091_5_held_conditions_win_over_every_who() -> None:
    held = Condition("r", Who.AGENT, "c", held=True)
    assert own_holder([Condition("m", Who.MAINTAINER, "c", step=Step.DECIDE), held]) is Holder.ATTENTION


@pytest.mark.parametrize(
    ("whos", "holder"),
    [
        ((Who.EVENT, Who.AGENT, Who.MAINTAINER), Holder.MAINTAINER),
        ((Who.EVENT, Who.AGENT), Holder.AGENT),
        ((Who.EVENT, Who.PERSON), Holder.NOBODY),
        ((Who.PERSON,), Holder.NOBODY),
    ],
)
def test_s091_6_maintainer_then_agent_then_nobody(whos: tuple[Who, ...], holder: Holder) -> None:
    # S-117-1: a condition somebody clears names its step kind, an event's names none
    made = [Condition(str(i), w, "c", step=None if w is Who.EVENT else Step.DECIDE) for i, w in enumerate(whos)]
    assert own_holder(made) is holder


def test_s091_7_an_issue_counts_where_its_pull_request_or_what_it_waits_on_sits() -> None:
    opened = frozenset({2, 3, 9, 11})
    assert linked(REPO, Issue(2, "IN_PROGRESS", note="#9:open #10:merged"), opened) == (9,)
    blocked = Issue(3, "BLOCKED", note=f"waits on {REPO}#11:open, {REPO}#12:closed, acme/other#2:open")
    assert linked(REPO, blocked, opened) == (11,)
    assert linked(REPO, Issue(4, "NEEDS_PR", note="#9:open"), opened) == ()
    in_progress = Issue(2, "IN_PROGRESS", note="#9:open")
    found = facts(
        Row("PRS_OPEN", REPO, "#9", False),
        issues=[in_progress],
        pulls=[Pull(9, False, "CLEAN", "main")],
        autonomy=AutonomyPolicy(land=Autonomy.ACT),
    )
    assert line_of(holders(found), 2) is line_of(holders(found), 9) is Holder.AGENT
    asked = dataclasses.replace(found, rows=[*found.rows, Row("NEEDS_DECISION", REPO, "#9", False)])
    assert line_of(holders(asked), 9) is Holder.MAINTAINER and line_of(holders(asked), 2) is Holder.MAINTAINER


def test_s091_7_the_first_line_among_its_own_and_its_links_and_cycles_end() -> None:
    own = {1: Holder.NOBODY, 2: Holder.AGENT, 3: Holder.MAINTAINER, 4: Holder.NOBODY, 5: Holder.ATTENTION}
    assert resolve(own, {1: (2,), 2: (3,)}) == {**own, 1: Holder.MAINTAINER, 2: Holder.MAINTAINER}
    looped = resolve(own, {1: (2,), 2: (1,), 4: (1,), 3: (5,)})
    assert looped[1] is Holder.NOBODY and looped[2] is Holder.AGENT  # each by its own conditions
    assert looped[4] is Holder.NOBODY  # outside the cycle: its own and #1's, which is #1's own
    assert looped[3] is Holder.ATTENTION


def test_s091_8_json_is_one_object(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    code, out, _ = run_summary(root, capsys, "--json")
    assert code == 0 and out.count("\n") == 1
    found = json.loads(out)
    assert set(found) == {"repo", "gate", "totals", "split", "text"}  # text: S-091-13
    assert found["repo"] == REPO
    assert found["totals"] == {"issues": 1, "pulls": 1}
    assert found["gate"] == {
        "configured": True,
        "tick": None,
        "tick_error": None,
        "no_tick_reason": "no_launchd",
        "no_tick_fix": None,
        "running": None,
        "running_error": None,
        "dead": None,
        "cause": None,
        "pause": None,
        "result": None,
        "result_error": None,
        "landed": {"number": 8, "at": "2026-11-25T11:00:00+00:00"},
    }
    assert set(found["split"]) == {"maintainer", "agent", "attention", "nobody"}
    assert found["split"]["maintainer"] == {"issues": [4], "pulls": []}
    assert found["split"]["agent"] == {"issues": [], "pulls": [9]}  # its check failed: a session fixes it
    assert not any(found["split"][h] != {"issues": [], "pulls": []} for h in ("attention", "nobody"))
    unconfigured = repo_with_release(tmp_path / "bare")
    _, bare, _ = run_summary(unconfigured, capsys, "--json")
    assert json.loads(bare)["gate"] == {"configured": False}


def test_s091_8_split_numbers_ascend() -> None:
    issues = [Issue(n, "TRIAGED", verdict="opportunity", proposal=True) for n in (30, 4, 17)]
    assert holders(facts(issues=issues)).issues[Holder.MAINTAINER] == (4, 17, 30)


def test_s091_13_json_text_is_the_text_summary_prints(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    landed = Landed(1592, NOW - dt.timedelta(hours=1))
    found = Split({Holder.MAINTAINER: (4,), Holder.NOBODY: (3, 7)}, {Holder.AGENT: (9,)})
    summary = Summary(REPO, GateState(True, landed=landed), 3, 1, found)
    record = summary.record(NOW)
    assert record["text"] == summary.text(NOW) and summary.text(NOW).endswith("\n")
    assert {k: v for k, v in record.items() if k != "text"} == {
        "repo": REPO,
        "gate": summary.gate.record(),
        "totals": {"issues": 3, "pulls": 1},
        "split": found.record(),
    }
    # one fixture both ways at one now: the JSON's text is what the text run prints, byte for
    # byte, the gate line's ages included
    root = configured(repo_with_release(tmp_path / "repo"))
    _, out, _ = run_summary(root, capsys, now=NOW)
    _, as_json, _ = run_summary(root, capsys, "--json", now=NOW)
    assert "last landed #8 1 h ago" in out
    assert json.loads(as_json)["text"] == out


def test_s091_9_summary_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    _, _, fake = run_summary(root, capsys)
    gh = [c for c in fake.seen if c[0] == "gh"]
    # S-094-10: the pull requests' checks in one read, not one per pull request
    assert [
        "gh",
        "pr",
        "list",
        "-R",
        REPO,
        "--json",
        "number,statusCheckRollup,reviewDecision,labels",
        "-L",
        "1000",
    ] in gh
    assert not any(set(c) & WRITES for c in gh)
    assert not any(Path(c[0]).name == "shipmill" or c[1:2] == ["gh"] for c in fake.seen)  # no shipmill gh


def test_1855_summary_prints_the_same_lines_on_a_fixed_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    code, out, _ = run_summary(root, capsys)
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == f"{REPO}: 1 open issue, 1 pull request"
    # the gate line's times are the clock's: no tick, no session, no result, and #8 landed
    assert lines[1].startswith(
        "  gate             no tick recorded (no launchd on this host: the gate may run on another host);"
        " no session runs; no session has ended with a result yet; last landed #8 "
    )
    assert lines[2:] == [
        "  waits on you     1 issue",
        "  agent takes it   1 pull request",
        "  needs attention  none",
        "  waits on nobody  none",
    ]


def test_1855_summary_reads_only_the_watch_rows_its_lines_come_from(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#1855: one watch_state.py run, of the open items' rows alone, as the picture's host
    sections are left out; never the full report, nor one item's"""
    root = configured(repo_with_release(tmp_path / "repo"))
    _, _, fake = run_summary(root, capsys)
    watch = [c for c in fake.seen if c[1].endswith("watch_state.py")]
    assert len(watch) == 1
    assert "--open-items" in watch[0] and "--no-host" in watch[0] and "--item" not in watch[0]


def test_s091_1_a_gate_without_agents_reads_none(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo_with_release(tmp_path / "repo")
    _, out, _ = run_summary(root, capsys)
    assert out.splitlines()[1] == "  gate             none: no [agents] in .github/shipmill.toml"
    assert gate().agents is not None  # the unit facts' gate is configured


class Launchd(SummaryFake):
    """The summary's reads on a Mac whose `launchctl print` exits code: 0 loaded, else not"""

    def __init__(self, code: int) -> None:
        super().__init__()
        self.code = code

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "launchctl":
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, self.code, "state = running\n" if self.code == 0 else "", "")
        return super().__call__(cmd)


def install_job(home: Path) -> Path:
    plist = home / "Library" / "LaunchAgents" / f"{label(REPO)}.plist"
    plist.parent.mkdir(parents=True)
    plist.write_bytes(plistlib.dumps({"Label": label(REPO), "ProgramArguments": ["shipmill", "gate"]}))
    return plist


def test_s091_10_no_tick_names_what_the_hosts_launchd_shows(tmp_path: Path) -> None:
    home = tmp_path / "home"
    off_mac = read_no_tick(REPO, home, "linux", Launchd(0), 501, "shipmill")
    assert off_mac == NoTick(NoTickReason.NO_LAUNCHD, None)
    assert read_no_tick(REPO, home, "darwin", Launchd(0), 501, "shipmill") == NoTick(
        NoTickReason.NO_JOB, f"shipmill launchd {REPO}"
    )
    plist = install_job(home)
    assert read_no_tick(REPO, home, "darwin", Launchd(113), 501, "shipmill") == NoTick(
        NoTickReason.NOT_LOADED, f"launchctl bootstrap gui/501 {plist}"
    )
    loaded = Launchd(0)
    assert read_no_tick(REPO, home, "darwin", loaded, 501, "shipmill") == NoTick(
        NoTickReason.NEVER_TICKED, "shipmill factory"
    )
    assert loaded.seen == [["launchctl", "print", f"gui/501/{label(REPO)}"]]
    shown = {
        NoTickReason.NO_LAUNCHD: "no launchd on this host: the gate may run on another host",
        NoTickReason.NO_JOB: "no launchd job on this host: the gate may run on another host",
        NoTickReason.NOT_LOADED: "launchd job installed but not loaded",
        NoTickReason.NEVER_TICKED: "launchd job loaded, never ticked",
    }
    state = tmp_path / "state"
    state.mkdir()
    for reason, words in shown.items():
        found = read_gate_state(state, True, None, lambda r=reason: NoTick(r, None))  # type: ignore[misc]
        assert found.text(NOW).startswith(f"no tick recorded ({words}); no session runs;")


def test_s091_11_the_summary_prints_the_fix_and_json_carries_the_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    code, out, _ = run_summary(root, capsys, platform="darwin", fake=Launchd(0))
    lines = out.splitlines()
    assert code == 0
    assert lines[1].startswith("  gate             no tick recorded (no launchd job on this host: the gate may run")
    assert lines[2] == f"                   fix: {cli_command()} launchd {REPO}"
    assert lines[3:] == [
        "  waits on you     1 issue",
        "  agent takes it   1 pull request",
        "  needs attention  none",
        "  waits on nobody  none",
    ]
    install_job(root.parent / "home")
    _, out, _ = run_summary(root, capsys, "--json", platform="darwin", fake=Launchd(0))
    gate_record = json.loads(out)["gate"]
    assert (gate_record["no_tick_reason"], gate_record["no_tick_fix"]) == ("never_ticked", f"{cli_command()} factory")


def test_s091_12_a_recorded_tick_reads_no_launchd_job(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    install_job(root.parent / "home")
    state = Git(root).root / ".git" / "shipmill"
    state.mkdir()
    write_tick(state, "QUIET")
    code, out, fake = run_summary(root, capsys, "--json", platform="darwin", fake=Launchd(113))
    assert code == 0 and not any(c[0] == "launchctl" for c in fake.seen)
    gate_record = json.loads(out)["gate"]
    assert (gate_record["no_tick_reason"], gate_record["no_tick_fix"]) == (None, None)
    (state / TICK).write_text("{", encoding="utf-8")
    _, out, fake = run_summary(root, capsys, platform="darwin", fake=Launchd(113))
    assert out.splitlines()[1].startswith(f"  gate             unread {TICK}: ")
    assert not any(c[0] == "launchctl" for c in fake.seen)
    assert GateState(True).fix is None


DEAD = "4bd2a5fd-0000-4000-8000-000000000001"


def died(shown: str, end: End = End.ERROR) -> Dead:
    """A headless session that ended dead, its log's last line shown as the gate records it"""
    return Dead(DEAD, Path("dead.log"), 2708, end is End.AUTH, shown, Deaths(1, NOW), end=end)


def dead_gate(state: Path, dead: Dead) -> GateState:
    """The summary's gate state after a SESSION_DEAD tick whose reason the gate wrote for dead"""
    state.mkdir(exist_ok=True)
    reason = f"{dead.summary()}; starting another for 1 finding(s); fix: {dead.fix}"
    record = TickRecord(NOW - dt.timedelta(minutes=5), "SESSION_DEAD", reason, None, None)
    (state / TICK).write_text(json.dumps(record.record()), encoding="utf-8")
    return read_gate_state(state, True, None)


def test_s091_14_a_dead_sessions_cause_ends_the_gate_line(tmp_path: Path) -> None:
    """#1672: the cause the gate recorded for the dead session ends its line, and --json
    carries it as cause next to dead; null when the gate recorded none"""
    state = tmp_path / "state"
    found = dead_gate(state, died("crashed: getpwuid(): uid not found: 501"))
    assert found.text(NOW) == (
        "SESSION_DEAD 5 min ago: session 4bd2a5fd ended dead; no session runs;"
        " no session has ended with a result yet; no landed pull request in the last 10 commits;"
        " cause: crashed: getpwuid(): uid not found: 501"
    )
    assert found.record()["dead"] == {"session": DEAD, "item": None}
    assert found.record()["cause"] == "crashed: getpwuid(): uid not found: 501"
    # an outside cause the log shows is the cause, before its last line
    limited = dead_gate(state, died("You've hit your limit", End.LIMIT))
    assert limited.text(NOW).endswith("; cause: its log shows a usage limit")
    assert limited.record()["cause"] == "its log shows a usage limit"
    # none recorded: an empty log, or an interactive session, which leaves no log
    for dead in (died(""), Dead(DEAD, None, None, False, "", Deaths(1, NOW), state="failed")):
        silent = dead_gate(state, dead)
        assert "cause:" not in silent.text(NOW) and silent.record()["cause"] is None
        assert silent.record()["dead"] == {"session": DEAD, "item": None}


def test_s091_14_a_long_or_secret_cause_is_cut_and_redacted(tmp_path: Path) -> None:
    """#1672: the gate keeps a log's last line on one line, cut at 200 characters; the summary
    cuts it shorter, with an ellipsis, and never shows what looks like a secret"""
    state = tmp_path / "state"
    shown = last_line('first line\nit\'s "quoted" ' + "y" * 300)
    long = dead_gate(state, died(shown))
    text = long.text(NOW)
    assert "\n" not in text
    cause = text.partition("; cause: ")[2]
    assert len(cause) == 80 and cause.endswith("…") and cause.startswith('it\'s "quoted" yyy')
    assert long.record()["cause"] == shown  # --json carries it whole, as the gate recorded it
    # a key the gate's cut at 200 characters leaves too short to look like one shows no start
    key = "sk1" + "A9" * 30
    cut = dead_gate(state, died(last_line("z" * 180 + " " + key)))
    assert cut.record()["cause"] == "z" * 180 + " [redacted]…"
    assert key[:8] not in cut.text(NOW)
    secret = dead_gate(state, died("auth failed with token=not-a-real-value"))
    assert secret.text(NOW).endswith("; cause: auth failed with token=[redacted]")
    assert secret.record()["cause"] == "auth failed with token=[redacted]"


def test_s091_14_a_cause_that_does_not_print_or_is_damaged(tmp_path: Path) -> None:
    """#1672: a C1 control or a bidi override the gate's last line keeps, escaped in its
    reason, reads as a space, never as itself; a quoted line that isn't a string literal is
    tick.json's error, not a traceback"""
    state = tmp_path / "state"
    shown = last_line("boom \x9b31m \u202eevil")
    found = dead_gate(state, died(shown))
    assert found.text(NOW).endswith("; cause: boom 31m evil")
    assert found.record()["cause"] == "boom 31m evil"
    reason = f"session {DEAD} ended 9 s after its launch; its log's last line: '\\x'; fix: x"
    record = TickRecord(NOW - dt.timedelta(minutes=5), "SESSION_DEAD", reason, None, None)
    (state / TICK).write_text(json.dumps(record.record()), encoding="utf-8")
    damaged = read_gate_state(state, True, None)
    assert damaged.tick is None and damaged.cause is None and damaged.dead is None
    assert damaged.tick_error is not None and "no quoted text" in damaged.tick_error


PAUSED_AT = NOW - dt.timedelta(minutes=12)


@pytest.mark.parametrize(
    ("row", "said", "pause"),
    [
        (
            Row(
                "GATE_PAUSED",
                "limit",
                "until 2026-11-25 14:50 UTC, or once /usage shows room: a usage limit stopped session abc",
                False,
            ),
            "by a usage limit until 2026-11-25 14:50 UTC, or once /usage shows room"
            " (every gate on this host on this credential)",
            {"cause": "limit", "until": "2026-11-25 14:50 UTC, or once /usage shows room"},
        ),
        (
            Row("GATE_PAUSED", "auth", "until the token changes: its token was refused for session abc", False, "fix"),
            "by a refused credential until the token changes (every gate on this host on this credential)",
            {"cause": "auth", "until": "the token changes"},
        ),
        (
            Row("GATE_PAUSED", "disk", "until 2.0 GiB free: no space left on device stopped session abc", False),
            "by a full disk until 2.0 GiB free (every gate on this host)",
            {"cause": "disk", "until": "2.0 GiB free"},
        ),
    ],
)
def test_s091_15_a_paused_gate_line_names_the_pauses_cause_and_end(row: Row, said: str, pause: dict[str, str]) -> None:
    """#1672: a PAUSED tick's line names what paused the gate and when it lifts, from the
    GATE_PAUSED row `shipmill queue` reads, and --json carries it as pause"""
    tick = TickRecord(PAUSED_AT, "PAUSED", "paused", None, None)
    found = facts(row)
    summary = summarize(found, GateState(True, tick), holders(found))
    assert summary.gate.text(NOW).startswith(f"PAUSED 12 min ago {said}: no session runs;")
    assert summary.record(NOW)["gate"]["pause"] == pause  # type: ignore[index]


@pytest.mark.parametrize("tick", ["QUIET", "LAUNCH"])
def test_s091_15_a_pause_that_holds_is_named_whatever_the_last_tick(tick: str) -> None:
    """#2509, D-179: a QUIET tick that falls between two PAUSED ticks still names the pause while its
    GATE_PAUSED row says it holds, on the line and in --json's pause"""
    row = Row(
        "GATE_PAUSED",
        "limit",
        "until 2026-11-25 14:50 UTC, or once /usage shows room: a usage limit stopped session abc",
        False,
    )
    found = facts(row)
    summary = summarize(found, GateState(True, TickRecord(PAUSED_AT, tick, "r", None, None)), holders(found))
    said = "by a usage limit until 2026-11-25 14:50 UTC, or once /usage shows room"
    assert summary.gate.text(NOW).startswith(f"{tick} 12 min ago {said} (every gate on this host on this credential):")
    assert summary.record(NOW)["gate"]["pause"] == {  # type: ignore[index]
        "cause": "limit",
        "until": "2026-11-25 14:50 UTC, or once /usage shows room",
    }


def test_s091_15_no_pause_row_adds_nothing_whatever_the_tick() -> None:
    """#2509: a lifted or expired pause leaves no GATE_PAUSED row (watch_state.py's paused_rows
    gives none once its time has passed), so no tick names one"""
    row = Row("GATE_PAUSED", "auth", "until the token changes: its token was refused for session abc", False)
    for tick in ("PAUSED", "QUIET"):
        found = facts()
        state = GateState(True, TickRecord(PAUSED_AT, tick, "r", None, None))
        summary = summarize(found, state, holders(found))
        assert summary.gate.text(NOW).startswith(f"{tick} 12 min ago: no session runs;")
        assert summary.record(NOW)["gate"]["pause"] is None  # type: ignore[index]
    unconfigured = summarize(facts(row), GateState(False), holders(facts(row)))
    assert unconfigured.record(NOW)["gate"] == {"configured": False}
