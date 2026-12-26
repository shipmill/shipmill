"""#2602: an UNCHANGED walk whose every handed item holds on the maintainer (a waits-on hold, a
needs-decision question, a merge only the maintainer makes) names what waits on him, and
`shipmill factory`'s gate check reads it as a QUIET tick: ok, with no "read that session" fix.
An idle hand on an item that holds on nobody still reads as a cooldown, and the idle line names
the newest hand of the first taken item"""

import dataclasses
import datetime as dt
from collections.abc import Mapping
from typing import Any

from shipmill.agents import Login, RoleName
from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.gate_records import Hand, Handed, Head, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.gate import Action, Decision, state_dir
from shipmill.host.git import Git
from shipmill.model import ItemRef
from shipmill.roles import ResolvedRole
from shipmill.status import gate_check
from shipmill.store.gate_records import HANDED, save_handed

from .test_gate import checkout
from .test_gate_walk import NOW, REPO, Source, cfg, handed, tick
from .test_status_picture import NOW as STATUS_NOW
from .test_status_picture import gate, job

__all__ = ["checkout"]  # the fixture, imported for the tests below

SHA = "a" * 40
HEAD = Head(SHA, "SUCCESS")
BEFORE = NOW - dt.timedelta(hours=25)  # a hand past retry_hours (24), under idle_days (3)
QUIET = "QUIET: nothing needs an agent; read tiers 1-8"
DECIDING = ItemRef(REPO, 40)  # the issue whose needs-decision question the pull requests wait on
MAINTAINERS = (ResolvedRole(RoleName("maintainer"), (Login("amy"),), (), False),)


def opened(*numbers: int) -> Finding:
    detail = " ".join(f"#{n}" for n in numbers)
    return Finding("PRS_OPEN", REPO, detail, False, tuple((n, SHA) for n in numbers), "land")


def seed(git: Git, hands: Mapping[str, Hand]) -> None:
    save_handed(state_dir(git) / HANDED, Handed(hands))


def unchanged_since(at: dt.datetime) -> Pull:
    """An open pull request nobody wrote on since a hand at at"""
    return Pull(HEAD, at - dt.timedelta(hours=1))


@dataclasses.dataclass
class Labelled(Source):
    """A source whose change check also reads the open pull requests' labels and assignees"""

    prs: list[dict[str, Any]] = dataclasses.field(default_factory=list)

    def changes(self, since: dt.datetime | None) -> Changes:
        return dataclasses.replace(super().changes(since), known={"prs": self.prs})


def parked_for_amy(number: int) -> dict[str, Any]:
    """A pull request `pr_gate.py --park` left for the maintainer's merge (D-153)"""
    return {
        "number": number,
        "isDraft": False,
        "isCrossRepository": False,
        "labels": [{"name": "role:maintainer"}],
        "headRefOid": SHA,
        "assignees": [{"login": "amy"}],
        "author": "app/shipmill",
        "depends": [],
    }


def unchanged_tick(git: Git, source: Source, **flags: Any) -> Decision:
    decision = tick(git, source, agents=cfg(sweep_hours=48), **flags)
    assert decision.action is Action.UNCHANGED
    return decision


def gate_ok(decision: Decision) -> bool:
    return gate_check(gate(job=job(last=f"{decision.action.value}: {decision.reason}")), REPO, STATUS_NOW, "x").ok


def test_2602_a_walk_whose_pull_requests_wait_on_a_decision_reads_as_a_quiet_tick(checkout: Git) -> None:
    """The issue's Check: open pull requests that all hold on one unanswered needs-decision issue
    give the same gate.ok on the sweep's UNCHANGED walk as on a QUIET tick"""
    seed(
        checkout,
        {"PRS_OPEN #3": Hand(GateSession("s0"), BEFORE, HEAD), "PRS_OPEN #5": Hand(GateSession("s0"), BEFORE, HEAD)},
    )
    source = Source(
        {3: [opened(3, 5)]},
        pulls={3: unchanged_since(BEFORE), 5: unchanged_since(BEFORE)},
        named={3: DECIDING, 5: DECIDING},
        items={DECIDING: WaitedItem(BEFORE - dt.timedelta(hours=2), False)},
    )
    decision = unchanged_tick(checkout, source)
    assert decision.reason.endswith(
        f"; every handed item waits on the maintainer: #3 waits on {REPO}#40, #5 waits on {REPO}#40"
    )
    assert handed(checkout)["PRS_OPEN #3"]["waits"] == f"{REPO}#40"
    quiet = gate_check(gate(job=job(last=QUIET)), REPO, STATUS_NOW, "x")
    check = gate_check(gate(job=job(last=f"UNCHANGED: {decision.reason}")), REPO, STATUS_NOW, "x")
    assert check.ok == quiet.ok is True
    assert check.state == quiet.state
    assert not any("claude --resume" in f for f in check.fixes)
    assert check.value.startswith(f"every handed item waits on the maintainer: #3 waits on {REPO}#40, #5 waits on")


def test_2602_a_pull_request_labelled_needs_decision_holds_on_the_maintainer(checkout: Git) -> None:
    seed(checkout, {"PRS_OPEN #3": Hand(GateSession("s0"), BEFORE, HEAD)})
    asked = Pull(HEAD, BEFORE - dt.timedelta(hours=1), asked=True)
    decision = unchanged_tick(checkout, Source({3: [opened(3)]}, pulls={3: asked}))
    assert decision.reason.endswith("; every handed item waits on the maintainer: #3 waits on a decision")
    assert gate_ok(decision)


def test_2602_a_merge_only_the_maintainer_makes_holds_on_the_maintainer(checkout: Git) -> None:
    seed(checkout, {"PRS_OPEN #3": Hand(GateSession("s0"), BEFORE, HEAD)})
    source = Labelled({3: [opened(3)]}, pulls={3: unchanged_since(BEFORE)}, prs=[parked_for_amy(3)])
    decision = unchanged_tick(checkout, source, roles=lambda config, login: MAINTAINERS)
    assert decision.reason.endswith("; every handed item waits on the maintainer: #3 waits on its merge by @amy")
    assert gate_ok(decision)


def test_2602_a_merge_assigned_to_someone_else_holds_on_nobody(checkout: Git) -> None:
    seed(checkout, {"PRS_OPEN #3": Hand(GateSession("s0"), BEFORE, HEAD)})
    bob = {**parked_for_amy(3), "assignees": [{"login": "bob"}]}
    source = Labelled({3: [opened(3)]}, pulls={3: unchanged_since(BEFORE)}, prs=[bob])
    decision = unchanged_tick(checkout, source, roles=lambda config, login: MAINTAINERS)
    assert "waits on the maintainer" not in decision.reason
    assert not gate_ok(decision)


def test_2602_an_idle_session_on_an_item_that_holds_on_nobody_still_reads_not_ok(checkout: Git) -> None:
    seed(checkout, {"PRS_OPEN #3": Hand(GateSession("s0"), BEFORE, HEAD)})
    decision = unchanged_tick(checkout, Source({3: [opened(3)]}, pulls={3: unchanged_since(BEFORE)}))
    assert "which wrote nothing on it; it waits for a change" in decision.reason
    assert "waits on the maintainer" not in decision.reason
    check = gate_check(gate(job=job(last=f"UNCHANGED: {decision.reason}")), REPO, STATUS_NOW, "x")
    assert not check.ok
    assert check.value.startswith("cooldown: same findings")
    assert any("claude --resume s0" in f for f in check.fixes)


def test_2602_one_item_that_holds_on_nobody_keeps_the_walk_a_cooldown(checkout: Git) -> None:
    seed(
        checkout,
        {"PRS_OPEN #3": Hand(GateSession("s0"), BEFORE, HEAD), "PRS_OPEN #5": Hand(GateSession("s0"), BEFORE, HEAD)},
    )
    source = Source(
        {3: [opened(3, 5)]},
        pulls={3: unchanged_since(BEFORE), 5: unchanged_since(BEFORE)},
        named={3: DECIDING},
        items={DECIDING: WaitedItem(BEFORE - dt.timedelta(hours=2), False)},
    )
    decision = unchanged_tick(checkout, source)
    assert "waits on the maintainer" not in decision.reason
    assert not gate_ok(decision)


def test_2602_the_idle_line_names_the_newest_hand_of_the_first_item(checkout: Git) -> None:
    older, newer = NOW - dt.timedelta(hours=40), BEFORE
    seed(
        checkout,
        {"PRS_OPEN #3": Hand(GateSession("s0"), older, HEAD), "PRS_OPEN #5": Hand(GateSession("s7"), newer, HEAD)},
    )
    source = Source({3: [opened(3, 5)]}, pulls={3: unchanged_since(older), 5: unchanged_since(older)})
    decision = unchanged_tick(checkout, source)
    assert decision.reason.startswith(
        "every item was handed; the first, PRS_OPEN #5, went to session s7, which wrote nothing on it;"
        " it waits for a change; read tiers"
    )
