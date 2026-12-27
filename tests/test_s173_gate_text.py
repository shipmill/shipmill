"""Spec 173, slice 18: what `shipmill gate` prints of a tick: `--json` (`domain/gate/tick_answer.py`) and the lines
of its log (`views/gate.py`). `holds` names the old whole-tick cases each test holds"""

import datetime as dt
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

from shipmill.domain.gate.checkout import Detached
from shipmill.domain.gate.credential import ClaudeAuth, CredentialKind
from shipmill.domain.gate.decision import Checks, Handing, TickDecision, TickFacts, TickWalk, WalkSaid, walk_decided
from shipmill.domain.gate.gate_records import (
    NO_APP,
    Action,
    Backoff,
    CatchUp,
    How,
    InFlight,
    Landed,
    LiveRecord,
    LiveRunning,
    PrecheckRun,
    PruneDue,
    PruneRun,
    Reader,
    ReadsAs,
    Running,
    SandboxRefused,
    Switch,
    WalkRun,
)
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.launched import OneLaunch, TickLaunch
from shipmill.domain.gate.listing import Listed
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.session_waits import Asked, Waiting
from shipmill.domain.gate.start import Held
from shipmill.domain.gate.tick_answer import answer
from shipmill.domain.gate.tick_report import TickBeside, TickReport, TickTold, said_beside
from shipmill.domain.gate.walk_records import Questions, StartHeld, Swept
from shipmill.domain.gate.walked import Walked
from shipmill.domain.gate.worktrees import Judged, TreeVerdict, Worktree
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.triage_states import states
from shipmill.domain.items.walk import Next
from shipmill.domain.release.version import Version
from shipmill.policy.refused_key import RefusedKey
from shipmill.store.gate_snapshot import not_taken
from shipmill.views.gate import decided, stamped, tick_lines

from .old_cases import holds
from .tick_world import NOW, issue

MINUTE = dt.timedelta(minutes=1)
WALKED = WalkRun(True, (1, 2, 3), False)
QUIET = "nothing needs an agent; read tiers 1-7"
REFUSAL = RefusedKey("[agents]", "plugin_update", "031", "nothing", "remove it")


@dataclass(frozen=True)
class Plugin:
    said: tuple[str, ...] = ()

    def loads(self) -> None:
        return None

    def lines(self) -> list[str]:
        return list(self.said)

    def record(self) -> dict[str, object]:
        return {"version": "0.1.0"}


@dataclass(frozen=True)
class Verdict:
    """A GitHub or hooks verdict"""

    problem: str | None = None
    unread: bool = False
    timed_out: bool = False
    notices: tuple[str, ...] = ()
    fix: str | None = "mend it"
    outage: bool = False
    skipped: bool = False

    @property
    def ok(self) -> bool:
        return self.problem is None

    @property
    def failed(self) -> bool:
        return not self.ok and not self.unread

    def reason(self) -> str:
        return str(self.problem)

    def line(self) -> str:
        return f"{self.problem}: {self.fix}"

    def record(self) -> dict[str, object]:
        return {"ok": self.ok, "problem": self.problem}


def walk(run: WalkRun = WALKED, **more: Any) -> TickWalk:
    said = {k: more.pop(k) for k in ("questions", "held", "upgrades", "permissions") if k in more}
    return TickWalk(WalkSaid(run, **said), **more)


def quiet(**more: Any) -> TickReport:
    return report(TickDecision(Action.QUIET, QUIET, walk=walk()), **more)


def report(decision: TickDecision, launch: OneLaunch | None = None, **more: Any) -> TickReport:
    launched = TickLaunch(replace(launch or OneLaunch(decision), decision=decision))
    given: dict[str, Any] = {"waiting": (), "told": TickTold(), "beside": TickBeside()} | more
    return TickReport(launched, given.pop("waiting"), given.pop("told"), given.pop("beside"), **given)


def launching(**facts: Any) -> TickDecision:
    handing = Handing(issue(3), 6, finished=("old",))
    return TickDecision(Action.LAUNCH, "ISSUES NEW #3 needs an agent (tier 6)", TickFacts(**facts), handing=handing)


def tree(path: str, branch: str) -> Judged:
    return Judged(Worktree(Path(path), "abc", branch), path, NOW, 30, TreeVerdict.REMOVABLE, None)


# -- --json


KEYS = (
    *("action", "reason", "work", "stopped", "launched", "identity", "waiting", "pruned", "prune", "catch_up"),
    *("mode", "decisions", "loaded", "switched", "detached", "hooks", "auth", "preflight", "dead", "walk", "item"),
    *("running", "in_flight", "reads_as", "history_error"),
)


@holds(
    "test_gate_stalled::test_s048_16_json_prints",
    "test_questions_limit::test_s120_6",
    "test_gate_held::test_s130_14_gate_json",
    "test_gate_not_taken::test_a_tick_without",
)
def test_a_tick_with_nothing_to_say_answers_every_key_and_no_more() -> None:
    found = answer(quiet(), dry_run=False)
    assert tuple(found) == KEYS
    empty: dict[str, object] = {"work": [], "stopped": [], "waiting": [], "pruned": [], "decisions": []}
    said = {"action": "QUIET", "reason": QUIET, "auth": "login", "prune": {"ran": False, "error": None}}
    assert found == dict.fromkeys(KEYS) | empty | said


def test_a_walk_answers_how_far_it_went_and_its_pre_check_only_when_it_ran_one() -> None:
    bare = {"change": True, "tiers": [1, 2, 3], "sweep": False, "sweep_backoff": None}
    assert answer(quiet(walk=WALKED), False)["walk"] == bare
    run = replace(WALKED, precheck=PrecheckRun(("head",), 3, 2, ("moved",)), backoff=Backoff(NOW, 2))
    checked = {"moved": ["head"], "requests": 3, "not_modified": 2, "why": ["moved"]}
    backed = {"until": NOW.isoformat(), "count": 2}
    assert answer(quiet(walk=run), False)["walk"] == bare | {"sweep_backoff": backed, "precheck": checked}


@holds(
    "test_questions_limit::test_s120_6",
    "test_gate_held::test_s130_14_gate_json",
    "test_gate_not_taken::test_a_quiet",
)
def test_the_limit_the_held_the_waiting_and_the_live_are_there_only_when_the_tick_found_them(tmp_path: Path) -> None:
    held = StartHeld(((10, (Clause.SPEC,)), (9, (Clause.BLOCKER,))))
    said = walk(questions=Questions(2, (8, 12), (7,)), held=held)
    running = Running("s1", "ISSUES NEW #3", 5, 0)
    beside = TickBeside(live=LiveRecord((LiveRunning(running, "wt"),), 3), not_taken=not_taken(kept(tmp_path)))
    found = answer(report(TickDecision(Action.QUIET, QUIET, walk=said), beside=beside), False)
    assert tuple(found) == (*KEYS, "questions", "held", "not_taken", "live", "max_sessions")
    assert found["questions"] == {"limit": 2, "waiting": [8, 12], "held": [7], "free": 1}
    assert json.dumps(found["held"]) == '{"10": ["spec"], "9": ["blocker"]}'  # in walk order
    assert (found["live"], found["max_sessions"]) == ([running.record() | {"worktree": "wt"}], 3)
    waits = found["not_taken"]
    assert isinstance(waits, dict) and (waits["at"], waits["count"]) == (NOW.isoformat(), 4)
    assert waits["issues"] == [
        {"number": 12, "state": "NEEDS_DECISION", "holder": "maintainer", "step": "decide"},
        {"number": 15, "state": "WITH_PERSON", "holder": "maintainer", "step": "person"},
        {"number": 20, "state": "BLOCKED", "holder": "nobody", "step": None},
        {"number": 21, "state": "WITH_PERSON", "holder": "people", "step": "person"},
    ]


@holds("test_gate_decisions::test_s005_15_interactive", "test_gate_prune::test_s045_7")
def test_a_launch_answers_what_the_tick_knew_did_and_left() -> None:
    dead = Dead(GateSession("s0"), None, 4, False, "bye", Deaths(1, NOW))
    facts = {"credential": CredentialKind.TOKEN_FILE, "headless": False, "detached": Detached(Path("/w"), "b")}
    checks = Checks(ClaudeAuth(None), Verdict(), Plugin(), Verdict("no hook"))
    asked = (Asked(7, NOW, 2),)
    decision = replace(launching(**facts, dead=dead), checks=checks, writes_as="app[bot]", walk=walk(asked=asked))
    waiting = (Waiting(GateSession("s8"), "a name", NOW, 61, True),)
    after = {"prune": PruneRun(True, "HTTP 502"), "pruned": (tree("tmp/a", "fix/a"),), "history_error": "full"}
    told = TickTold(reads_as=ReadsAs(Reader.APP), switched=Switch(Version(0, 1, 0), Version(0, 2, 0)))
    whole = report(
        decision, OneLaunch(decision, "s9"), waiting=waiting, told=told, catch_up=CatchUp("main", 2, How.PULL), **after
    )
    found = answer(whole, dry_run=False)
    assert found == {
        "action": "LAUNCH",
        "reason": "ISSUES NEW #3 needs an agent (tier 6)",
        "work": [issue(3).line()],
        "stopped": ["old"],
        "launched": "s9",
        "identity": "app[bot]",
        "waiting": [waiting[0].record()],
        "pruned": ["tmp/a"],
        "prune": {"ran": True, "error": "HTTP 502"},
        "catch_up": {"branch": "main", "behind": 2, "how": "pull", "error": None},
        "mode": "interactive",
        "decisions": [{"item": 7, "since": NOW.isoformat(), "waited_hours": 2}],
        "loaded": {"version": "0.1.0"},
        "switched": {"from": "0.1.0", "to": "0.2.0", "error": None},
        "detached": {"path": "/w", "branch": "b"},
        "hooks": {"ok": False, "problem": "no hook"},
        "auth": "token-file",
        "preflight": {"ok": True, "problem": None, "fix": None},
        "dead": dead.record(),
        "walk": None,
        "item": issue(3).brief(),
        "running": None,
        "in_flight": None,
        "reads_as": {"identity": "app", "why": None},
        "history_error": "full",
    }
    assert answer(whole, dry_run=True) == found | {"stopped": []}
    headless = replace(decision, facts=replace(decision.facts, headless=True))
    assert answer(report(headless), False)["mode"] == "headless"


def test_an_unchanged_walk_answers_the_first_item_it_found_taken() -> None:
    found = answer(report(TickDecision(Action.UNCHANGED, "taken", walk=walk(taken=issue(4)))), False)
    assert (found["work"], found["item"], found["stopped"]) == ([issue(4).line()], issue(4).brief(), [])


def test_a_listing_leads_the_answer_with_its_schema_and_ends_the_lines() -> None:
    listed = Listed("o/r", "/w", (), MappingProxyType({}), MappingProxyType({}), Next((), ()))
    decision = TickDecision(Action.QUIET, QUIET, walk=walk(listing=listed))
    whole = report(decision, pruned=(tree("tmp/a", "fix/a"),))
    assert tuple(answer(whole, True)) == (*listed.record(), *KEYS)
    by_holder, by_tier = tick_lines(whole, True), tick_lines(whole, True, "tier")
    assert by_holder[1] == by_tier[1] == "  would prune tmp/a (fix/a)"
    assert "o/r: 0 open issues, 0 pull requests" in by_tier and by_tier[-1] == "  open items: 0"
    assert by_holder[: len(by_tier)] == by_tier and len(by_holder) > len(by_tier)  # a line per holder


# -- the first line


def test_a_line_of_the_log_starts_with_its_utc_time() -> None:
    when = dt.datetime(2026, 10, 27, 12, 0, 5, 9, tzinfo=dt.timezone(dt.timedelta(hours=3)))
    assert stamped(["a", "  b"], when) == ["2026-10-27T09:00:05+00:00 a", "2026-10-27T09:00:05+00:00   b"]


@holds("test_gate_decisions::test_s005_14_with")
def test_a_quiet_tick_is_one_line() -> None:
    decision = TickDecision(Action.QUIET, QUIET, walk=walk(asked=(Asked(7, NOW, 0),)))
    assert tick_lines(report(decision), dry_run=False) == [f"QUIET: {QUIET}"]


@holds("test_gate_api_key_pause::test_s100_16")
@pytest.mark.parametrize(
    ("kind", "said"),
    [
        (CredentialKind.API_KEY, " as API key file"),
        (CredentialKind.TOKEN_FILE, " as token file"),
        (CredentialKind.LOGIN, ""),
    ],
)
def test_a_launch_says_whom_it_writes_as_and_the_kind_of_its_credential(kind: CredentialKind, said: str) -> None:
    decision = replace(launching(credential=kind), writes_as="app[bot]")
    assert decided(report(decision)) == f"LAUNCH: {decision.reason} as app[bot]{said}"
    dead = replace(decision, action=Action.SESSION_DEAD, reason="it died; fix: x", writes_as=None)
    assert decided(report(dead)) == "SESSION_DEAD: it died; fix: x"  # the fix ends it


@holds("test_gate_not_taken::test_the_printed", "test_gate_upgrades::test_s047_10_the_swept")
def test_the_first_line_says_its_parts_in_the_order_its_readers_know(tmp_path: Path) -> None:
    run = replace(WALKED, precheck=PrecheckRun(("head",), 3, 2, ("moved", "sweep due")), backoff=Backoff(NOW, 3))
    decision = TickDecision(Action.QUIET, QUIET, walk=walk(upgrades="upgrades: 1", permissions="permissions: none"))
    told = TickTold(refused=(REFUSAL,), reads_as=ReadsAs(Reader.HOST, "no network"))
    beside = TickBeside(
        sandbox_refused=SandboxRefused("s0", 2, "curl x", "x.org", "allow it"), not_taken=not_taken(kept(tmp_path))
    )
    launch = OneLaunch(decision, verify="2 commands pass", grant=("sandbox: network", "sandbox: disk refused"))
    whole = report(decision, launch, told=told, beside=beside, walk=run)
    whole = replace(whole, launch=said_beside(whole.launch, beside, NOW))
    assert decided(whole) == (
        f"QUIET: {QUIET}; waiting: 2 on you (#12, #15), 1 blocked, 1 with person"
        f"; refused: {REFUSAL.named}"
        "; sandbox refused 2: curl x (x.org); fix: allow it; sandbox: network; sandbox: disk refused"
        "; upgrades: 1; permissions: none; verify: 2 commands pass; reads as host: no network"
        f"; sweep backs off until {NOW:%H:%M} UTC after 3 failures; checked: moved, sweep due"
    )


@pytest.mark.parametrize("by", [ReadsAs(Reader.APP), ReadsAs(Reader.HOST, NO_APP), None])
def test_a_tick_that_reads_as_it_is_set_to_doesnt_say_so(by: ReadsAs | None) -> None:
    assert decided(quiet(told=TickTold(reads_as=by))) == f"QUIET: {QUIET}"


@holds("test_gate_held::test_s130_14_start")
def test_the_held_come_after_the_questions_limit_and_before_what_waits(tmp_path: Path) -> None:
    def held(*clauses: Clause) -> tuple[Held, ...]:
        return tuple(Held(one, "why", "clears", Holder.MAINTAINER) for one in clauses)

    stuck = ((7, held(Clause.QUESTIONS)), (9, held(Clause.QUESTIONS, Clause.SPEC)))
    tiers = tuple(range(1, 8))
    walked = Walked(
        None, None, None, None, tiers, (), Swept(NOW, (), None), questions=Questions(2, (8, 12), (7,)), held=stuck
    )
    said = walk_decided(walked, WALKED, (), dt.timedelta(hours=24), lands=True)
    decision = TickDecision(said.action, said.reason, walk=TickWalk(said.said))
    beside = TickBeside(not_taken=not_taken(kept(tmp_path)))
    found = said_beside(TickLaunch(OneLaunch(decision)), beside, NOW).chosen.decision.reason
    assert found == (
        "nothing needs an agent; read tiers 1-7; the questions limit holds build work on #7: 2 wait on your answer,"
        " the limit is 2 ([agents] questions), 1 answer frees it; start held: #7 (questions), #9 (spec, questions);"
        " waiting: 2 on you (#12, #15), 1 blocked, 1 with person"
    )


# -- the lines under it


def test_the_lines_follow_in_the_order_a_tick_ran() -> None:
    dead = Dead(GateSession("s0"), None, 4, False, "bye", Deaths(1, NOW))
    facts = {"dead": dead, "detached": Detached(Path("/w"), "b"), "headless": True}
    checks = Checks(None, Verdict(notices=("no checks: read",)), Plugin(("plugin: lags",)), Verdict("no hook"))
    decision = replace(launching(**facts), checks=checks, asks_as="amy")
    whole = report(
        decision,
        OneLaunch(decision, "s9", follow="tail -f log"),
        waiting=(Waiting(GateSession("s8"), "a name", NOW, 61, True), Waiting(GateSession("s7"), "b", NOW, 5, False)),
        told=TickTold(switched=Switch(Version(0, 1, 0), Version(0, 2, 0))),
        beside=TickBeside(denied=("denied: rm",)),
        prune=PruneRun(True, "HTTP 502"),
        pruned=(tree("tmp/a", "fix/a"),),
        catch_up=CatchUp("main", 2, How.PULL),
        history_error="disk full",
    )
    assert tick_lines(whole, dry_run=False)[1:] == [
        "  plugin version: the gate re-executed from 0.1.0 to 0.2.0, the plugin's",
        "  denied: rm",
        f"  {dead.line()}",
        "  detached /w from b",
        "  no app_id: needs-decision comments post as amy, so GitHub won't notify you",
        "  stopped s8 after 1h waiting: a name",
        "  s7 waiting 5m",
        "  plugin: lags",
        "  warning: no checks: read",
        "  hooks self-test failed, the session starts anyway: no hook: mend it",
        f"  {issue(3).line()}",
        "  launched s9: tail -f log",
        "  pruned tmp/a (fix/a)",
        "  prune failed: HTTP 502",
        "  history failed: disk full",
        "  catch-up: main 2 commits → origin/main",
    ]


@holds("test_gate_decisions::test_s005_14_a", "test_gate_decisions::test_s005_14_with")
def test_a_dry_run_says_what_it_would_do() -> None:
    decision = replace(launching(), writes_as="app[bot]")
    due = PruneRun(False, due=PruneDue(False, NOW))
    waiting = (Waiting(GateSession("s8"), "a name", NOW, 61, True),)
    pruned = (tree("tmp/a", "fix/a"),)
    found = report(decision, waiting=waiting, prune=due, pruned=pruned, catch_up=CatchUp("main", 1, How.FETCH))
    assert tick_lines(found, dry_run=True)[1:] == [
        "  would stop s8 after 1h waiting: a name",
        f"  {issue(3).line()}",
        "  would launch as app[bot]",
        "  would prune tmp/a (fix/a)",
        f"  prune due at {NOW.isoformat(timespec='minutes')}",
        "  would catch up: main 1 commit → origin/main",
    ]
    asks = replace(decision, writes_as=None, asks_as="amy")
    warned = "  no app_id: needs-decision comments post as amy, so GitHub won't notify you"
    assert [tick_lines(report(asks), dry_run=dry)[1] for dry in (True, False)] == [warned, warned]


@pytest.mark.parametrize(
    ("prune", "caught"),
    [
        (PruneRun(False, due=PruneDue(True, NOW)), CatchUp("main")),
        (PruneRun(True), CatchUp(None)),
        (PruneRun(True), None),
    ],
)
def test_what_ran_and_changed_nothing_says_nothing(prune: PruneRun, caught: CatchUp | None) -> None:
    assert len(tick_lines(quiet(prune=prune, catch_up=caught), dry_run=True)) == 1


def test_a_catch_up_and_a_listing_that_failed_say_so() -> None:
    decision = TickDecision(Action.QUIET, QUIET, walk=walk(unkept="the item cache kept no listing: locked"))
    found = tick_lines(report(decision, catch_up=CatchUp("main", error="no network")), dry_run=False)
    assert found[1:] == ["  the item cache kept no listing: locked", "  catch-up failed: no network"]


def test_a_session_started_by_hand_is_followed_with_claude_attach() -> None:
    decision = launching()
    assert tick_lines(report(decision, OneLaunch(decision, "s9")), False)[-1] == "  launched s9: claude attach s9"


@pytest.mark.parametrize(
    ("action", "hooks", "said"),
    [
        (Action.LAUNCH, Verdict("no hook", unread=True), "couldn't run"),
        (Action.LAUNCH, Verdict("no hook"), "failed"),
        (Action.LAUNCH, Verdict(), None),
        (Action.HOOKS_FAILED, Verdict("no hook"), None),
    ],
)
def test_a_hooks_self_test_that_stopped_nothing_is_a_line(action: Action, hooks: Verdict, said: str | None) -> None:
    decision = replace(launching(), action=action, checks=Checks(hooks=hooks))
    found = [line for line in tick_lines(report(decision), False) if "hooks self-test" in line]
    want = [] if said is None else [f"  hooks self-test {said}, the session starts anyway: no hook: mend it"]
    assert found == want


@pytest.mark.parametrize("action", [Action.SESSION_DEAD, Action.QUIET, Action.LAUNCH, Action.CLAUDE_AUTH])
def test_a_dead_session_is_a_line_unless_the_decision_names_it_or_starts_nothing(action: Action) -> None:
    dead = Dead(GateSession("s0"), None, 4, False, "bye", Deaths(1, NOW))
    found = tick_lines(report(replace(launching(dead=dead), action=action)), False)
    assert (f"  {dead.line()}" in found) is (action in (Action.LAUNCH, Action.CLAUDE_AUTH))


# -- what is in flight, and what waits


@holds(
    "test_gate_in_flight::test_2131",
    "test_gate_in_flight::test_853",
    "test_gate_in_flight::test_914",
    "test_gate_real_ticks::test_a_quiet",
)
def test_a_quiet_tick_names_every_open_pull_request_by_whom_it_waits_on() -> None:
    people = ((158, ("romamo",)), (159, ("ann", "bo")), (160, ("romamo",)))
    flight = InFlight(
        ci=(771,),
        landing=(161, 772),
        failing=(773,),
        landed=Landed(770, NOW - dt.timedelta(days=5)),
        with_person=people,
        drafts=(912,),
        decision=(1991, 1992),
        conflicting=(2035, 2036),
        default_branch="main",
    )
    assert flight.line(NOW) == (
        "in flight: 1 waits on CI (#771), 2 wait to land (#161, #772), 1 fails CI (#773),"
        " 2 wait on @romamo (#158, #160), 1 waits on @ann @bo (#159), 2 wait on a decision (#1991, #1992),"
        " 2 conflict with main (#2035, #2036), 1 is a draft (#912); last landed #770 5 days ago;"
        " no session has ended with a result yet"
    )
    one = InFlight(decision=(1991,), conflicting=(2035,), default_branch="trunk")
    assert one.line(NOW).startswith("in flight: 1 waits on a decision (#1991), 1 conflicts with trunk (#2035);")
    assert InFlight().line(NOW).startswith("in flight: no open pull request; no landed pull request in the last 10")
    found = answer(report(TickDecision(Action.QUIET, QUIET, in_flight=flight)), False)["in_flight"]
    assert found == flight.record() and isinstance(found, dict)
    assert (found["drafts"], found["decision"], found["conflicting"]) == ([912], [1991, 1992], [2035, 2036])
    assert (found["default_branch"], found["with_person"]) == (
        "main",
        [{"number": number, "assignees": list(logins)} for number, logins in people],
    )


@holds("test_gate_not_taken::test_a_quiet", "test_gate_not_taken::test_a_walk", "test_gate_not_taken::test_a_tick")
@pytest.mark.parametrize(
    ("since", "said"),
    [(-MINUTE, ""), (0 * MINUTE, ""), (15 * MINUTE, ", read 15 min ago"), (120 * MINUTE, ", read 2 h ago")],
)
def test_the_waiting_list_says_its_age_once_it_is_older_than_the_tick(
    tmp_path: Path, since: dt.timedelta, said: str
) -> None:
    found = not_taken(kept(tmp_path, at=NOW - since))
    assert found is not None
    assert found.line(NOW) == f"waiting{said}: 2 on you (#12, #15), 1 blocked, 1 with person"


@holds("test_gate_not_taken::test_the_holder")
def test_the_holder_is_told_by_the_roles_the_readings_were_read_with(tmp_path: Path) -> None:
    found = not_taken(kept(tmp_path, flags=()))  # no maintainer named, so #15 stays people's
    assert found is not None and found.line(NOW) == "waiting: 1 on you (#12), 1 blocked, 2 with person"


@holds("test_gate_real_ticks::test_every_state")
def test_every_state_an_open_issue_can_wait_in_is_counted(tmp_path: Path) -> None:
    found = not_taken(kept(tmp_path, rows=[row(30 + i, state) for i, state in enumerate(states())]))
    assert found is not None
    assert [one.state for one in found.issues] == [name for name, state in states().items() if state.tier is None]
    said = found.line(NOW)
    assert said is not None and sum(int(n) for n in re.findall(r"(?:waiting: |, )(\d+) ", said)) == len(found.issues)


def row(number: int, state: str, **more: object) -> dict[str, object]:
    """One open issue's reading as a walk's tier 6 read keeps it"""
    return {"number": number, "state": state, "title": "t", "note": "", "links": [], "due": None} | more


ROWS = (
    row(7, "NEEDS_PR"),  # a walk may take it, so it never waits
    row(12, "NEEDS_DECISION"),
    row(15, "WITH_PERSON", assignees=["amy"], teams=[]),
    row(20, "BLOCKED"),
    row(21, "WITH_PERSON", assignees=["bo"], teams=[]),
)


def kept(
    folder: Path,
    at: dt.datetime = NOW,
    flags: tuple[str, ...] = ("--role", "maintainer=amy"),
    rows: Any = ROWS,
) -> Path:
    path = folder / "snapshot.json"
    found = {"flags": list(flags), "triage": {str(one["number"]): one for one in rows}, "read": at.isoformat()}
    path.write_text(json.dumps(found | {"inputs": "abc", "reconciled": at.isoformat()}), encoding="utf-8")
    return path
