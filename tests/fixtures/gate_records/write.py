"""Writes the gate's four records (S-169-21) as the installed shipmill writes them, into the
folder it is given. The files beside it are shipmill 0.385.0's, the release before the types and
their codec moved, made with

    uv run --no-project --with shipmill==0.385.0 python write.py <folder>

`read.txt` is what that release reads back from them, each record's repr on a line (read, below).
It called only names that release has until the old gate went (spec 173, S-173-25): to run it on that
release, take it as it was before that. Here it writes by this tree. Every value is made up: it reads
no gate's state, no GitHub and no clock."""

import datetime as dt
import json
import os
import sys
from pathlib import Path

from shipmill.domain.gate.gate_records import (
    Action,
    After,
    Backoff,
    CatchUp,
    End,
    Failing,
    Hand,
    Handed,
    HandedPull,
    HandWhy,
    Head,
    How,
    InFlight,
    Landed,
    LastResult,
    LiveRecord,
    LiveRunning,
    NotTaken,
    Phases,
    PrecheckRun,
    PruneRun,
    Ready,
    Running,
    SandboxRefused,
    SessionEnd,
    SweepMark,
    Switch,
    TickRecord,
    Unpushed,
    WaitFrom,
    Waits,
    WalkRun,
)
from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.domain.gate.launch import Launch, Launches, Process
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.state import StateName
from shipmill.domain.items.step import Step
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.version import Version
from shipmill.forge.tick_read import AS_APP, WITHOUT_APP
from shipmill.policy.refused_key import RefusedKey
from shipmill.store.gate_records import (
    HANDED,
    SESSIONS_JOURNAL,
    TICK,
    TICKS,
    append,
    load_handed,
    load_sessions,
    load_ticks,
    save_handed,
    save_tick,
)
from shipmill.store.launches import RECORD, save_launches
from shipmill.store.session_log import SESSIONS
from tests.refused_keys import MIN_SOAK_DAYS, PLUGIN_UPDATE
from tests.tick_parts import Decision, SessionStart, history_step, load_tick

LOGIN = "login"  # the credential of a gate with no token file
NOW = dt.datetime(2026, 12, 23, 9, 15, tzinfo=dt.UTC)
FIRST = "0b5f7c1e-1111-4111-8111-111111111111"
SECOND = "0b5f7c1e-2222-4222-8222-222222222222"
THIRD = "0b5f7c1e-3333-4333-8333-333333333333"
SHA = "5f3c" * 10
ITEM = {"number": 12, "state": "NEW", "reason": "no walk this tick"}


WAITED = ItemRef("octo/other", 5)  # what an idle hand waits on, which 0.385.0 left out of tick.json


def minutes(count: float) -> dt.timedelta:
    return dt.timedelta(minutes=count)


def whole_tick() -> TickRecord:
    """Every key tick.json can hold, at once"""
    return TickRecord(
        NOW,
        Action.CLAUDE_AUTH.value,
        "claude can't authenticate; run claude setup-token",
        "claude setup-token",
        Failing(NOW - minutes(30), 3),
        Running(FIRST, "ISSUES NEW #12 #14", 12, None),
        InFlight(
            (771, 773),
            (772,),
            (774,),
            Landed(770, NOW - minutes(180)),
            result=LastResult(GateSession(SECOND), ItemLine("PRS_OPEN #8"), NOW - minutes(60)),
            with_person=((775, ("amy", "bob_acme")),),
            drafts=(776,),
            decision=(777,),
            conflicting=(778,),
            default_branch="main",
            handed=(
                HandedPull(772, NOW + minutes(90), HandWhy.RETRY),
                HandedPull(774, None, HandWhy.RUNNING),
                HandedPull(778, None, HandWhy.IDLE, WAITED),
            ),
        ),
        (
            MIN_SOAK_DAYS,
            PLUGIN_UPDATE,
            RefusedKey("[agents.sandbox]", "hosts", "087", "the host", "fix it", why="is bad"),
        ),
        AS_APP,
        PrecheckRun(("repos/octo/demo/issues",), 5, 4, ("moved", "retry_hours")),
        SandboxRefused(SECOND, 2, "curl https://…", "example.org:443", 'hosts = ["example.org"]'),
        ("sandbox grant: host example.org",),
        (31, 32),
        LiveRecord(
            (
                LiveRunning(Running(FIRST, "ISSUES NEW #12", 12, 3), "/work/demo/tmp/wt-12"),
                LiveRunning(Running(THIRD, None, None, None), None),
            ),
            3,
        ),
        SweepMark(False, Backoff(NOW + minutes(60), 2)),
        Phases((("precheck", 0.5), ("change_check", 1.25), ("tier3", 10.0))),
        After(PruneRun(True, "git worktree list failed"), CatchUp("main", 2, How.PULL)),
        Switch(Version(0, 384, 0), Version(0, 385, 0)),
        NotTaken(NOW - minutes(20), (Waits(15, StateName("NEEDS_DECISION"), Holder.MAINTAINER, Step.DECIDE),)),
        {"items": [ITEM], "next": {"takes": [12], "frees": []}},
    )


def hands() -> Handed:
    """A hand of each shape handed.json holds"""
    return Handed(
        {
            "0123456789abcdef": Hand(GateSession(FIRST), NOW),
            "ISSUES NEW #12": Hand(GateSession(FIRST), NOW, idle=True, ended=End.OK, waits=ItemRef("octo/other", 5)),
            "ISSUES VERIFY_DUE #14": Hand(GateSession(FIRST), NOW, ended=End.ERROR, errors=2, until=NOW + minutes(60)),
            "ISSUES NEW #15": Hand(GateSession(SECOND), NOW, idle=True, wake=True),
            "PRS_OPEN #8": Hand(GateSession(SECOND), NOW, Head(SHA, "SUCCESS"), ended=End.NO_GITHUB),
            "PRS_OPEN #9": Hand(GateSession(THIRD), NOW, Head(SHA, None)),
        }
    )


def log(state: Path, session: str, ended: dt.datetime, *events: dict[str, object]) -> None:
    path = state / SESSIONS / f"{session}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    os.utime(path, (ended.timestamp(), ended.timestamp()))


def journals(state: Path) -> None:
    """A launch of two sessions, a stalled tick, and the quiet one that finds them ended; the
    session logs the ends are read from, and gate.json, go once the journals are written"""
    launches = Launches(
        Launch("f1", SECOND, NOW, Process(12, "Wed Dec 23 09:15:10 2026"), item="PRS_OPEN #8", credential=LOGIN),
        (Launch("f2", FIRST, NOW, Process(11, "Wed Dec 23 09:15:05 2026"), item="ISSUES NEW #12", credential=LOGIN),),
    )
    save_launches(state / RECORD, launches)
    work = (Finding("ISSUES", "octo/demo", "NEW #12 #14", True), Finding("PRS_OPEN", "octo/demo", "#8", True))
    decision = Decision(
        Action.LAUNCH,
        "work",
        work,
        walk=WalkRun(True, (1, 2, 3), True, PrecheckRun(("a",), 5, 4, ("moved",))),
        tier=3,
        rows=work,
        starts=(SessionStart(FIRST, NOW + minutes(0.2)), SessionStart(SECOND, NOW + minutes(0.3))),
        ready=(
            Ready(FIRST, 12, NOW - minutes(5), WaitFrom.UPDATED),
            Ready(SECOND, None, NOW - minutes(2), WaitFrom.SEEN),
        ),
    )
    launch = TickRecord(NOW, "LAUNCH", "work", None, None, reads_as=WITHOUT_APP, sweep=SweepMark(True))
    said(history_step(state, launch, NOW + minutes(1), decision, SECOND))
    stalled = TickRecord(NOW + minutes(30), "STALLED", "silent", None, None, Running(FIRST, "ISSUES NEW #12", 30, 30))
    said(history_step(state, stalled, NOW + minutes(31), None, None))
    result: dict[str, object] = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.23}
    log(state, FIRST, NOW + minutes(30), {"type": "system", "subtype": "init", "session_id": FIRST})
    log(state, SECOND, NOW + minutes(28), result | {"session_id": SECOND, "result": "## Landed #8\nmore"})
    quiet = TickRecord(NOW + minutes(60), "QUIET", "no change", None, None)
    idle = Decision(Action.QUIET, "no change", ())
    said(history_step(state, quiet, NOW + minutes(61), idle, None, lambda pid: None, "octo/demo"))
    left = (Unpushed("tmp/wt-12", "feat/12-x", SHA, 2),)
    end = SessionEnd(
        THIRD,
        "ISSUES NEW #14",
        NOW,
        NOW + minutes(9),
        540,
        "error_during_execution",
        0.5,
        "limit",
        True,
        None,
        (),
        left,
    )
    append(state / SESSIONS_JOURNAL, end.record())
    for path in (state / SESSIONS).iterdir():
        path.unlink()
    (state / SESSIONS).rmdir()
    (state / RECORD).unlink()


def said(error: str | None) -> None:
    if error is not None:
        raise SystemExit(error)


def write(state: Path) -> None:
    """The four records in state, and tick.json's two other shapes under their own names"""
    save_tick(state / TICK, whole_tick())
    save_tick(state / "tick-quiet.json", TickRecord(NOW, "QUIET", "no change", None, None))
    below = Switch(Version(0, 385, 0), Version(0, 200, 0), "0.200.0 is below 0.286.0")
    floor = TickRecord(NOW, "QUIET", "no change", None, None, switched=below, items={"items": [ITEM]})
    save_tick(state / "tick-below-floor.json", floor)
    save_handed(state / HANDED, hands())
    journals(state)


def read(state: Path) -> str:
    """What the installed shipmill's readers give for the files in state, each record's repr on a
    line: a repr names the class and each field, never the module, so it tells a value read apart
    from the same one read wrong whichever module holds the type"""
    ticks = [load_tick(state / name) for name in (TICK, "tick-quiet.json", "tick-below-floor.json")]
    hands = [f"{key}: {hand!r}" for key, hand in load_handed(state / HANDED).hands.items()]
    lines = [repr(line) for line in load_ticks(state / TICKS)]
    ends = [repr(end) for end in load_sessions(state / SESSIONS_JOURNAL).values()]
    return "\n".join([*map(repr, ticks), *hands, *lines, *ends]) + "\n"


def rewritten(kept: str, waited: str | None = None) -> str:
    """The text of a tick.json of 0.385.0 as this tree writes it: each handed pull request has `waits`
    (S-138-11), null as that release kept none, save waited, what the idle one of `whole_tick` waits on"""
    tick = json.loads(kept)
    for entry in (tick["in_flight"] or {}).get("handed", ()):
        entry["waits"] = waited if entry["why"] == HandWhy.IDLE else None
    return json.dumps(tick, indent=2) + "\n"


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    write(folder)
    (folder / "read.txt").write_text(read(folder), encoding="utf-8")
