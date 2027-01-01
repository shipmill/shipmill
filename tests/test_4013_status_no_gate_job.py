"""#4013: with no launchd job for the repo on this host, the gate's work is nobody's, and says why (S-009-50)"""

import datetime as dt

from shipmill.domain.gate.gate_records import Running
from shipmill.domain.gate.status_report import TakenBy
from shipmill.ops.host_checks import GateState
from shipmill.ops.status_report import Issue, host_checks
from shipmill.policy.gate_job import Gate
from tests.test_3992_status_health import whys
from tests.test_status_picture import NOW, facts, gate, job

NO_JOB = "no launchd job runs the gate on this host"
UNLOADED = "the gate's job on this host is not loaded"

# every state the gate check reads, the gate that gives it, and who takes the gate's work then
BY_STATE: dict[GateState, tuple[Gate, tuple[TakenBy, str | None]]] = {
    GateState.ON: (gate(), (TakenBy.GATE, None)),
    GateState.OFF: (gate(job=job(loaded=False)), (TakenBy.NOBODY, UNLOADED)),
    GateState.MISSING: (gate(job=None), (TakenBy.NOBODY, NO_JOB)),
    GateState.FAILING: (gate(job=job(last_exit="2")), (TakenBy.GATE, None)),
    GateState.STALLED: (gate(job=job(last_run=NOW - dt.timedelta(hours=1))), (TakenBy.GATE, None)),
}


def test_s009_50_every_gate_state_is_placed_as_the_gates_work_or_nobodys() -> None:
    """A state added later fails here until it is placed"""
    assert set(BY_STATE) == set(GateState)
    for state, (found, taken) in BY_STATE.items():
        assert [c.state for c in host_checks(facts(gate=found)) if c.state is not None] == [state]
        assert whys(gate=found) == [taken], state


def test_s009_50_a_host_without_the_gates_job_gives_its_work_to_nobody_and_says_why() -> None:
    assert whys(gate=gate(job=None)) == [(TakenBy.NOBODY, NO_JOB)]


def test_s009_50_work_a_running_session_holds_stays_the_sessions_without_a_job() -> None:
    held = (Running("abcdef12-0000-4000-8000-000000000000", "ISSUES NEW #5", 3, None),)
    assert whys(gate=gate(job=None), launched=held) == [(TakenBy.SESSION, None)]
    assert whys(gate=gate(job=None), launched=held, issues=[Issue(5, "NEW"), Issue(6, "NEW")]) == [
        (TakenBy.SESSION, None),
        (TakenBy.NOBODY, NO_JOB),
    ]


def test_s009_50_a_host_without_launchd_keeps_the_work_with_the_gate() -> None:
    assert whys(gate=gate(launchd=False, job=None)) == [(TakenBy.GATE, None)]
