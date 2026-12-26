"""The launch and the prune of a tick where no other golden case goes (spec 173, slice 17), recorded from
v0.417.0's gate. proves: S-173-23"""

import datetime as dt

from shipmill.autonomy import Hold
from shipmill.domain.gate.worktrees import Judged
from shipmill.errors import ReleaseError
from shipmill.gate import RECORD, Action, load_launches
from shipmill.gate import state_dir as state_of
from shipmill.host.git import Git

from .test_gate import FakeClaude, host
from .test_gate_claims import Raced, claimed
from .test_gate_hands import HANDOFF, Again
from .test_gate_headless import STARTED
from .test_gate_max_sessions import FIRST, NEW_TWO, SECOND, checkout, hands, headless, tick
from .test_gate_walk import NOW, REPO, Source
from .test_gate_walk import tick as hand_tick
from .tick_cases import gate

__all__ = ["checkout"]


def trees(git: Git) -> list[str]:
    return sorted(p.name for p in (git.root / ".claude/worktrees").glob("gate-*"))


def test_s173_23_a_later_launch_that_loses_its_claim_leaves_no_worktree_and_is_named(checkout: Git) -> None:
    hub, claude = Raced(), FakeClaude()
    claimed(hub, 6)  # written after the walk's read, which saw no claim

    decision, launched = tick(
        checkout, Source({6: [NEW_TWO]}), headless(2), started=lambda pid: STARTED, claude=claude, hub=hub
    )

    assert (decision.action, launched) == (Action.LAUNCH, str(FIRST))
    assert decision.reason.endswith("#6 claimed by another holder meanwhile; the next tick walks again")
    assert len(claude.started) == 1 and trees(checkout) == [f"gate-{FIRST}"]
    assert list(hands(checkout)) == ["ISSUES NEW #5"]


def test_s173_23_a_first_launch_that_loses_its_claim_leaves_the_next_to_start(checkout: Git) -> None:
    hub, claude = Raced(), FakeClaude()
    claimed(hub, 5)

    decision, launched = tick(
        checkout, Source({6: [NEW_TWO]}), headless(2), started=lambda pid: STARTED, claude=claude, hub=hub
    )

    assert (decision.action, launched) == (Action.LAUNCH, str(SECOND))
    assert "#5 claimed by another holder meanwhile" in decision.reason
    found = load_launches(state_of(checkout) / RECORD)
    assert found is not None and (found.newest.session, found.others) == (str(SECOND), ())
    assert trees(checkout) == [f"gate-{SECOND}"]


def test_s173_23_a_hand_off_whose_subjects_are_all_still_due_starts_as_the_walk_left_it(checkout: Git) -> None:
    claude = FakeClaude()

    decision = hand_tick(checkout, Again({6: [HANDOFF]}, again=[HANDOFF]), claude=claude)

    assert (decision.action, decision.work) == (Action.LAUNCH, (HANDOFF,)) and len(claude.launched) == 1


def test_s173_24_a_dry_run_whose_prune_fails_says_so_and_decides_the_same(checkout: Git) -> None:
    def fails(now: dt.datetime, dry_run: bool) -> list[Judged]:
        raise ReleaseError("git worktree list failed")

    decision, launched, _, pruned = gate(
        checkout,
        REPO,
        lambda: headless(1),
        FakeClaude(),
        lambda _: Source({6: [NEW_TWO]}),
        NOW,
        Hold,
        fails,
        login=host,
        dry_run=True,
    )

    assert (decision.action, launched, pruned) == (Action.LAUNCH, None, ())
    assert decision.prune is not None and decision.prune.ran and decision.prune.error == "git worktree list failed"
