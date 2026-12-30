"""S-173-37: the real ports a tick reads and writes through, which the tick's own tests fake: git on the gate's
checkout, and `commands.gate`'s ports over its state folder. Git runs against real temporary repositories"""

import datetime as dt
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from shipmill.commands import gate
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import CatchUp, Hand, Handed, How, PruneRecord, WalkRun
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.walk_records import Cursor, ListedMark
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.items.credit import Actor
from shipmill.host.gate_checkout import GitCheckout
from shipmill.host.git import Git
from shipmill.host.worktrees import GitWorktrees
from shipmill.ops.checkout import catch_up, require_dedicated
from shipmill.ops.gate_prune import prune_step
from shipmill.policy.agents import RolesConfig
from shipmill.policy.roles import resolve
from shipmill.store.gate_records import HANDED, load_handed
from shipmill.store.kept_report import load_walk
from shipmill.store.walk_records import CURSOR, LISTED, load_cursor, load_listed

from .test_gate_catch_up import GATE, Repo
from .test_gate_catch_up import repo as repo  # the fixture
from .test_sandbox_grant_labels import AMY, DECLARED, GRANTED_DOMAIN, FakeGrantReads, labelled
from .test_sandbox_launch import checkout as checkout  # the fixtures
from .test_sandbox_launch import home as home
from .test_sandbox_launch import sandboxer

NOW = dt.datetime(2026, 12, 28, 9, 0, tzinfo=dt.UTC)
CURSOR_READ = Cursor(NOW, "sig")
CONFIG = Path(".github") / "shipmill.toml"


# -- D-66 (#886): the local landing branch follows origin's


def gate_side(repo: Repo) -> GitCheckout:
    return GitCheckout(repo.git(repo.root / GATE))


def test_886_a_branch_checked_out_nowhere_moves_by_its_ref_alone(repo: Repo) -> None:
    repo.git().run("switch", "-q", "-c", "work")
    before, pushed = repo.git().sha(), repo.advance(2)
    assert catch_up(gate_side(repo), dry_run=True) == CatchUp("main", 2, How.FETCH)
    assert repo.main() == before
    assert catch_up(gate_side(repo), dry_run=False) == CatchUp("main", 2, How.FETCH)
    assert (repo.main(), repo.head(), repo.git().sha()) == (pushed, "work", before)


@pytest.mark.parametrize("behind", [0, 1], ids=["ahead", "diverged"])
def test_886_a_branch_with_a_commit_of_its_own_stays(repo: Repo, behind: int) -> None:
    own = repo.commit(repo.root, "local.txt", "mine\n")
    repo.git().run("switch", "-q", "-c", "work")  # checked out nowhere, so only its own commit holds it
    repo.advance(behind)
    side = gate_side(repo)
    side.track("main")
    main = side.main("main")
    assert (main.ahead, main.behind) == (1, behind)
    assert catch_up(side, dry_run=False) == CatchUp("main", behind)
    assert repo.main() == own


def test_886_a_dirty_main_checkout_stays_as_it_is(repo: Repo) -> None:
    before = repo.main()
    repo.advance(1)
    side = gate_side(repo)
    assert side.clean(repo.root)
    for name, text in ((".gitignore", "tmp/\nmore/\n"), ("new.txt", "untracked\n")):
        path = repo.root / name
        kept = path.read_text(encoding="utf-8") if path.exists() else None
        path.write_text(text, encoding="utf-8")
        assert not side.clean(repo.root)
        assert catch_up(side, dry_run=False) == CatchUp("main", 1)
        assert repo.main() == before and path.read_text(encoding="utf-8") == text
        path.unlink() if kept is None else path.write_text(kept, encoding="utf-8")


# proves: S-048-9
def test_s173_37_a_gate_checkout_on_a_branch_is_refused_with_the_command_that_detaches_it(repo: Repo) -> None:
    with pytest.raises(ShipmillError, match="needs a detached checkout") as refused:
        require_dedicated(GitCheckout(repo.git()), "main")
    assert refused.value.fix == f"git -C {repo.root} switch --detach origin/main"


# proves: S-116-10
def test_s173_37_a_sessions_worktree_stands_at_the_gates_commit_not_origins(repo: Repo) -> None:
    git = repo.git(repo.root / GATE)
    at, pushed = git.sha(), repo.advance(1)
    git.track("main")
    tree = repo.root / GATE / ".claude" / "worktrees" / "gate-s1"
    GitWorktrees(git).add(tree)
    found = Git(tree)
    assert (found.sha(), git.sha("refs/remotes/origin/main")) == (at, pushed)
    assert found.run("rev-parse", "--abbrev-ref", "HEAD").strip() == "HEAD"


# proves: S-103-22
def test_2502_a_branch_the_pre_check_found_current_is_fetched_no_more(repo: Repo) -> None:
    git, fetched = repo.git(repo.root / GATE), repo.advance(1)
    git.settled("main")
    git.track("main")
    assert git.config_at("main") is None and git.sha("refs/remotes/origin/main") != fetched
    fresh = repo.git(repo.root / GATE)
    fresh.track("main")
    assert fresh.sha("refs/remotes/origin/main") == fetched


# -- commands.gate's ports


def test_2502_the_state_read_gets_the_config_at_the_landing_branch(repo: Repo, tmp_path: Path) -> None:
    (repo.root / CONFIG).parent.mkdir()
    repo.commit(repo.root, str(CONFIG), '[agents]\nprompt = "/t"\n')
    repo.git().run("push", "-q", "origin", "main")
    git = repo.git(repo.root / GATE)  # its own working tree, a commit behind, has no config

    def copied(branch: str | None, dry_run: bool = False) -> Path | None:
        port = gate.Checkout(SimpleNamespace(git=git, state=tmp_path / "state", dry_run=dry_run))  # type: ignore[arg-type]
        return port.config_copy(branch)

    assert copied("main", dry_run=True) is None and copied(None) is None
    assert not (tmp_path / "state").exists()
    path = copied("main")
    assert path is not None and path.is_relative_to(tmp_path / "state")
    assert path.read_text(encoding="utf-8") == '[agents]\nprompt = "/t"\n'


def test_s036_5_the_hosts_login_is_read_at_most_once_a_tick() -> None:
    asked: list[str] = []

    def login() -> str:
        asked.append("gh")
        return "amy"

    read = gate.once(login)
    assert asked == [] and (read(), read()) == ("amy", "amy") and asked == ["gh"]
    with pytest.raises(ShipmillError, match="no login read was given"):
        gate.once(None)()


def host_side(app_id: int | None, app: Any, github: Any) -> gate.HostSide:
    tick: Any = SimpleNamespace(settings=lambda: SimpleNamespace(app_id=app_id), app=app, github=github, repo="o/r")
    return gate.HostSide(tick, None, None)  # type: ignore[arg-type]


def test_2492_an_outage_is_asked_of_the_identity_the_sessions_write_as() -> None:
    def as_app(app_id: int) -> object:
        raise ShipmillError(f"app {app_id} can't be read")

    def as_host(identity: object) -> str:
        assert identity is None
        return "the host's answer"

    def never(*_: object) -> object:
        raise AssertionError("asked of the other identity")

    asks = host_side(7, as_app, never).asks_github()
    assert asks is not None
    found = asks()
    assert not found.ok and "app 7 can't be read" in found.reason()
    passes = host_side(7, lambda _: None, never).asks_github()
    assert passes is not None and passes().ok
    host = host_side(None, never, as_host).asks_github()
    assert host is not None and host() == "the host's answer"  # type: ignore[comparison-overlap]
    assert host_side(7, None, never).asks_github() is None and host_side(None, never, None).asks_github() is None


# proves: S-112-15
def test_s173_37_a_dry_run_leaves_the_failed_sweeps_record(tmp_path: Path) -> None:
    path = tmp_path / "sweep-failed.json"
    path.write_text('{"at": "2026-12-28T08:00:00+00:00", "count": 2, "error": "e"}', encoding="utf-8")
    before = path.read_bytes()

    def files(dry_run: bool) -> gate.Files:
        tick: Any = SimpleNamespace(state=tmp_path, dry_run=dry_run, now=NOW)
        return gate.Files(tick)

    files(True).keep_sweep_failed(None)
    assert path.read_bytes() == before
    files(False).keep_sweep_failed(None)
    assert not path.exists()


# proves: S-103-21
def test_s173_37_a_tick_tells_the_drift_of_every_state_it_read() -> None:
    drifting, plain = SimpleNamespace(drift=[13, 15]), SimpleNamespace()
    tick: Any = SimpleNamespace(sources=[plain, drifting], reads=None, refused=(), prechecked=None, switched=None)
    assert gate.Tick.told(tick).drift == (13, 15)


# proves: S-045-6
def test_s173_37_an_error_that_isnt_shipmills_ends_the_tick_and_records_no_prune() -> None:
    class File:
        kept: list[PruneRecord] = []

        def prune(self) -> None:
            return None

        def keep_prune(self, record: PruneRecord) -> None:
            self.kept.append(record)

    def judge(dry_run: bool) -> list[Any]:
        raise KeyError("a bug")

    with pytest.raises(KeyError):
        prune_step(File(), lambda: 6, judge, NOW, False)
    assert File.kept == []


# proves: S-036-5
def test_s173_37_the_state_is_read_with_the_resolved_roles_or_not_at_all() -> None:
    def unreadable() -> str:
        raise ShipmillError("gh api user failed: HTTP 401")

    tick: Any = SimpleNamespace(roles=resolve)
    [maintainer] = gate.GitHub(tick, lambda: "amy").roles(RolesConfig())
    assert maintainer.value == "maintainer=amy"
    with pytest.raises(ShipmillError, match="HTTP 401"):
        gate.GitHub(tick, unreadable).roles(RolesConfig())


# proves: S-087-22, S-087-23
@pytest.mark.parametrize(
    ("by", "opens"), [(AMY, True), (Actor("demo[bot]", False), False)], ids=["a trusted user", "the gate's own App"]
)
def test_s173_37_a_sessions_sandbox_gets_what_its_items_labels_grant(
    checkout: Git, home: Path, by: Actor, opens: bool
) -> None:
    reads = labelled(("sandbox:domains", by))
    reads.permissions[by.login] = "write"

    def confined(number: int | None, grants: FakeGrantReads | None) -> tuple[bool, tuple[str, ...]]:
        tick: Any = SimpleNamespace(sandbox=sandboxer(checkout, home, DECLARED), grants=grants, env=None)
        found = gate.Starts(tick, lambda: "amy").confined(number, "demo[bot]", None)
        assert found is not None
        return GRANTED_DOMAIN in str(found.box.settings), found.grant

    granted, [line] = confined(7, reads)
    assert granted is opens and line.startswith(
        "sandbox grant #7: domains by @amy" if opens else "sandbox grant refused: "
    )
    assert (
        confined(8, reads) == (False, ()) and confined(None, reads) == (False, ()) and confined(7, None) == (False, ())
    )


# proves: S-123-6
def test_s173_37_a_walk_leaves_its_cursor_its_hands_and_the_mark_of_the_tiers_it_read(tmp_path: Path) -> None:
    hands = Handed({"ISSUES NEW #3": Hand(GateSession("s1"), NOW)})
    cursor, mark = Cursor(NOW, "sig"), ListedMark(NOW, frozenset({3, 7}))

    def kept(listed: ListedMark | None, unlisted: bool, dry_run: bool = False) -> ListedMark | None:
        said: Any = SimpleNamespace(said=SimpleNamespace(run=WalkRun(True, (), True)))
        walked: Any = SimpleNamespace(cursor=cursor, handed=hands, listed=listed, unlisted=unlisted, decision=said)
        tick: Any = SimpleNamespace(state=tmp_path, dry_run=dry_run, now=NOW)
        gate.Files(tick).keep_walk(walked)
        return load_listed(tmp_path / LISTED)

    assert kept(mark, False, dry_run=True) is None and not list(tmp_path.iterdir())
    assert kept(mark, False) == mark
    assert (load_cursor(tmp_path / CURSOR), load_handed(tmp_path / HANDED)) == (cursor, hands)
    assert kept(None, False) == mark  # a walk that read one of the two tiers leaves it
    assert kept(None, True, dry_run=True) == mark
    assert kept(None, True) is None  # one that handed from them: the next walk reads both again


def test_3843_every_walk_is_kept_for_status_and_a_sweep_alone_leaves_it(tmp_path: Path) -> None:
    red = made("BASE_RED", "main", "ci failed", "/x")

    def keep(
        tiers: tuple[int, ...], *rows: WatchRow, dry_run: bool = False, cursor: Cursor | None = CURSOR_READ
    ) -> None:
        said: Any = SimpleNamespace(said=SimpleNamespace(run=WalkRun(True, tiers, False)))
        walked: Any = SimpleNamespace(
            cursor=cursor, handed=Handed({}), listed=None, unlisted=False, decision=said, rows=rows
        )
        tick: Any = SimpleNamespace(state=tmp_path, dry_run=dry_run, now=NOW)
        gate.Files(tick).keep_walk(walked)

    keep((1, 2), red, dry_run=True)
    keep((1, 2), red, cursor=None)  # it didn't walk
    assert load_walk(tmp_path) is None
    keep((1, 2), red)
    kept = load_walk(tmp_path)
    assert kept is not None and (kept.at, kept.tiers, [r.state for r in kept.rows]) == (NOW, (1, 2), ["BASE_RED"])
    keep(())
    assert load_walk(tmp_path) == kept
    keep((1, 2))  # fixed since: the walk that finds nothing to launch clears it
    cleared = load_walk(tmp_path)
    assert cleared is not None and (cleared.tiers, cleared.rows) == ((1, 2), ())


def test_3843_a_walk_that_cant_be_kept_for_status_still_ends_the_tick(tmp_path: Path) -> None:
    """walked.json is a cache of what `status` shows (N-2): failing to write it fails no tick, and the walk's
    other records are still written"""
    (tmp_path / "walked.json").mkdir()  # os.replace onto a folder fails
    mark = ListedMark(NOW, frozenset({4, 6}))
    said: Any = SimpleNamespace(said=SimpleNamespace(run=WalkRun(True, (1, 4, 6), False)))
    walked: Any = SimpleNamespace(
        cursor=CURSOR_READ, handed=Handed({}), listed=mark, unlisted=False, decision=said, rows=()
    )
    tick: Any = SimpleNamespace(state=tmp_path, dry_run=False, now=NOW)
    gate.Files(tick).keep_walk(walked)
    assert load_listed(tmp_path / LISTED) == mark and load_cursor(tmp_path / CURSOR) == CURSOR_READ
