"""Spec 095: a session that ended ok after an outside failure records that failure, not idle:
GitHub's rate limit (github_limit) and a full disk (disk) pause the host, a network failure
the session retried ends nothing (#2493, which replaced D-112's error), and a denied permission
ends nothing and is recorded once per tool (D-113, D-161)"""

import datetime as dt
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.agents import Mode
from shipmill.commands import history as command
from shipmill.domain.gate.gate_records import Action, End, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.host_pause import DISK_FLOOR, GITHUB_WINDOW, HostPause, Rate
from shipmill.domain.gate.session_state import DEAD_STREAK
from shipmill.domain.items.item import MergeState
from shipmill.errors import ReleaseError
from shipmill.forge.host_rate import rate_of
from shipmill.github_budget import HOST, Bucket, Budget
from shipmill.host.git import Git, state_dir
from shipmill.status import Pull, Row, Verdict, report
from shipmill.store.gate_records import HANDED, load_handed, save_handed
from shipmill.store.host_pause import HostSeams, load_host_pause, save_host_pause
from shipmill.store.host_pauses import host_folder
from shipmill.store.launches import RECORD, load_launch
from shipmill.store.session_log import LOG_TAIL
from shipmill.store.session_waits import DENIED_RECORD
from shipmill.store.watch_host import host_pauses

from .old_tick import Decision
from .test_gate import FakeClaude, checkout
from .test_gate_ends import INIT, OK, SAID, logged
from .test_gate_pause import SESSION as LAUNCHED
from .test_gate_walk import INCIDENT, NOW, Source, cfg, handed, tick
from .test_status_picture import REPO, facts, gate, job
from .test_watch_gate_idle import ws

__all__ = ["checkout", "ws"]  # the fixtures, imported for the tests below

RESET = 1795633200  # 2026-11-25T13:00:00Z


def failed(text: object, tool_use_id: str = "t1") -> dict[str, object]:
    """A user event carrying one failed tool result whose content is text"""
    block = {"type": "tool_result", "tool_use_id": tool_use_id, "content": text, "is_error": True}
    return {"type": "user", "message": {"content": [block]}}


def answered(text: str, tool_use_id: str = "t1") -> dict[str, object]:
    """A user event carrying one tool result that succeeded"""
    block = {"type": "tool_result", "tool_use_id": tool_use_id, "content": text, "is_error": False}
    return {"type": "user", "message": {"content": [block]}}


def used(tool: str, command: str, tool_use_id: str = "t1") -> dict[str, object]:
    block = {"type": "tool_use", "id": tool_use_id, "name": tool, "input": {"command": command}}
    return {"type": "assistant", "message": {"content": [block]}}


GH_LIMIT = failed("gh: API rate limit already exceeded for user ID 1. (HTTP 403)")
DISK_FULL = failed([{"type": "text", "text": "error: unable to write file: No space left on device"}])
DENIED = failed("Permission for this tool use was denied: this session has no approval surface")
NETWORK = failed("fatal: unable to access 'https://github.com/': Could not resolve host: github.com")
DENIALS = {
    **OK,
    "permission_denials": [
        {"tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "rm -rf tmp"}},
        {"tool_name": "Bash", "tool_use_id": "t2", "tool_input": {"command": "ls"}},
        {"tool_name": "WebFetch", "tool_use_id": "t3", "tool_input": {"url": "https://example.com"}},
    ],
}


# -- S-095-1: the cause, read from the failed tool results before ok


# -- S-095-2: handed.json records the new ends; their hands drop and count no attempt


def test_s095_2_handed_json_and_the_watch_read_the_new_ends(ws: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / HANDED
    hands = {f"ISSUES VERIFY_DUE #{n}": Hand(GateSession("s"), NOW, ended=e) for n, e in enumerate(End, start=1)}
    save_handed(path, Handed(hands))
    assert load_handed(path) == Handed(hands)
    assert ws.End is End
    assert ws.idle_rows(path, NOW + dt.timedelta(days=2)) == []


@pytest.mark.parametrize("end", [End.GITHUB_LIMIT, End.DISK])
def test_s095_2_a_hand_that_ended_on_an_outside_cause_drops_never_idle_and_keeps_no_backoff(end: End) -> None:
    hands = {
        "ISSUES VERIFY_DUE #1": Hand(GateSession("a"), NOW, ended=end, errors=2),
        "ISSUES VERIFY_DUE #2": Hand(GateSession("b"), NOW, ended=End.OK),
    }
    found = Handed(hands).settled(["ISSUES VERIFY_DUE #1"], lambda h: NOW, dt.timedelta(hours=24))
    assert found == Handed({"ISSUES VERIFY_DUE #2": Hand(GateSession("b"), NOW, ended=End.OK)})


class HostGate:
    """A headless gate whose host pauses live in folder, the rate probe and free space given"""

    def __init__(self, git: Git, folder: Path, **keys: Any) -> None:
        self.git, self.folder = git, folder
        self.claude = FakeClaude()
        self.agents = cfg(Mode.HEADLESS, **keys)
        self.rate: Rate | None = Rate(False, dt.datetime.fromtimestamp(RESET, tz=dt.UTC))
        self.free = DISK_FLOOR * 10
        self.probed = 0

    def probe(self, bucket: Bucket) -> Rate | None:
        assert bucket == HOST  # a gate with no App spends the host login's budget (S-114-1)
        self.probed += 1
        return self.rate

    def tick(self, now: dt.datetime, signature: str = "sig") -> Decision:
        seams = HostSeams(self.folder, self.probe, lambda _: self.free)
        source = Source({1: [INCIDENT]}, signature=signature)
        return tick(self.git, source, now, self.agents, self.claude, host_seams=seams)

    def ended(self, *events: object) -> None:
        """The launched session's log: these events, written a minute after NOW"""
        logged(state_dir(self.git), *events, session=LAUNCHED, seconds=60)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "state" / "shipmill" / "host"


def test_s095_2_a_session_that_was_denied_a_tool_keeps_its_ok_hand_and_is_not_handed_again(
    checkout: Git, folder: Path
) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, DENIALS)
    for round in range(DEAD_STREAK + 1):  # the unchanged subject waits, as any ok end's does (D-113)
        decision = gate.tick(NOW + dt.timedelta(minutes=10 * (round + 1)))
        assert decision.dead is None and len(gate.claude.started) == 1
    assert len(handed(checkout)) == 1  # its hand kept, not dropped as a caused end's is


# -- S-095-3: the host's record


def test_s095_3_the_host_pause_lives_beside_the_credentials(tmp_path: Path) -> None:
    assert host_folder({"XDG_STATE_HOME": str(tmp_path)}, Path("/home/u")) == tmp_path / "shipmill" / "host"
    assert host_folder({}, Path("/home/u")) == Path("/home/u/.local/state/shipmill/host")
    with pytest.raises(ReleaseError, match="absolute"):
        host_folder({"XDG_STATE_HOME": "rel"}, Path("/home/u"))


def test_s095_3_a_github_limit_end_writes_the_hosts_pause_with_the_spent_resets_reset(
    checkout: Git, folder: Path
) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, GH_LIMIT, OK)
    gate.tick(NOW + dt.timedelta(minutes=10))
    data = json.loads((folder / "github_limit" / "host.json").read_text())
    resets = dt.datetime.fromtimestamp(RESET, tz=dt.UTC)
    assert data == {
        "cause": "github_limit",
        "session": LAUNCHED,
        "at": (NOW + dt.timedelta(minutes=1)).isoformat(),
        "resets_at": resets.isoformat(),
        "bucket": "host",
    }


def test_s095_3_a_disk_end_writes_the_hosts_pause(checkout: Git, folder: Path) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, DISK_FULL, OK)
    gate.free = 100
    gate.tick(NOW + dt.timedelta(minutes=10))
    assert json.loads((folder / "disk.json").read_text()) == {
        "cause": "disk",
        "session": LAUNCHED,
        "at": (NOW + dt.timedelta(minutes=1)).isoformat(),
    }


def test_s095_3_the_rate_reads_the_latest_reset_of_a_spent_resource() -> None:
    at = dt.datetime.fromtimestamp

    def text(core: int) -> str:
        return json.dumps({"resources": {"core": {"remaining": core, "reset": RESET - 600}}})

    def graphql(left: int) -> Budget:
        return Budget(left, 5000, at(RESET, tz=dt.UTC), at(RESET - 3600, tz=dt.UTC))

    assert rate_of(text(0), graphql(0)) == Rate(False, at(RESET, tz=dt.UTC))
    assert rate_of(text(0), graphql(5)) == Rate(False, at(RESET - 600, tz=dt.UTC))
    assert rate_of(text(5), graphql(5)) == Rate(True, None)
    # proves: S-155-11: with no GraphQL reading the rate can't be read; REST's graphql is never read
    assert rate_of(text(5), None) is None
    for bad in ("not json", "{}", json.dumps({"resources": {"core": {"remaining": "1", "reset": 1}}})):
        assert rate_of(bad, graphql(5)) is None


def test_s095_3_a_host_pause_file_shipmill_doesnt_write_is_refused(folder: Path) -> None:
    folder.mkdir(parents=True)
    (folder / "disk.json").write_text(json.dumps({"cause": "github_limit", "session": "s", "at": NOW.isoformat()}))
    with pytest.raises(ReleaseError, match="malformed"):
        load_host_pause(folder, End.DISK)


# -- S-095-4: a host pause starts nothing on any gate and counts no attempt


def test_s095_4_while_the_hosts_pause_holds_any_gate_starts_nothing_and_reads_paused(
    checkout: Git, folder: Path
) -> None:
    pause = HostPause(End.GITHUB_LIMIT, "another-gates-session", NOW, NOW + dt.timedelta(hours=1), bucket=HOST)
    save_host_pause(folder, pause)
    gate = HostGate(checkout, folder)  # a gate that never launched: no dead session of its own
    for minutes in (0, 10, 20):
        decision = gate.tick(NOW + dt.timedelta(minutes=minutes))
        assert decision.action is Action.PAUSED and not gate.claude.started
        assert decision.reason == (
            "github_limit: GitHub's rate limit stopped session another-gates-session on host; "
            "no session starts and no GitHub read is made until gh api rate_limit shows room"
        )


def test_s095_4_a_host_pause_counts_no_attempt_against_the_item_that_hit_it(checkout: Git, folder: Path) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    for round in range(DEAD_STREAK + 1):
        gate.ended(INIT, GH_LIMIT, OK)
        at = NOW + dt.timedelta(days=round + 1)
        save_host_pause(folder, HostPause(End.GITHUB_LIMIT, LAUNCHED, at, None, at, bucket=HOST))  # as a lift leaves it
        decision = gate.tick(at)
        assert decision.action is Action.SESSION_DEAD and decision.work == (INCIDENT,)
        found = load_launch(state_dir(checkout) / RECORD)
        assert found is not None and found.deaths is None


# -- S-095-5: a github_limit pause lifts on the probe, else by the clock


def test_s095_5_the_first_tick_whose_probe_shows_room_lifts_it(checkout: Git, folder: Path) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, GH_LIMIT, OK)
    assert gate.tick(NOW + dt.timedelta(minutes=10)).action is Action.PAUSED
    assert gate.tick(NOW + dt.timedelta(minutes=20)).action is Action.PAUSED  # past no clock: the probe reads none
    gate.rate = Rate(True, None)
    assert gate.tick(NOW + dt.timedelta(minutes=30)).action is not Action.PAUSED
    found = load_host_pause(folder, End.GITHUB_LIMIT, HOST)
    assert found is not None and found.lifted == NOW + dt.timedelta(minutes=30)


@pytest.mark.parametrize("resets", [True, False], ids=["at-its-reset", "an-hour-on"])
def test_s095_5_an_unread_probe_lifts_it_at_its_reset_or_an_hour_after_the_end(
    checkout: Git, folder: Path, resets: bool
) -> None:
    at = NOW + dt.timedelta(minutes=5)
    lifts = at + dt.timedelta(minutes=30) if resets else at + GITHUB_WINDOW
    save_host_pause(folder, HostPause(End.GITHUB_LIMIT, "s0", at, lifts if resets else None, bucket=HOST))
    gate = HostGate(checkout, folder)
    gate.rate = None
    before = gate.tick(lifts - dt.timedelta(minutes=1))
    assert before.action is Action.PAUSED and lifts.isoformat(timespec="minutes") in before.reason
    assert gate.tick(lifts).action is not Action.PAUSED


# -- S-095-6: a disk pause lifts once the floor is free


def test_s095_6_a_disk_pause_holds_below_the_floor_and_lifts_at_it(checkout: Git, folder: Path) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, DISK_FULL, OK)
    gate.free = DISK_FLOOR - 1
    decision = gate.tick(NOW + dt.timedelta(minutes=10))
    assert decision.action is Action.PAUSED
    assert decision.reason.startswith(f"disk: no space left on device stopped session {LAUNCHED}")
    assert f"until {checkout.root} has 2.0 GiB free, it has 2.0 GiB" in decision.reason
    assert decision.reason.endswith(
        f"fix: free space on the file system holding {checkout.root}: the gate launches again at 2.0 GiB free"
    )
    gate.free = DISK_FLOOR
    assert gate.tick(NOW + dt.timedelta(minutes=20)).action is not Action.PAUSED


def test_s095_6_shipmill_status_names_the_disk_pause_with_its_fix() -> None:
    fix = "free space on the file system holding /u/demo: the gate launches again at 2.0 GiB free"
    last = (
        "PAUSED: disk: no space left on device stopped session s0; no session starts until /u/demo "
        f"has 2.0 GiB free, it has 0.1 GiB; fix: {fix}"
    )
    found = report(facts(gate=gate(job=job(last=last))))
    assert found.verdict is Verdict.WAITS
    assert [(r.text, r.fix) for r in found.reasons] == [(f"the gate: {last}", fix)]
    limit = (
        "PAUSED: github_limit: GitHub's rate limit stopped session s0; "
        "no session starts until gh api rate_limit shows room"
    )
    assert report(facts(gate=gate(job=job(last=limit)))).verdict is not Verdict.WAITS  # it lifts by itself


# -- S-095-7, as amended by D-161 (#2487): each denied tool recorded once, no notification


def test_s095_7_a_denied_tool_is_recorded_once_and_the_session_keeps_its_end(checkout: Git, folder: Path) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, DENIALS)
    decision = gate.tick(NOW + dt.timedelta(minutes=10))
    assert decision.dead is None and len(gate.claude.started) == 1  # ended ok: the tick is as without it
    assert decision.denied == (
        f"recorded denied: session {LAUNCHED} was denied Bash (rm -rf tmp): allow it in the gate's allowlist or "
        "[agents.sandbox], or leave it denied",
        f"recorded denied: session {LAUNCHED} was denied WebFetch (https://example.com): allow it in the gate's "
        "allowlist or [agents.sandbox], or leave it denied",
    )
    record = json.loads((state_dir(checkout) / DENIED_RECORD).read_text())
    assert set(record) == {"Bash", "WebFetch"}
    assert record["Bash"] == {
        "command": "rm -rf tmp",
        "session": LAUNCHED,
        "at": (NOW + dt.timedelta(minutes=10)).isoformat(),
        "notified": None,
    }
    gate.ended(INIT, used("Bash", "git push"), DENIED, OK)  # a later denial of a recorded tool
    assert gate.tick(NOW + dt.timedelta(minutes=20)).denied == ()


def test_s095_7_a_denial_read_from_a_tool_result_names_its_tool_use(checkout: Git, folder: Path) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(
        INIT,
        used("Bash", "uvx shipmill gh pr merge 3", "u9"),
        failed("Permission for this tool use was denied", "u9"),
        OK,
    )
    assert gate.tick(NOW + dt.timedelta(minutes=10)).denied == (
        f"recorded denied: session {LAUNCHED} was denied Bash (uvx shipmill gh pr merge 3): allow it in the gate's "
        "allowlist or [agents.sandbox], or leave it denied",
    )


def test_s095_7_a_dead_session_that_was_denied_a_tool_is_recorded_too(checkout: Git, folder: Path) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, {**DENIALS, "subtype": "error_during_execution", "is_error": True})
    decision = gate.tick(NOW + dt.timedelta(minutes=10))
    assert decision.dead is not None and decision.dead.end is End.ERROR
    assert [line.split(":")[1] for line in decision.denied] == [
        f" session {LAUNCHED} was denied Bash (rm -rf tmp)",
        f" session {LAUNCHED} was denied WebFetch (https",
    ]


def test_2487_a_tool_recorded_before_d158_is_not_recorded_again(checkout: Git, folder: Path) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    path = state_dir(checkout) / DENIED_RECORD
    earlier = {"command": "ls", "session": "s0", "at": NOW.isoformat(), "notified": NOW.isoformat()}
    path.write_text(json.dumps({"Bash": earlier}), encoding="utf-8")  # the file's shape is unchanged
    gate.ended(INIT, DENIALS)
    decision = gate.tick(NOW + dt.timedelta(minutes=10))
    assert [line.split(" was denied ")[1].split(" ")[0] for line in decision.denied] == ["WebFetch"]
    record = json.loads(path.read_text())
    assert record["Bash"] == earlier and record["WebFetch"]["notified"] is None


# -- S-095-8: status and the watch print GATE_PAUSED for the host's pause


def test_s095_8_the_watch_prints_gate_paused_for_a_host_pause(ws: ModuleType, folder: Path) -> None:
    resets = NOW + dt.timedelta(minutes=40)
    save_host_pause(folder, HostPause(End.GITHUB_LIMIT, "s1", NOW, resets, bucket=HOST))
    save_host_pause(folder, HostPause(End.DISK, "s2", NOW))
    rows = ws.host_paused_rows(host_pauses(folder))
    assert [(r.state, r.subject) for r in rows] == [("GATE_PAUSED", "github_limit"), ("GATE_PAUSED", "disk")]
    assert rows[0].detail == (
        f"until gh api rate_limit shows room, {resets:%Y-%m-%d %H:%M} UTC by the clock: "
        "GitHub's rate limit stopped session s1 on host"
    )
    assert rows[1].detail == "until 2.0 GiB free: no space left on device stopped session s2" and rows[1].fix
    save_host_pause(folder, HostPause(End.DISK, "s2", NOW, None, NOW))  # lifted: no row
    assert [r.subject for r in ws.host_paused_rows(host_pauses(folder))] == ["github_limit"]
    (folder / "disk.json").write_text(json.dumps({"cause": "disk", "session": 1, "at": NOW.isoformat()}))
    with pytest.raises(ws.Refused):
        ws.host_paused_rows(host_pauses(folder))


def test_s095_8_status_names_the_hosts_pause() -> None:
    disk = Row("GATE_PAUSED", "disk", "until 2.0 GiB free: no space left on device", False, fix="free space")
    text = "\n".join(report(facts(disk)).lines)
    assert "GATE_PAUSED disk until 2.0 GiB free" in text


# -- S-095-9: a session whose every GitHub call failed ends no_github, save GitHub's rate limit (D-147)

REFUSED_GH = failed("Permission to use Bash has been denied.", "g1")
PADDING = [SAID] * (LOG_TAIL // len(json.dumps(SAID)) + 10)  # pushes what comes before it out of the tail
FAILED_RESULT = {**OK, "subtype": "error_max_turns", "is_error": True}


RATE_LIMITED_GH = failed("gh: API rate limit already exceeded for user ID 1. (HTTP 403)", "g2")
# a session whose GitHub calls all failed, one of them on GitHub's rate limit, in the tail or out of it
IN_TAIL = (INIT, used("Bash", "gh pr list", "g1"), REFUSED_GH, used("Bash", "gh pr view 9", "g2"), RATE_LIMITED_GH)
OUT_OF_TAIL = (INIT, used("Bash", "gh pr list", "g2"), RATE_LIMITED_GH, *PADDING)


@pytest.mark.parametrize(
    "lines",
    [(*OUT_OF_TAIL, OK), (*IN_TAIL, FAILED_RESULT), (*OUT_OF_TAIL, FAILED_RESULT)],
    ids=["out-of-the-tail", "in-the-tail-failed-result", "out-of-the-tail-failed-result"],
)
def test_s095_9_a_rate_limit_on_failed_github_calls_pauses_the_host(
    checkout: Git, folder: Path, lines: tuple[object, ...]
) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(*lines)
    decision = gate.tick(NOW + dt.timedelta(minutes=10))
    assert decision.dead is not None and decision.dead.end is End.GITHUB_LIMIT
    found = load_host_pause(folder, End.GITHUB_LIMIT, HOST)
    assert found is not None and found.session == LAUNCHED
    assert gate.tick(NOW + dt.timedelta(minutes=20)).action is Action.PAUSED


def test_s095_9_the_tick_and_history_name_a_no_github_end_as_a_dead_end_with_its_fix(
    checkout: Git, folder: Path
) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, used("Bash", "uvx shipmill==0.235.0 gh issue view 9", "g1"), REFUSED_GH, OK)
    at = NOW + dt.timedelta(minutes=10)
    decision = gate.tick(at)
    log = state_dir(checkout) / "sessions" / f"{LAUNCHED}.log"
    fix = (
        "allow gh and uvx shipmill gh in the gate's allowlist and [agents.sandbox], or fix the GitHub token"
        f" its sessions get; its calls are in {log}"
    )
    assert decision.dead is not None and decision.dead.end is End.NO_GITHUB
    assert decision.action is Action.SESSION_DEAD and len(gate.claude.started) == 1
    assert "never reached GitHub: each of its gh calls was refused or failed" in decision.reason
    assert decision.reason.endswith(f"; fix: {fix}") and decision.dead.fix == fix
    (hand,) = handed(checkout).values()
    assert hand["ended"] == "no_github" and "idle" not in hand  # recorded, and never idle
    (entry,) = [e for e in command.entries(state_dir(checkout), at) if e.tick.action == "SESSION_DEAD"]
    assert "never reached GitHub" in entry.lines()[0] and entry.lines()[0].endswith(f"; fix: {fix}")


NO_GITHUB_FIX = (
    "allow gh and uvx shipmill gh in the gate's allowlist and [agents.sandbox], or fix the GitHub token"
    " its sessions get; its calls are in /u/state/sessions/0b8f.log"
)


def test_s095_9_status_and_the_watch_name_the_dead_end_with_its_fix(ws: ModuleType) -> None:
    last = (
        "SESSION_DEAD: session 0b8f ended 9 s after its launch, it never reached GitHub: each of its gh calls"
        f" was refused or failed; its log's last line: 'Done'; fix: {NO_GITHUB_FIX}"
    )
    found = report(facts(gate=gate(job=job(last=last))))
    assert found.verdict is Verdict.STUCK
    assert [(r.text, r.fix) for r in found.reasons] == [(f"the gate: {last}", NO_GITHUB_FIX)]
    (row,) = ws.dead_rows("l", f"{last}\n", "/logs/gate.log")
    assert row.fix == NO_GITHUB_FIX


def test_s095_9_the_watch_and_status_name_an_item_whose_session_never_reached_github(
    ws: ModuleType, tmp_path: Path
) -> None:
    path = tmp_path / HANDED
    save_handed(
        path,
        Handed(
            {
                "PRS_OPEN #9": Hand(GateSession("0b8f"), NOW, Head("abc", "SUCCESS"), ended=End.NO_GITHUB),
                "ISSUES VERIFY_DUE #3": Hand(GateSession("1c9d"), NOW, ended=End.OK),
            }
        ),
    )
    (row,) = ws.no_github_rows(path, tmp_path / RECORD)
    log = tmp_path / "sessions" / "0b8f.log"
    assert (row.state, row.subject) == ("GATE_NO_GITHUB", "PRS_OPEN #9")
    assert row.detail == "session 0b8f never reached GitHub: each of its gh calls was refused or failed"
    assert row.fix == (
        "allow gh and uvx shipmill gh in the gate's allowlist and [agents.sandbox], or fix the GitHub token"
        f" its sessions get; its calls are in {log}"
    )
    named = Row("GATE_NO_GITHUB", "PRS_OPEN #9", row.detail, False, row.fix)
    pulls = facts(Row("PRS_OPEN", REPO, "#9", False), named, pulls=[Pull(9, False, MergeState.CLEAN, "main")])
    assert f"GATE_NO_GITHUB PRS_OPEN #9 {row.detail}" in "\n".join(report(pulls).lines)
