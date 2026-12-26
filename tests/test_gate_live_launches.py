"""Spec 116 (#2211): [agents] max_sessions, and gate.json recording every live launch, each one
checked on its own every tick. The process table, the stop, and GitHub's claim refs are injected,
so no test signals a process it didn't start"""

import datetime as dt
import json
import os
import tomllib
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.agents import AgentsConfig, Mode
from shipmill.autonomy import Hold
from shipmill.config import Table
from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.credential import Token
from shipmill.domain.gate.gate_records import LIVE, Action, End, Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.launch import Claimed, Launch, Launches, Process
from shipmill.errors import ReleaseError
from shipmill.host.git import Git, state_dir
from shipmill.host.sandbox import Sandbox
from shipmill.store.gate_records import HANDED, TICK, load_handed, save_handed
from shipmill.store.launches import RECORD, load_launch, load_launches, save_launch, save_launches
from shipmill.store.session_log import SessionLog

from .claims_hub import FakeHub, take
from .old_tick import Decision, tick_record
from .test_gate import NO_PRUNE, FakeClaude, bg
from .test_gate_ended_hands import ENDS
from .test_gate_headless import STARTED, Reads
from .test_gate_walk import NOW, REPO
from .test_sandbox_launch import checkout
from .tick_cases import gate

# the fixture, imported for the tests below: a clone with a commit, since a launch above
# max_sessions 1 adds a worktree at it (S-116-10)
__all__ = ["checkout"]

NEWEST = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER = uuid.UUID("22222222-2222-4222-8222-222222222222")
FRESH = uuid.UUID("33333333-3333-4333-8333-333333333333")  # the session a launch here starts
PIDS = {NEWEST: 5001, OTHER: 5002}
MINUTE = dt.timedelta(minutes=1)


def filled() -> FakeClaude:
    """#2212: a session the gate didn't launch, which, with one live launch, fills max_sessions 2"""
    return FakeClaude([bg("x", "busy", "working")])


def agents(max_sessions: int = 1, stall_minutes: int = 30) -> AgentsConfig:
    return AgentsConfig(
        prompt="/t",
        prs=False,
        retry_hours=24,
        mode=Mode.HEADLESS,
        stall_minutes=stall_minutes,
        max_sessions=max_sessions,
    )


def parsed(text: str) -> AgentsConfig:
    return AgentsConfig.parse(Table(tomllib.loads('[agents]\nprompt = "/t"\n' + text), "shipmill.toml").table("agents"))


def launch(session: uuid.UUID, item: str, *, claims: Claimed | None = None, worktree: Path | None = None) -> Launch:
    """A headless launch of session 20 minutes before NOW"""
    process = Process(PIDS[session], STARTED)
    return Launch(f"f-{item}", str(session), NOW - 20 * MINUTE, process, item=item, claims=claims, worktree=worktree)


def holder(session: uuid.UUID) -> Holder:
    return Holder(f"gate {session}")


def until(minutes: int) -> Until:
    return Until.at(NOW + dt.timedelta(minutes=minutes))


def running(*alive: uuid.UUID) -> Callable[[int], str | None]:
    """A process table where the processes of alive run, every other pid gone"""
    pids = {PIDS[s] for s in alive}

    def read(pid: int) -> str | None:
        return STARTED if pid in pids else None

    return read


def logged(git: Git, session: uuid.UUID, *events: object, at: dt.datetime) -> None:
    """session's stream-json log of events, last written at at"""
    log = SessionLog.of(state_dir(git), str(session)).path
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    os.utime(log, (at.timestamp(), at.timestamp()))


@dataclass
class Stops:
    """The stop the gate is given: records each pid it was asked to signal"""

    pids: list[int] = field(default_factory=list)

    def __call__(self, pid: int) -> bool:
        self.pids.append(pid)
        return True


@dataclass
class Where(FakeClaude):
    """FakeClaude that records the directory each headless session started in"""

    workspaces: list[Path] = field(default_factory=list)

    def start(
        self,
        workspace: Path,
        name: str,
        text: str,
        session: uuid.UUID,
        log: Path,
        env: Mapping[str, str] | None = None,
        token: Token | None = None,
        *,
        maintainer: str,
        sandbox: Sandbox | None = None,
    ) -> int:
        self.workspaces.append(workspace)
        return FakeClaude.start(
            self, workspace, name, text, session, log, env, token, maintainer=maintainer, sandbox=sandbox
        )


def run(
    git: Git,
    config: AgentsConfig,
    *,
    started: Callable[[int], str | None],
    claude: FakeClaude | None = None,
    stop: Stops | None = None,
    hub: FakeHub | None = None,
    dry_run: bool = False,
) -> tuple[Decision, str | None, dict[str, object]]:
    """One tick; its decision, the session it launched, and `shipmill gate --json`'s record"""
    decision, launched, waiting, pruned = gate(
        git,
        REPO,
        lambda: config,
        claude or FakeClaude(),
        Reads(),
        NOW,
        Hold,
        NO_PRUNE,
        dry_run=dry_run,
        login=lambda: "amy",
        started=started,
        new_session=lambda: FRESH,
        stop=stop,
        claims=None if hub is None else (lambda: hub),
    )
    return decision, launched, tick_record(decision, launched, waiting, pruned, dry_run)


def raw(git: Git) -> dict[str, object]:
    found = json.loads((state_dir(git) / RECORD).read_text(encoding="utf-8"))
    assert isinstance(found, dict)
    return found


def keys_in(value: object) -> set[str]:
    """Every key of every JSON object in value, however deep"""
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys_in(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys_in(v)}
    return set()


# -- S-116-1: the cap


def test_s116_1_max_sessions_defaults_to_1_and_reads_1_to_8() -> None:
    assert parsed("").max_sessions == 1
    assert [parsed(f"max_sessions = {n}\n").max_sessions for n in range(1, 9)] == list(range(1, 9))


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("0", "max_sessions must be in 1..8, got 0"),
        ("9", "max_sessions must be in 1..8, got 9"),
        ("-1", "max_sessions must be in 1..8, got -1"),
        ('"2"', "max_sessions must be an integer, got '2'"),
        ("2.0", "max_sessions must be an integer, got 2.0"),
        ("true", "max_sessions must be an integer, got True"),
    ],
)
def test_s116_1_the_config_refuses_max_sessions_that_isnt_an_integer_from_1_to_8(value: str, message: str) -> None:
    with pytest.raises(ReleaseError, match=message):
        parsed(f"max_sessions = {value}\n")


# -- S-116-2: at max_sessions 1 nothing a reader sees changes


def test_s116_2_at_max_sessions_1_a_launch_starts_in_the_checkout_and_writes_no_live_nor_worktree(
    checkout: Git,
) -> None:
    claude = Where()

    decision, launched, record = run(checkout, agents(), started=running(), claude=claude)

    assert decision.action is Action.LAUNCH and launched == str(FRESH)
    assert claude.workspaces == [checkout.root]
    assert not {LIVE, "worktree"} & set(raw(checkout))
    assert not {LIVE, "worktree"} & keys_in(json.loads((state_dir(checkout) / TICK).read_text(encoding="utf-8")))
    assert not {LIVE, "worktree"} & keys_in(record)
    found = load_launches(state_dir(checkout) / RECORD)
    assert found is not None and found.live is None and found.newest.worktree is None


@pytest.mark.parametrize(("log_grew", "action"), [(1, Action.RUNNING), (40, Action.STALLED)])
def test_s116_2_at_max_sessions_1_a_live_session_decides_running_or_stalled_as_before(
    checkout: Git, log_grew: int, action: Action
) -> None:
    path = state_dir(checkout) / RECORD
    save_launch(path, launch(NEWEST, "NEW #842"))
    before = path.read_text(encoding="utf-8")
    logged(checkout, NEWEST, *ENDS[End.OK][:1], at=NOW - log_grew * MINUTE)
    stop = Stops()

    decision, launched, record = run(checkout, agents(), started=running(NEWEST), stop=stop)

    assert (decision.action, launched) == (action, None)
    assert decision.running is not None and decision.running.session == str(NEWEST)
    assert stop.pids == ([] if action is Action.RUNNING else [PIDS[NEWEST]])
    if action is Action.RUNNING:
        assert path.read_text(encoding="utf-8") == before
    assert not {LIVE, "worktree"} & set(raw(checkout))
    assert not {LIVE, "worktree"} & keys_in(record)


# -- S-116-3: gate.json holds the newest launch as today's object, and live


def test_s116_3_above_1_a_launch_writes_live_and_its_worktree(checkout: Git) -> None:
    claude = Where()

    decision, _, _ = run(checkout, agents(max_sessions=2), started=running(), claude=claude)

    assert decision.action is Action.LAUNCH
    data = raw(checkout)
    tree = checkout.root.absolute() / ".claude" / "worktrees" / f"gate-{FRESH}"  # its own (S-116-10)
    assert data[LIVE] == [] and data["worktree"] == str(tree)
    assert data["session"] == str(FRESH) and data["mode"] == "headless"  # today's object, at the top
    assert claude.workspaces == [tree]


def test_s116_3_live_holds_every_other_launch_each_with_its_worktree_and_reads_back(checkout: Git) -> None:
    path = state_dir(checkout) / RECORD
    tree = checkout.root.absolute()
    newest, other = launch(NEWEST, "NEW #842", worktree=tree), launch(OTHER, "NEW #900", worktree=tree)

    save_launches(path, Launches(newest, (other,)))

    data = raw(checkout)
    assert data["session"] == str(NEWEST) and data["worktree"] == str(tree)
    entries = data[LIVE]
    assert isinstance(entries, list) and [e["session"] for e in entries] == [str(OTHER)]
    assert entries[0]["worktree"] == str(tree) and entries[0]["pid"] == PIDS[OTHER]
    assert load_launches(path) == Launches(newest, (other,))
    assert load_launch(path) == newest
    save_launch(path, newest)  # rewriting the newest, as a renewal does, keeps live
    assert load_launches(path) == Launches(newest, (other,))


def test_s116_3_a_gate_json_written_before_spec_116_reads_as_one_launch(checkout: Git) -> None:
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    before = {
        "fingerprint": "f",
        "session": str(NEWEST),
        "item": "NEW #842",
        "at": (NOW - 20 * MINUTE).isoformat(),
        "mode": "headless",
        "pid": PIDS[NEWEST],
        "started": STARTED,
    }
    path.write_text(json.dumps(before), encoding="utf-8")

    found = load_launches(path)

    newest = Launch("f", str(NEWEST), NOW - 20 * MINUTE, Process(PIDS[NEWEST], STARTED), item="NEW #842")
    assert found == Launches(newest, None) and found.others == ()
    assert load_launch(path) == newest


@pytest.mark.parametrize(
    "live",
    [
        {"not": "a list"},
        [{"fingerprint": "f", "session": "x", "at": NOW.isoformat()}],  # an interactive launch
        "same session",
    ],
)
def test_s116_3_gate_json_refuses_a_malformed_live(checkout: Git, live: object) -> None:
    path = state_dir(checkout) / RECORD
    save_launch(path, launch(NEWEST, "NEW #842"))
    data = raw(checkout)
    entries = [{k: v for k, v in data.items()}] if live == "same session" else live
    path.write_text(json.dumps(data | {LIVE: entries}), encoding="utf-8")
    with pytest.raises(ReleaseError, match="malformed"):
        load_launches(path)


def test_a_save_never_writes_over_the_gate_json_a_reader_holds(checkout: Git) -> None:
    path = state_dir(checkout) / RECORD
    save_launch(path, launch(OTHER, "NEW #900"))
    before = path.read_text(encoding="utf-8")
    with path.open(encoding="utf-8") as reader:
        save_launches(path, Launches(launch(NEWEST, "NEW #842"), (launch(OTHER, "NEW #900"),)))
        assert reader.read() == before  # the whole old record: the new one is moved into its place
    assert load_launches(path) == Launches(launch(NEWEST, "NEW #842"), (launch(OTHER, "NEW #900"),))
    assert not list(path.parent.glob("*.tmp")) and not list(path.parent.glob(".*.tmp"))


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"at": "2026-12-01T10:00:00"}, "at has no time zone"),
        ({"at": 5}, "at must be a timestamp string"),
        ({"fingerprint": None}, "fingerprint must be a string"),
        ({"session": 5}, "session must be a string"),
        ({"session": None}, "session must be a string"),
    ],
)
def test_gate_json_refuses_a_launch_whose_time_or_names_are_malformed(
    checkout: Git, change: dict[str, object], why: str
) -> None:
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    interactive = {"fingerprint": "f", "session": "s1", "at": NOW.isoformat()}
    path.write_text(json.dumps(interactive | change), encoding="utf-8")
    with pytest.raises(ReleaseError, match=why):
        load_launches(path)


def test_a_malformed_gate_json_is_kept_not_deleted(checkout: Git) -> None:
    """It names the sessions still running, so its fix checks them first and moves it aside"""
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[]\n", encoding="utf-8")
    with pytest.raises(ReleaseError, match="gate.json is malformed") as raised:
        load_launches(path)
    assert "delete" not in str(raised.value) and "still run" in str(raised.value)
    assert raised.value.fix == f"check that no session {path} names still runs, then mv {path} {path}.malformed"


# -- S-116-4: each launch is checked on its own; an ended one leaves live


@pytest.mark.parametrize(("end", "kept"), [(End.OK, True), (End.ERROR, True), (End.LIMIT, False)])
def test_s116_4_an_ended_live_launch_records_its_end_on_its_hands_releases_its_claims_and_leaves_live(
    checkout: Git, end: End, kept: bool
) -> None:
    state = state_dir(checkout)
    hub = FakeHub()
    take(hub, Claim(ClaimNumber(900), holder(OTHER), until(30)))
    take(hub, Claim(ClaimNumber(842), holder(NEWEST), until(30)))
    hub.calls.clear()
    other = launch(OTHER, "NEW #900", claims=Claimed(holder(OTHER), (900,), until(30).value))
    newest = launch(NEWEST, "NEW #842", claims=Claimed(holder(NEWEST), (842,), until(30).value))
    save_launches(state / RECORD, Launches(newest, (other,)))
    hands = {
        "ISSUES NEW #900": Hand(GateSession(str(OTHER)), NOW - 20 * MINUTE),
        "ISSUES NEW #842": Hand(GateSession(str(NEWEST)), NOW - 20 * MINUTE),
    }
    save_handed(state / HANDED, Handed(hands))
    logged(checkout, OTHER, *ENDS[end], at=NOW - 2 * MINUTE)
    logged(checkout, NEWEST, *ENDS[End.OK][:1], at=NOW - MINUTE)

    decision, launched, _ = run(checkout, agents(max_sessions=2), started=running(NEWEST), claude=filled(), hub=hub)

    assert (decision.action, launched) == (Action.RUNNING, None)  # the newest stays live and running
    assert decision.running is not None and decision.running.session == str(NEWEST)
    found = load_launches(state / RECORD)
    assert found == Launches(newest, ())  # the ended one left live; the newest is untouched
    after = load_handed(state / HANDED).hands
    assert after["ISSUES NEW #842"] == hands["ISSUES NEW #842"]  # the running one's hand: no end
    if kept:
        assert after["ISSUES NEW #900"].ended is end
        assert (after["ISSUES NEW #900"].until is not None) is (end is End.ERROR)  # spec 089's backoff
    else:
        assert "ISSUES NEW #900" not in after  # a limit end drops its hand (S-089-4)
    assert Claim.parse(hub.commits[hub.refs["refs/shipmill/claims/900"]].message) == Claim(
        ClaimNumber(900), holder(OTHER), Until.at(NOW)
    )  # released: it lapses at once
    assert Claim.parse(hub.commits[hub.refs["refs/shipmill/claims/842"]].message) == Claim(
        ClaimNumber(842), holder(NEWEST), until(30)
    )  # the running one's: untouched


def test_s116_4_a_live_launch_still_running_holds_the_tick_once_the_newest_ended(checkout: Git) -> None:
    state = state_dir(checkout)
    other, newest = launch(OTHER, "NEW #900"), launch(NEWEST, "NEW #842")
    save_launches(state / RECORD, Launches(newest, (other,)))
    logged(checkout, OTHER, *ENDS[End.OK][:1], at=NOW - MINUTE)
    logged(checkout, NEWEST, *ENDS[End.OK], at=NOW - 2 * MINUTE)
    claude = filled()

    decision, launched, _ = run(checkout, agents(max_sessions=2), started=running(OTHER), claude=claude)

    assert (decision.action, launched) == (Action.RUNNING, None) and not claude.started
    assert decision.running is not None and decision.running.session == str(OTHER)
    assert load_launches(state / RECORD) == Launches(newest, (other,))


def test_s116_4_a_dry_run_reads_each_launch_and_writes_nothing(checkout: Git) -> None:
    state = state_dir(checkout)
    other, newest = launch(OTHER, "NEW #900"), launch(NEWEST, "NEW #842")
    save_launches(state / RECORD, Launches(newest, (other,)))
    save_handed(state / HANDED, Handed({"ISSUES NEW #900": Hand(GateSession(str(OTHER)), NOW - 20 * MINUTE)}))
    before = {name: (state / name).read_bytes() for name in (RECORD, HANDED)}
    logged(checkout, OTHER, *ENDS[End.OK], at=NOW - 2 * MINUTE)
    logged(checkout, NEWEST, *ENDS[End.OK][:1], at=NOW - MINUTE)

    decision, _, _ = run(checkout, agents(max_sessions=2), started=running(NEWEST), claude=filled(), dry_run=True)

    assert decision.action is Action.RUNNING
    assert {name: (state / name).read_bytes() for name in (RECORD, HANDED)} == before


# -- S-116-5: a stalled live launch is stopped as spec 048 stops one, the others not


def test_s116_5_of_two_live_launches_only_the_one_silent_for_stall_minutes_is_stopped(checkout: Git) -> None:
    state = state_dir(checkout)
    other, newest = launch(OTHER, "NEW #900"), launch(NEWEST, "NEW #842")
    save_launches(state / RECORD, Launches(newest, (other,)))
    logged(checkout, OTHER, *ENDS[End.OK][:1], at=NOW - 40 * MINUTE)  # silent past stall_minutes
    logged(checkout, NEWEST, *ENDS[End.OK][:1], at=NOW - MINUTE)
    stop = Stops()

    decision, launched, _ = run(
        checkout, agents(max_sessions=2, stall_minutes=30), started=running(NEWEST, OTHER), stop=stop
    )

    assert stop.pids == [PIDS[OTHER]]  # the newest runs on, untouched
    assert (decision.action, launched) == (Action.RUNNING, None)
    assert decision.running is not None and decision.running.session == str(NEWEST)
    found = load_launches(state / RECORD)
    assert found is not None and found.newest == newest
    (stopped,) = found.others  # it stays live until its process is gone
    assert stopped.session == str(OTHER) and stopped.stopped == NOW


def test_s116_5_a_stalled_newest_is_stopped_and_a_running_live_launch_is_not(checkout: Git) -> None:
    state = state_dir(checkout)
    other, newest = launch(OTHER, "NEW #900"), launch(NEWEST, "NEW #842")
    save_launches(state / RECORD, Launches(newest, (other,)))
    logged(checkout, OTHER, *ENDS[End.OK][:1], at=NOW - MINUTE)
    logged(checkout, NEWEST, *ENDS[End.OK][:1], at=NOW - 40 * MINUTE)
    stop = Stops()

    decision, _, _ = run(checkout, agents(max_sessions=2, stall_minutes=30), started=running(NEWEST, OTHER), stop=stop)

    assert decision.action is Action.STALLED and stop.pids == [PIDS[NEWEST]]
    found = load_launches(state / RECORD)
    assert found is not None and found.others == (other,) and found.newest.stopped == NOW


def test_s116_5_a_stalled_live_launch_whose_process_is_gone_next_tick_ends_error(checkout: Git) -> None:
    state = state_dir(checkout)
    other = launch(OTHER, "NEW #900")
    save_launches(state / RECORD, Launches(launch(NEWEST, "NEW #842"), (other,)))
    save_handed(state / HANDED, Handed({"ISSUES NEW #900": Hand(GateSession(str(OTHER)), NOW - 20 * MINUTE)}))
    logged(checkout, OTHER, *ENDS[End.OK], at=NOW - 40 * MINUTE)
    logged(checkout, NEWEST, *ENDS[End.OK][:1], at=NOW - MINUTE)
    config = agents(max_sessions=2, stall_minutes=30)

    run(checkout, config, started=running(NEWEST, OTHER), stop=Stops())
    run(checkout, config, started=running(NEWEST), claude=filled(), stop=Stops())

    assert load_handed(state / HANDED).hands["ISSUES NEW #900"].ended is End.ERROR  # stopped: error (spec 048)
    found = load_launches(state / RECORD)
    assert found is not None and found.others == ()
