"""#4028 (S-009-62 to S-009-65, S-011-14): whether the gate is stuck or waits is one rule over the action its last tick
recorded. A wait for a retry is a notice with its items and its time, the same whatever line that tick wrote, and the
next work and the last landed say their times"""

import datetime as dt
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.gate.credential_pause import CAUSES, CredentialPause, holding
from shipmill.domain.gate.gate_records import (
    TICK_ACTIONS,
    Action,
    End,
    Failing,
    Hand,
    Handed,
    InFlight,
    Landed,
    TickRecord,
)
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.host_pause import HOST_CAUSES, refused_until
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.preflight_pause import ENDED, Preflight, PreflightPause
from shipmill.domain.gate.status_report import Problem, ProblemKind, StatusVerdict, TakenBy, Work, WorkKind
from shipmill.domain.gate.tick_place import PAUSED, PLACES, TickPlace, pause_cause, place_of
from shipmill.domain.gate.watch_row import made
from shipmill.domain.reference import ItemRef
from shipmill.ops.host_checks import GateState, gate_check
from shipmill.ops.status_report import Facts, Issue, Row, report
from shipmill.policy.gate_job import Gate
from shipmill.store.gate_job import with_tick
from shipmill.store.gate_records import HANDED, TICK, save_handed, save_tick
from shipmill.store.kept_report import save_report
from tests.status_said import lines, notices, problems, valid
from tests.test_3843_status_from_kept import GATED, REPORT_READ, gate_here, issue, no_live
from tests.test_s169_status import NOW as HOST_NOW
from tests.test_s169_status import REPO as HOST_REPO
from tests.test_s169_status import checkout, shipmill
from tests.test_status_picture import NOW, OPEN_PULL, REPO, facts, gate, job

HOUR = dt.timedelta(hours=1)
FIRST, SECOND = NOW + 14 * HOUR, NOW + 20 * HOUR
RETRIES = {"ISSUES UNBLOCKED #3430": FIRST, "ISSUES NEEDS_PR #4014": SECOND}
OPEN = (Issue(3430, "UNBLOCKED"), Issue(4014, "NEEDS_PR"))
SPENT = "ISSUES acme/web (tier 6) was handed to session fef1; retried after 2026-10-08T02:00"


def ref(number: int) -> ItemRef:
    return ItemRef(REPO, number)


def after(action: str, reason: str = "why", *, failing: bool = False, **changed: object) -> Gate:
    """A gate whose last tick recorded action, as tick.json and the log both have it"""
    record = TickRecord(NOW, action, reason, "the fix" if failing else None, Failing(NOW, 1) if failing else None)
    line = f"shipmill: {reason}" if action == "ERROR" else f"{action}: {reason}"
    found = gate(job=job(last=line, failed=action == "ERROR", last_exit="2" if failing else "0"), tick=record)
    return replace(found, **changed)  # type: ignore[arg-type]


def waiting(action: str, reason: str, **changed: object) -> Facts:
    return facts(gate=after(action, reason, retries=RETRIES), issues=OPEN, **changed)


# -- the table (S-009-62) ----------------------------------------------------------------------


def test_s009_62_every_action_a_tick_records_has_its_place() -> None:
    assert PLACES.keys() | {Action.PAUSED.value} == TICK_ACTIONS
    assert Action.PAUSED.value not in PLACES  # its cause says


def test_s009_62_every_cause_of_a_pause_has_its_place() -> None:
    assert PAUSED.keys() == {c.value for c in (*CAUSES, *HOST_CAUSES, *Preflight)}


def test_s009_62_each_pause_writes_its_cause_first() -> None:
    for cause in CAUSES:
        pause = CredentialPause(cause, "s0", NOW)
        said = holding(pause, "login", None, None, None, HOUR, NOW)
        assert said is not None and pause_cause(said) == cause.value
    for preflight in Preflight:
        key = "login" if preflight in (Preflight.CLAUDE, Preflight.REFUSED) else "host"
        session = "s0" if preflight in ENDED else None
        written = PreflightPause(preflight, key, NOW, REPO, "down", "fix it", session=session)
        assert pause_cause(written.reason()) == preflight.value
    assert pause_cause(refused_until("GitHub refused a call", NOW)) == End.GITHUB_LIMIT.value
    assert pause_cause("hooks_failed: uv isn't on PATH") is None


@pytest.mark.parametrize(
    ("found", "verdict", "state"),
    [
        (after("ERROR", failing=True), StatusVerdict.STUCK, GateState.FAILING),
        (after("STALLED"), StatusVerdict.STUCK, GateState.STALLED),
        (after("SESSION_DEAD"), StatusVerdict.STUCK, GateState.FAILING),  # none started after it
        (after("HOOKS_FAILED", failing=True), StatusVerdict.STUCK, GateState.FAILING),  # a failed tick, whichever
        (gate(job=job(last_run=NOW - 5 * HOUR)), StatusVerdict.STUCK, GateState.STALLED),  # it should run and doesn't
        (gate(job=job(last="error: x", failed=True)), StatusVerdict.STUCK, GateState.FAILING),  # no tick recorded it
        (after("CLAUDE_AUTH", failing=True), StatusVerdict.WAITS_ON_YOU, GateState.FAILING),
        (after("GITHUB_AUTH", failing=True), StatusVerdict.WAITS_ON_YOU, GateState.FAILING),
        (after("PLUGIN_MISSING", failing=True), StatusVerdict.WAITS_ON_YOU, GateState.FAILING),
        (after("WAITING"), StatusVerdict.WAITS_ON_YOU, GateState.FAILING),
        *(
            (after("PAUSED", f"{cause}: x"), StatusVerdict.WAITS_ON_YOU, GateState.FAILING)
            for cause, place in PAUSED.items()
            if place is TickPlace.YOURS
        ),
        (after("PAUSED", "limit: x"), StatusVerdict.IDLE, GateState.ON),
        (after("PAUSED", "github_limit: x"), StatusVerdict.IDLE, GateState.ON),
        (after("PAUSED", "a cause no release knew: x"), StatusVerdict.IDLE, GateState.ON),
        (after("UNCHANGED"), StatusVerdict.IDLE, GateState.ON),
        *((after(a), StatusVerdict.IDLE, GateState.ON) for a in ("QUIET", "HELD", "PYPI_WAIT")),
        *((after(a), StatusVerdict.WORKING, GateState.ON) for a in ("RUNNING", "LAUNCH")),  # its session runs
    ],
)
def test_s009_62_status_and_factory_give_a_tick_the_same_answer(
    found: Gate, verdict: StatusVerdict, state: GateState
) -> None:
    check = gate_check(found, REPO, NOW, "shipmill")
    assert (report(facts(gate=found)).verdict, check.state) == (verdict, state)
    assert check.ok is (verdict in (StatusVerdict.IDLE, StatusVerdict.WORKING))
    # the log's line alone, as after a tick that left no record, reads the same, save a failing run's count
    if found.tick is not None and found.tick.failing is None:
        bare = gate_check(replace(found, tick=None), REPO, NOW, "shipmill")
        assert (bare.state, bare.ok) == (check.state, check.ok)


@pytest.mark.parametrize(
    "reason",
    [
        "same findings as session s0; retried after 2026-10-08T09:00",
        "same findings as session s0, which wrote nothing on it; it waits for a change",
        "claimed by another holder until 2026-10-07T13:00",
        "x; every handed item waits on the maintainer: #3 waits on acme/web#40",
        "a wording no release has written yet: STUCK, failed, dead",
    ],
)
def test_s009_62_a_spent_walk_waits_whatever_its_words(reason: str) -> None:
    check = gate_check(after("UNCHANGED", reason), REPO, NOW, "shipmill")
    assert (check.ok, check.state, check.fixes) == (True, GateState.ON, ())
    assert reason not in check.value and place_of("UNCHANGED", reason) is TickPlace.WAITS


# -- the wait (S-009-63) -----------------------------------------------------------------------


def test_s009_63_the_waiting_items_and_their_time_are_fields_and_one_sentence() -> None:
    found = report(waiting("UNCHANGED", SPENT))
    assert found.verdict is StatusVerdict.READY and found.machinery.ok
    assert found.machinery.notices == (
        Problem(
            ProblemKind.RETRIED_ITEM,
            "the gate handed out work that is still open and waits before it tries again:"
            " #3430 after 2026-10-08 02:00 UTC, #4014 after 2026-10-08 08:00 UTC",
            refs=(ref(3430), ref(4014)),
            retry_at=FIRST,
        ),
    )
    check = gate_check(after("UNCHANGED", SPENT, retries=RETRIES), REPO, NOW, "shipmill")
    assert check.value.startswith(
        "waiting: all it found was handed out, it tries again by itself after 2026-10-08 02:00 UTC"
    )


def test_s009_63_the_same_items_give_the_same_answer_whatever_line_the_tick_wrote() -> None:
    """The issue's Check: the two ticks of 2027-01-01, 20:02 UNCHANGED and 20:07 QUIET"""
    spent, quiet = (report(waiting(a, r)) for a, r in (("UNCHANGED", SPENT), ("QUIET", "nothing needs an agent")))
    assert spent == quiet and spent.verdict is quiet.verdict


def test_s009_63_a_spent_walk_with_no_item_to_name_still_says_it_waits() -> None:
    assert notices(report(facts(gate=after("UNCHANGED", SPENT)))) == [
        "the gate takes no new work for now and goes on by itself"
    ]
    idle = Row("GATE_IDLE", "ISSUES NEW #7", "idle since", False)
    assert len(notices(report(facts(idle, gate=after("UNCHANGED", SPENT))))) == 1  # its own row says it


def test_s009_63_an_item_in_backoff_is_named_once_with_its_time() -> None:
    row = Row("GATE_RETRY", "ISSUES UNBLOCKED #3430", "after 2026-10-08 02:00 UTC: 1 error ends in a row", False)
    found = report(facts(row, gate=after("UNCHANGED", SPENT, retries=RETRIES), issues=OPEN)).machinery.notices
    assert [(n.kind, n.refs, n.retry_at) for n in found] == [
        (ProblemKind.RETRIED_ITEM, (ref(4014),), SECOND),
        (ProblemKind.RETRIED_ITEM, (ref(3430),), FIRST),
    ]


def test_s009_63_a_problem_beside_the_wait_still_decides() -> None:
    stale = after("UNCHANGED", SPENT, retries=RETRIES)
    found = report(facts(gate=replace(stale, job=replace(job(last=f"UNCHANGED: {SPENT}"), last_run=NOW - 5 * HOUR))))
    assert found.verdict is StatusVerdict.STUCK and "the gate last ran 5 h ago" in problems(found)[0]


# -- the next work (S-009-64) ------------------------------------------------------------------


def test_s009_64_each_item_the_gate_wont_take_yet_says_when_it_can() -> None:
    found = waiting("QUIET", "nothing")
    assert {w.ref: (w.taken_by, w.retry_at) for w in report(found).next.items} == {
        ref(3430): (TakenBy.GATE, FIRST),
        ref(4014): (TakenBy.GATE, SECOND),
    }
    text = "\n".join(lines(found))
    assert "issues/3430 (the gate can take it again after 2026-10-08 02:00Z)" in text
    assert "issues/4014 (the gate can take it again after 2026-10-08 08:00Z)" in text


@pytest.mark.parametrize(
    ("changed", "retries"),
    [
        ({"issues": [Issue(3430, "NEEDS_PR")]}, RETRIES),  # its state changed since, so the walk takes it anew
        ({}, {"ISSUES UNBLOCKED #3430": NOW - HOUR}),  # its time passed
        ({}, None),  # never read
    ],
)
def test_s009_64_an_item_the_gate_can_take_now_has_no_time(
    changed: dict[str, object], retries: dict[str, dt.datetime] | None
) -> None:
    found = facts(gate=gate(retries=retries), **({"issues": OPEN[:1]} | changed))
    (work,) = report(found).next.items
    assert (work.taken_by, work.retry_at) == (TakenBy.GATE, None)


def test_s009_64_a_pull_request_handed_whole_or_by_its_number_has_its_time() -> None:
    due = made("LAND_DUE", "#8", "queued", "land it", named=(8,))
    for row, key in ((due, item_key(due)), (made("PRS_OPEN", REPO, "#8", "land it", named=(8,)), "PRS_OPEN #8")):
        (work,) = report(facts(row, pulls=[OPEN_PULL], gate=gate(retries={key: FIRST}))).next.items
        assert (work.ref, work.retry_at) == (ref(8), FIRST)
    both = facts(
        due,
        made("PRS_OPEN", REPO, "#8", "land it", named=(8,)),
        pulls=[OPEN_PULL],
        gate=gate(retries={"PRS_OPEN #8": FIRST}),
    )
    assert [w.retry_at for w in report(both).next.items] == [None]  # the queue's row hands it now


def test_s009_64_only_what_the_gate_takes_has_a_time() -> None:
    off = facts(gate=gate(job=job(loaded=False), retries=RETRIES), issues=OPEN)
    assert [(w.taken_by, w.retry_at) for w in report(off).next.items] == [(TakenBy.NOBODY, None)] * 2
    with pytest.raises(ValueError, match="only the gate takes work again"):
        Work(ref(1), "t", WorkKind.BUILD, TakenBy.SESSION, retry_at=NOW)


# -- what this host keeps, and the command (S-009-65) --------------------------------------------


def hand(at: dt.datetime, **changed: object) -> Hand:
    return replace(Hand(GateSession("s0"), at, ended=End.OK), **changed)  # type: ignore[arg-type]


def test_s009_64_the_times_come_from_the_gates_hands(tmp_path: Path) -> None:
    assert with_tick(gate(), tmp_path).retries == {}
    until = NOW + HOUR
    hands = {
        "ISSUES NEW #1": hand(NOW),
        "ISSUES NEW #2": hand(NOW, idle=True),  # it waits for a change, at no time
        "ISSUES NEW #3": hand(NOW, ended=End.ERROR, errors=1, until=until),
    }
    save_handed(tmp_path / HANDED, Handed(hands))
    assert with_tick(gate(), tmp_path).retries == {"ISSUES NEW #1": NOW + 24 * HOUR, "ISSUES NEW #3": until}
    (tmp_path / HANDED).write_text("[]", encoding="utf-8")
    broken = with_tick(gate(), tmp_path)
    assert broken.retries is None
    assert not gate_check(broken, REPO, NOW, "shipmill").ok  # no tick can read it either


def waiting_host(tmp_path: Path, record: TickRecord) -> Path:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    save_tick(state / TICK, record)
    save_handed(state / HANDED, Handed({"ISSUES NEW #4": hand(HOST_NOW - HOUR)}))
    save_report(state, replace(REPORT_READ, rows=(), issues=(issue(4, "NEW"),), pulls=()))
    return root


def test_s009_65_the_answer_has_each_time_in_json_and_in_text(tmp_path: Path) -> None:
    ticked = HOST_NOW - dt.timedelta(minutes=5)
    flight = InFlight(landed=Landed(2, HOST_NOW - 3 * HOUR))
    root = waiting_host(tmp_path, TickRecord(ticked, "QUIET", "nothing", None, None, in_flight=flight))
    given, _ = no_live(tmp_path)
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    valid(answer)
    again = (HOST_NOW + 23 * HOUR).isoformat()
    assert [(w["ref"], w["retry_at"]) for w in answer["next"]["items"]] == [(f"{HOST_REPO}#4", again)]
    (notice,) = [n for n in answer["machinery"]["notices"] if n["kind"] == "retried_item"]
    assert (notice["refs"], notice["retry_at"]) == ([f"{HOST_REPO}#4"], again)
    assert answer["last_landed"]["recorded_at"] == ticked.isoformat()
    text = shipmill(given, "--repo", str(root), "status", "--text").out
    assert f", as recorded {ticked:%Y-%m-%d %H:%M}Z" in text
    part = shipmill(given, "--repo", str(root), "status", "--section", "machinery", "--json").answer
    assert part["machinery"] == answer["machinery"]


def test_s009_65_a_record_of_an_older_release_reads_as_not_known(tmp_path: Path) -> None:
    """A journal line with no time, and no hands: no time is made up"""
    root = waiting_host(tmp_path, TickRecord(HOST_NOW, "UNCHANGED", SPENT, None, None))
    state = root / ".git" / "shipmill"
    (state / HANDED).unlink()
    flight = '{"ci": [], "landing": [], "failing": [], "landed": {"number": 2, "at": "2026-10-01T00:00:00+00:00"}'
    (state / "ticks.jsonl").write_text(f'{{"in_flight": {flight}, "result": null}}}}\n', encoding="utf-8")
    given, _ = no_live(tmp_path)
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    valid(answer)
    assert (answer["last_landed"]["ref"], answer["last_landed"]["recorded_at"]) == (f"{HOST_REPO}#2", None)
    assert [w["retry_at"] for w in answer["next"]["items"]] == [None]
