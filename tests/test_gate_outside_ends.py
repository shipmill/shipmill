"""Spec 095: a session that ended ok after an outside failure records that failure, not idle:
GitHub's rate limit (github_limit) and a full disk (disk) pause the host, a network failure
the session retried ends nothing (#2493, which replaced D-112's error), and a denied permission
ends nothing and is recorded once per tool (D-113, D-161)"""

import datetime as dt
import json
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import HOST
from shipmill.domain.gate.gate_records import End, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.host_pause import HostPause, Rate
from shipmill.domain.gate.status_report import Problem, ProblemKind, StatusVerdict
from shipmill.domain.items.item import MergeState
from shipmill.domain.reference import ItemRef
from shipmill.forge.budget import Budget
from shipmill.forge.host_rate import rate_of
from shipmill.ops.status_report import Pull, Row, report
from shipmill.store.gate_records import HANDED, load_handed, save_handed
from shipmill.store.host_pause import load_host_pause, save_host_pause
from shipmill.store.host_pauses import host_folder
from shipmill.store.launches import RECORD
from shipmill.store.watch_host import host_pauses

from .status_said import steps
from .test_gate_walk import NOW
from .test_status_picture import REPO, facts, gate, job
from .test_watch_gate_idle import ws

__all__ = ["ws"]  # the fixtures, imported for the tests below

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
NETWORK = failed("fatal: unable to access 'https://github.com/': Could not resolve host: github.com")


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


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "state" / "shipmill" / "host"


# -- S-095-3: the host's record


def test_s095_3_the_host_pause_lives_beside_the_credentials(tmp_path: Path) -> None:
    assert host_folder({"XDG_STATE_HOME": str(tmp_path)}, Path("/home/u")) == tmp_path / "shipmill" / "host"
    assert host_folder({}, Path("/home/u")) == Path("/home/u/.local/state/shipmill/host")
    with pytest.raises(ShipmillError, match="absolute"):
        host_folder({"XDG_STATE_HOME": "rel"}, Path("/home/u"))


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
    with pytest.raises(ShipmillError, match="malformed"):
        load_host_pause(folder, End.DISK)


# -- S-095-6: a disk pause lifts once the floor is free


def test_s095_6_shipmill_status_names_the_disk_pause_with_its_fix() -> None:
    fix = "free space on the file system holding /u/demo: the gate launches again at 2.0 GiB free"
    last = (
        "PAUSED: disk: no space left on device stopped session s0; no session starts until /u/demo "
        f"has 2.0 GiB free, it has 0.1 GiB; fix: {fix}"
    )
    found = report(facts(gate=gate(job=job(last=last))))
    assert found.verdict is StatusVerdict.WAITS_ON_YOU
    assert steps(found) == [("do", f"the gate: {last.removesuffix(f'; fix: {fix}')}", fix)]
    limit = (
        "PAUSED: github_limit: GitHub's rate limit stopped session s0; "
        "no session starts until gh api rate_limit shows room"
    )
    assert report(facts(gate=gate(job=job(last=limit)))).verdict is not StatusVerdict.WAITS_ON_YOU  # it lifts by itself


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
    paused = "the gate starts no session for now: disk until 2.0 GiB free: no space left on device"
    assert report(facts(disk)).machinery.notices == (Problem(ProblemKind.GATE_PAUSED, paused, "free space"),)


# -- S-095-9: a session whose every GitHub call failed ends no_github, save GitHub's rate limit (D-147)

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
    assert found.verdict is StatusVerdict.STUCK
    what = f"the gate: {last.removesuffix(f'; fix: {NO_GITHUB_FIX}')}"
    assert found.machinery.problems == (Problem(ProblemKind.GATE, what, NO_GITHUB_FIX),)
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
    named = Row("GATE_NO_GITHUB", "PRS_OPEN #9", row.detail, False, fix=row.fix)
    pulls = facts(
        Row("PRS_OPEN", REPO, "#9", False, named=(9,)), named, pulls=[Pull(9, False, MergeState.CLEAN, "main")]
    )
    said = f"a session never reached GitHub: #9 {row.detail}"  # #4016: never the watch's word for it
    dead = Problem(ProblemKind.SESSION_WITHOUT_GITHUB, said, row.fix, (ItemRef(REPO, 9),))
    assert report(pulls).machinery.notices == (dead,)
