"""Spec 173, slice 17: what runs after a tick's decision and changes nothing in it (`after` in
`reconcile/recording.py`, `ops/gate_prune.py`, `ops/checkout.py`'s catch-up): the prune when due, then the worktrees of
the sessions that ended, then the landing branch's catch-up. `holds` names the old whole-tick cases each test holds"""

from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import Action, CatchUp, How, PruneDue, PruneRecord, PruneRun
from shipmill.domain.gate.launch import Launches
from shipmill.domain.gate.worktrees import TreeVerdict, Worktree
from shipmill.host.gate_checkout import GitCheckout
from shipmill.host.git import Git
from shipmill.ops.checkout import catch_up
from shipmill.policy.autonomy import Hold

from .old_cases import holds
from .run_world import ONE, TWO, Branch, RunWorld, judged, session_path
from .tick_world import HOUR, MINUTE, NOW, config, issue, launched, runs

DONE = judged("tmp/wt-done")
KEPT = judged("tmp/wt-open", TreeVerdict.KEPT)
OK = PruneRecord(NOW, True, None, None, 1)


def held() -> RunWorld:
    world = RunWorld()
    world.tick.github.holding = Hold(("#1 Stop the gate",))
    return world


def launching() -> RunWorld:
    world = RunWorld()
    world.tick.state.found = Changes("sig", updated=(3,))
    world.tick.state.tiers[6] = [issue(3)]
    return world


def busy() -> RunWorld:
    world, last = RunWorld(), launched()
    world.tick.launches.kept, world.tick.machine.runs = Launches(last), {"s1": runs(last)}
    return world


# -- the prune


@holds(
    "test_gate_prune::test_s002_15",
    "test_gate_prune::test_s045_1",
    "test_gate_catch_up::test_886_a_held",
)
@pytest.mark.parametrize(
    ("world", "action"),
    [(held(), Action.HELD), (busy(), Action.RUNNING), (launching(), Action.LAUNCH), (RunWorld(), Action.QUIET)],
    ids=["held", "running", "launch", "quiet"],
)
def test_whatever_the_tick_decides_it_prunes_and_then_catches_up(world: RunWorld, action: Action) -> None:
    world.judged, world.catch_up, world.branch.behind = (KEPT, DONE), lambda: True, 1
    report = world.run()
    assert report.decision.action is action
    assert (report.prune, report.pruned) == (PruneRun(True), (DONE,))
    assert report.catch_up == CatchUp("main", 1, How.PULL)
    assert world.files.pruned == OK
    ran = [step for step in world.seen if step in ("start", "prune", "track main")]
    assert ran == (["start"] if action is Action.LAUNCH else []) + ["prune", "track main"]
    after = world.recorded().after
    assert after is not None and (after.prune, after.catch_up) == (report.prune, report.catch_up)


@holds("test_gate_prune::test_s045_4")
def test_a_prune_is_due_prune_hours_after_the_last_one() -> None:
    world = RunWorld(judged=(DONE,))
    world.files.pruned = replace(OK, at=NOW - 6 * HOUR + MINUTE)
    before = world.files.pruned
    report = world.run()
    assert (report.prune, report.pruned, world.files.pruned) == (PruneRun(False), (), before)
    assert "prune" not in world.seconds()
    assert "prune" not in world.seen
    assert world.run(later=MINUTE).prune == PruneRun(True)
    assert world.files.pruned == replace(OK, at=NOW + MINUTE)
    world.hours = 0
    assert world.run(later=MINUTE).prune == PruneRun(True)


@holds(
    "test_gate_prune::test_s045_2",
    "test_gate_prune::test_s045_6_a_",
    "test_gate_tick::test_s048_7_the_prunes",
    "test_gate_journal_gaps::test_s173_24_a_prune",
)
@pytest.mark.parametrize("world", [held(), launching()], ids=["held", "launch"])
def test_a_prune_that_fails_is_its_first_line_and_changes_nothing_else(world: RunWorld) -> None:
    world.judged = ShipmillError("prune stopped at tmp/wt-done: HTTP 502\nmore")
    report = world.run()
    error = "prune stopped at tmp/wt-done: HTTP 502"
    assert (report.prune, report.pruned) == (PruneRun(True, error), ())
    assert (report.failing, report.fix, world.recorded().failing) == (False, None, None)
    assert world.recorded().action == report.decision.action.value
    assert world.files.pruned == PruneRecord(NOW, False, error, NOW, 0)
    world.hours = 0
    world.run(later=HOUR)
    assert world.files.pruned == PruneRecord(NOW + HOUR, False, error, NOW, 0)  # since the first of them
    world.judged = ()
    world.run(later=2 * HOUR)
    assert world.files.pruned == PruneRecord(NOW + 2 * HOUR, True, None, None, 0)
    world.judged = ShipmillError("again")
    world.run(later=3 * HOUR)
    assert world.files.pruned == PruneRecord(NOW + 3 * HOUR, False, "again", NOW + 3 * HOUR, 0)


@holds("test_gate_journal_gaps::test_s173_24_a_malformed_prune")
@pytest.mark.parametrize("which", ["prune.json", "the config"])
def test_a_prune_that_cant_tell_if_it_is_due_runs_none_and_leaves_its_record(which: str) -> None:
    world = RunWorld()
    broken = ShipmillError("it is malformed\nmore")
    kept = world.files.pruned = broken if which == "prune.json" else OK
    world.hours = broken if which == "the config" else 6
    report = world.run()
    assert (report.prune, report.decision.action) == (PruneRun(False, "it is malformed"), Action.QUIET)
    assert world.files.pruned == kept and "prune" not in world.seen


@holds("test_gate_prune::test_s045_6_any")
def test_any_other_exception_of_the_prune_ends_the_run() -> None:
    class Buggy(RunWorld):
        def prune_hours(self) -> int:
            raise KeyError("a bug")

    world = Buggy()
    world.files.pruned = OK
    with pytest.raises(KeyError):
        world.run()


@holds("test_gate_prune::test_s002_16", "test_gate_prune::test_s045_9", "test_gate_launch_gaps::test_s173_24_a_dry_run")
def test_a_dry_run_says_when_the_prune_is_due_and_what_it_would_remove_and_writes_nothing() -> None:
    would = judged("tmp/wt-done", TreeVerdict.WOULD_REMOVE)
    world = RunWorld(judged=(KEPT, would))
    report = world.run(dry_run=True)
    assert (report.prune, report.pruned) == (PruneRun(True, due=PruneDue(True, None)), (would,))
    world.files.pruned = replace(OK, at=NOW - HOUR)
    report = world.run(dry_run=True)
    assert (report.prune, report.pruned) == (PruneRun(False, due=PruneDue(False, NOW + 5 * HOUR)), ())
    assert world.dry == [True]
    world.hours, world.judged = 1, ShipmillError("HTTP 502")
    failed = world.run(dry_run=True)
    assert failed.prune == PruneRun(True, "HTTP 502", PruneDue(True, NOW))
    assert (failed.decision.action, failed.decision.reason) == (report.decision.action, report.decision.reason)
    assert "write prune.json" not in world.seen
    world.run()
    assert world.dry == [True, True, False]


# -- the worktrees of the sessions that ended


def two_ended() -> RunWorld:
    """Two sessions gate.json held as the tick began, both ended, each with a worktree. No prune is due"""
    world = RunWorld()
    world.tick.agents = config(max_sessions=2)
    newest = replace(launched(ONE), worktree=session_path(ONE))
    world.tick.launches.kept = Launches(newest, (replace(launched(TWO, pid=8), worktree=session_path(TWO)),))
    world.trees.held = {ONE: (), TWO: ()}
    world.files.pruned = OK
    return world


@holds("test_gate_session_worktrees::test_s116_12_the_tick")
def test_the_worktree_of_each_session_that_ended_goes_and_one_that_runs_stays() -> None:
    world = two_ended()
    world.files.going = (ONE,)
    world.run()
    assert set(world.trees.held) == {ONE}
    assert world.said == [f"shipmill: removed gate session 22222222's worktree {session_path(TWO)}"]
    world = two_ended()
    world.run()
    assert not world.trees.held


@holds("test_gate_session_worktrees::test_s116_12_an_untracked", "test_gate_session_worktrees::test_s116_12_each")
def test_a_worktree_with_changes_stays_with_its_reason_until_a_prune_tries_it_again() -> None:
    world = two_ended()
    world.trees.held = {TWO: ("?? notes.txt",)}
    world.run()
    path = session_path(TWO)
    assert world.said == [f"shipmill: kept gate session 22222222's worktree {path}: uncommitted changes (1 path)"]
    world.trees.held = {TWO: ()}
    world.tick.launches.kept = None  # no tick finds its end again
    world.run()
    assert TWO in world.trees.held
    world.run(later=6 * HOUR)
    assert not world.trees.held
    ran = [step for step in world.seen if step == "prune" or step.startswith("remove")]
    assert ran == ["prune", f"remove the worktree of {TWO}"]


def test_a_session_with_no_worktree_of_its_own_asks_for_none() -> None:
    world = two_ended()
    world.tick.launches.kept = Launches(launched(ONE), (launched(TWO, pid=8),))
    world.run()
    assert set(world.trees.held) == {ONE, TWO} and world.said == []


def test_a_dry_run_leaves_the_sessions_worktrees() -> None:
    world = two_ended()
    world.files.pruned = None
    world.run(dry_run=True)
    assert set(world.trees.held) == {ONE, TWO} and "which sessions run" not in world.seen


def test_the_sessions_asked_about_are_those_before_the_tick_and_not_the_one_it_starts() -> None:
    world = launching()
    world.tick.agents = config(max_sessions=2)
    world.files.pruned = OK
    assert world.run().launch.chosen.session == ONE
    assert set(world.trees.held) == {ONE} and world.said == []


# -- the catch-up


@holds("test_gate_catch_up::test_886_catch_up", "test_gate_journal_why::test_s113_1_a_catch")
def test_a_catch_up_turned_off_or_not_given_is_no_phase_that_ran() -> None:
    world = RunWorld()
    for asked in (None, lambda: False):
        world.catch_up = asked
        assert world.run().catch_up is None and "track main" not in world.seen
        assert "catch_up" not in world.seconds()
    world.catch_up = lambda: True
    assert world.run().catch_up == CatchUp("main", 0)
    assert world.seconds()["catch_up"] == 1.0


@holds("test_gate_catch_up::test_886_a_failed", "test_gate_catch_up::test_886_a_config")
@pytest.mark.parametrize("which", ["git", "the config"])
def test_a_catch_up_that_fails_is_its_first_line_and_changes_nothing_else(which: str) -> None:
    def unreadable() -> bool:
        raise ShipmillError("it failed\nmore")

    world = RunWorld(catch_up=unreadable if which == "the config" else lambda: True)
    world.branch.behind, world.branch.broken = 1, ShipmillError("it failed\nmore")
    report = world.run()
    assert (report.catch_up, report.failing) == (CatchUp(None, error="it failed"), False)
    after = world.recorded().after
    assert after is not None and after.catch_up == report.catch_up
    assert (world.recorded().action, world.recorded().failing, report.history_error) == ("QUIET", None, None)


ELSE = Worktree(Path("/work/app"), "a" * 40, "feat/x")
ON_MAIN = Worktree(Path("/work/app"), "a" * 40, "main")
LINKED = Worktree(Path("/work/app/tmp/other"), "a" * 40, "main")


@holds(
    "test_gate_catch_up::test_886_a_default",
    "test_gate_catch_up::test_886_a_clean",
    "test_gate_catch_up::test_886_a_dirty",
    "test_gate_catch_up::test_886_a_branch_ahead",
    "test_gate_catch_up::test_886_a_diverged",
    "test_gate_catch_up::test_886_an_up",
    "test_gate_catch_up::test_886_a_dry",
)
@pytest.mark.parametrize(
    ("branch", "how", "moved"),
    [
        (Branch([], behind=2), How.PULL, "forward /work/app on main"),
        (Branch([], behind=2, trees=(ELSE,)), How.FETCH, "move main"),
        (Branch([]), None, None),
        (Branch([], behind=2, dirty=True), None, None),
        (Branch([], ahead=1), None, None),
        (Branch([], ahead=1, behind=2, trees=(ELSE,)), None, None),
        (Branch([], behind=2, local=None), None, None),
        (Branch([], behind=2, trees=(ELSE, LINKED)), None, None),
        (Branch([], behind=2, trees=(ON_MAIN, LINKED)), None, None),
        (Branch([], behind=2, trees=(replace(ON_MAIN, bare=True),)), None, None),
    ],
    ids=["clean", "elsewhere", "current", "dirty", "ahead", "diverged", "absent", "linked", "twice", "bare"],
)
def test_the_branch_moves_only_forward_and_only_where_no_work_can_be_lost(
    branch: Branch, how: How | None, moved: str | None
) -> None:
    assert catch_up(branch, dry_run=True) == CatchUp("main", branch.behind, how)
    assert branch.seen == ["track main"]  # a dry run moves nothing
    assert catch_up(branch, dry_run=False) == CatchUp("main", branch.behind, how)
    assert branch.seen[2:] == ([] if moved is None else [moved])


# -- git's side


class Counting(Git):
    """Git that keeps the commands it ran"""

    def __init__(self, root: Path) -> None:
        super().__init__(root, "t", "t@example.org")
        self.ran: list[str] = []

    def read(self, *args: str) -> str:
        self.ran.append(args[0])
        return super().read(*args)


def cloned(folder: Path, branch: str = "main") -> Path:
    """A clone one commit behind its origin's main"""
    origin, work, other = folder / "origin.git", folder / "work", folder / "other"
    folder.mkdir(exist_ok=True)
    Git(folder).run("init", "-q", "--bare", "-b", "main", str(origin))
    for clone in (work, other):
        Git(folder).run("clone", "-q", str(origin), str(clone))
        git = Git(clone, "t", "t@example.org")
        git.run("checkout", "-q", "-B", "main")
        if clone is other:
            git.run("pull", "-q", "origin", "main")
        (clone / ".github").mkdir(exist_ok=True)
        (clone / ".github" / "shipmill.toml").write_text(f'branch = "{branch}"\n# {clone.name}\n', encoding="utf-8")
        git.run("add", "-A")
        git.run("commit", "-q", "-m", clone.name)
        git.run("push", "-q", "-u", "origin", "main")
    return work


@holds(
    "test_gate_fetch_once::test_2502_a_clean",
    "test_gate_fetch_once::test_2502_a_refreshed",
    "test_gate_fetch_once::test_2502_with_no",
)
def test_one_fetch_serves_the_tick_and_its_catch_up(tmp_path: Path) -> None:
    git = Counting(cloned(tmp_path))
    checkout = GitCheckout(git)
    checkout.track("main")  # the refresh's or the walk's
    assert catch_up(checkout, dry_run=False) == CatchUp("main", 1, How.PULL)
    assert git.ran.count("fetch") == 1
    assert git.sha() == git.sha("refs/remotes/origin/main") and git.run("status", "--porcelain") == ""


@holds("test_gate_catch_up::test_886_a_branch_name")
def test_a_branch_name_is_never_read_as_a_git_option(tmp_path: Path) -> None:
    ran = tmp_path / "ran"
    work = cloned(tmp_path / "repo", f"--upload-pack=touch {ran};git-upload-pack")
    with pytest.raises(ShipmillError):
        catch_up(GitCheckout(Git(work)), dry_run=False)
    assert not ran.exists()
