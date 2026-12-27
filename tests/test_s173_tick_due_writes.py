"""Spec 173, slice 22: a tick's two due writes, the config upgrades' issues (spec 047) and the permission notice
(spec 060), with no tick around them: what each reads, writes and says, and when it is due (D-171). `holds` names the
old whole-tick cases each test holds"""

import ast
import json
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.app import Access, Identity
from shipmill.deprecations_report import StateKind, upgrade_state
from shipmill.domain.gate.gate_records import upgrade_fix
from shipmill.domain.gate.proposed import Proposes, WriteRun, WriteRuns
from shipmill.domain.gate.sweep_writes import Notice, Outcome, Proposals, ProposedUpgrade
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.items.permission_item import PermissionItem
from shipmill.forge.installation_reads import ApiReads, open_reads
from shipmill.github import UPGRADE_LABEL, Forbidden
from shipmill.ops.due_writes import Proposing
from shipmill.ops.permission_issue import LABEL, ROLE_LABEL, Seams, SweptPermissions, sweep_permissions
from shipmill.ops.upgrade_issue import SweptUpgrades, Upgrader, config_digest, digest_of, sweep_upgrades
from shipmill.policy.upgrade import UpgradeId
from shipmill.policy.upgrade_catalogue import find
from shipmill.policy.upgrade_issue import marked, marker, title
from shipmill.store import proposed
from shipmill.store.gate_job import with_tick
from shipmill.store.walk_records import SWEEP, save_swept
from shipmill.version import Version

from . import configs, source_tree
from .conftest import POLICY, FakeGitHub
from .old_cases import holds
from .test_app import FakeSigner, key_file
from .test_factory import fake_host, run_checks
from .test_gate_walk import NOW, REPO
from .test_permission_notice import MARK, NEEDING, PAIR, FakeReads, FakeWriter, InstallationApi, Refusing
from .test_retire_key_upgrades import BASE
from .test_s169_upgrades import EDITS, NOTICES
from .test_status_picture import REPO as FACTORY_REPO
from .test_status_picture import gate

APP = Identity(7, "demo-agent", 99, Path("/k.pem"))
FRAGMENTS = find(UpgradeId("changelog-fragments"))
# changelog-fragments pending; agent-autonomy decided by [autonomy] land
PENDING = POLICY + '\n[agents]\nprompt = "/t"\n\n[autonomy]\nland = "propose"\n'
# changelog-fragments decided; agent-autonomy pending, under an upgrade level of observe
OBSERVED = (
    POLICY.replace("[changelog]\n", '[changelog]\nfragments = "changelog.d"\n')
    + '\n[agents]\nprompt = "/t"\n\n[autonomy]\nupgrade = "observe"\n'
)
FILED = "permissions: filed #100 Deployments: read"


# -- the upgrade issues


class Refused(FakeGitHub):
    """GitHub refusing the App's issue write, as gh reports a 403"""

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> int:
        raise Forbidden("gh issue create failed: Resource not accessible by integration (HTTP 403)")


@dataclass
class Upgrading:
    """What a proposal reads and writes through, each opened noted"""

    config: str = PENDING
    github: FakeGitHub = field(default_factory=FakeGitHub)
    opened: list[object] = field(default_factory=list)

    def upgrader(self) -> Upgrader[Identity]:
        def config() -> Mapping[str, Any]:
            self.opened.append("config")
            return tomllib.loads(self.config)

        def as_app(identity: Identity) -> FakeGitHub:
            self.opened.append(identity)
            return self.github

        def reader() -> FakeGitHub:
            self.opened.append("reader")
            return self.github

        return Upgrader(config, as_app, reader)

    def swept(self, identity: Identity | None = APP, dry_run: bool = False) -> SweptUpgrades:
        return sweep_upgrades(self.upgrader(), identity, REPO, dry_run)


def test_a_proposal_opens_the_pending_upgrades_issue_as_the_app() -> None:
    seams = Upgrading()
    found = seams.swept()
    assert seams.opened == ["config", APP]
    (issue,) = seams.github.open_labelled_issues(UPGRADE_LABEL)
    assert issue.body.startswith(f"{marker(FRAGMENTS)}\n")
    done = Proposals((ProposedUpgrade("changelog-fragments", issue.number, Outcome.OPENED),))
    assert found == SweptUpgrades("upgrades: 1 opened", done)


@holds("test_gate_upgrades::test_s047_6")
def test_a_proposal_updates_the_release_jobs_issue_and_opens_no_second() -> None:
    seams = Upgrading()
    old = f"{marker(FRAGMENTS)}\nwritten by the upgrade job\n"
    number = seams.github.create_issue(title(FRAGMENTS), old, (UPGRADE_LABEL,))
    assert seams.swept().line == "upgrades: 1 updated"
    assert [i.number for i in seams.github.open_labelled_issues(UPGRADE_LABEL)] == [number]
    assert "written by the upgrade job" not in seams.github.issues[number].body


@holds("test_gate_upgrades::test_s047_3")
def test_under_observe_a_proposal_closes_what_is_settled_and_opens_none() -> None:
    seams = Upgrading(OBSERVED)
    decided = seams.github.create_issue(title(FRAGMENTS), f"{marker(FRAGMENTS)}\n", (UPGRADE_LABEL,))
    gone = seams.github.create_issue("old", configs.upgrade_pair("plugin-update", "0.50.0"), (UPGRADE_LABEL,))
    found = seams.swept()
    assert seams.github.open_labelled_issues(UPGRADE_LABEL) == [] and seams.github.edits == 0
    assert found.stored == Proposals(
        (
            ProposedUpgrade("changelog-fragments", decided, Outcome.CLOSED),
            ProposedUpgrade("plugin-update", gone, Outcome.WITHDRAWN),
        )
    )
    assert found.line == "upgrades: 1 closed, 1 withdrawn, [autonomy] upgrade = observe"


@holds("test_gate_upgrades::test_s047_4")
def test_without_an_app_a_proposal_reads_nothing_and_says_so() -> None:
    seams = Upgrading()
    assert seams.swept(None) == SweptUpgrades("upgrades: none proposed, [agents] sets no app_id", None)
    assert config_digest(seams.upgrader(), None) is None
    assert seams.opened == [] and seams.github.issues == {}


@holds("test_gate_upgrades::test_s047_10_a_dry")
def test_a_dry_run_names_what_it_would_propose_and_writes_as_nobody() -> None:
    seams = Upgrading()
    assert seams.swept(dry_run=True) == SweptUpgrades("upgrades: would propose changelog-fragments", None)
    assert seams.opened == ["config", "reader"] and seams.github.issues == {}


@holds("test_gate_upgrades::test_s047_9")
def test_a_refused_proposal_is_its_own_error_which_the_gates_check_shows_with_the_fix(tmp_path: Path) -> None:
    found = Upgrading(github=Refused()).swept()
    assert found.stored is not None and found.stored.error is not None
    error = found.stored.error
    assert error.startswith("upgrade changelog-fragments: gh issue create failed: Resource not accessible")
    assert error.endswith(f"if GitHub refused it (403): {upgrade_fix(REPO)}")
    assert found.line == f"upgrades failed: {error}"
    save_swept(tmp_path / SWEEP, Swept(NOW, (), None, found.stored))
    read = with_tick(gate(), tmp_path)
    assert read.upgrades == Proposals(error=error)
    (check, *_) = run_checks(fake_host(found=read))
    assert not check.ok and check.value.endswith("; upgrade proposal failed")
    assert check.record()["fixes"] == [upgrade_fix(FACTORY_REPO)]
    assert any(line.startswith("  upgrades") and error in line for line in check.lines())


@holds("test_retire_key_upgrades::", "test_s169_upgrades::")
@pytest.mark.parametrize(
    ("config", "ids"),
    [
        (
            BASE + '\n[agents]\nprompt = "/t"\nprs = true\n\n[roadmap]\nwip = 3\n',
            ["drop-agents-prs", "drop-roadmap"],
        ),
        (
            BASE
            + '\n[agents]\nprompt = "/t"\napp_id = 7\n'
            + "".join(old for name, (old, _) in EDITS.items() if name != "drop-notices")
            + f"\n{NOTICES}",
            sorted(EDITS),
        ),
    ],
    ids=["S-047-20", "S-169-10"],
)
def test_a_proposal_opens_an_issue_for_each_retired_key(config: str, ids: list[str]) -> None:
    seams = Upgrading(config)
    assert seams.swept().line == f"upgrades: {len(ids)} opened"
    opened = seams.github.open_labelled_issues(UPGRADE_LABEL)
    assert sorted(str(marked(i)) for i in opened) == ids
    for name in ids:  # `shipmill deprecations` reads each as open
        assert upgrade_state(find(UpgradeId(name)), tomllib.loads(config), opened, []).kind is StateKind.ISSUE_OPEN


# -- the permission notice


@dataclass
class Noticing:
    """What a notice reads and writes through, each opened noted"""

    writer: FakeWriter
    opened: list[str] = field(default_factory=list)

    def swept(self, identity: Identity | None = APP, dry_run: bool = False) -> SweptPermissions:
        def reads(who: Identity) -> FakeReads:
            self.opened.append("reads")
            return self.writer.reads

        def writer(who: Identity) -> FakeWriter:
            self.opened.append("writer")
            return self.writer

        return sweep_permissions(Seams(reads, writer), identity, REPO, ("amy", "bob"), dry_run)


def noticing(writer: Callable[[FakeReads, str], FakeWriter] = FakeWriter) -> Noticing:
    return Noticing(writer(FakeReads({REPO: NEEDING}), REPO))


@holds("test_permission_notice::test_s060_2", "test_permission_notice::test_s060_4")
def test_a_notice_files_one_issue_for_the_maintainers_and_a_later_one_none() -> None:
    seams = noticing()
    assert seams.swept() == SweptPermissions(FILED, Notice(("filed #100 Deployments: read",)))
    [(named, body, labels, assignees)] = seams.writer.created
    assert named == "Grant the App Deployments: read and accept it on its installation"
    assert PAIR.splitlines()[1] in body.splitlines()
    assert (labels, assignees) == ((LABEL, ROLE_LABEL), ("amy", "bob"))
    assert seams.swept().line == f"permissions: Deployments: read in {REPO}#100"
    assert len(seams.writer.created) == 1


@holds("test_permission_notice::test_s060_16_a_gate")
def test_without_an_app_a_notice_reads_nothing_and_says_so() -> None:
    seams = noticing()
    assert seams.swept(None) == SweptPermissions("permissions: none read, [agents] sets no app_id", None)
    assert seams.opened == []


@holds("test_permission_notice::test_s060_16_a_dry")
def test_a_dry_run_names_what_it_would_file_and_opens_no_writer() -> None:
    seams = noticing()
    assert seams.swept(dry_run=True) == SweptPermissions("permissions: would file Deployments: read", None)
    granted = noticing()
    granted.writer.reads.filed[REPO] = [PermissionItem(REPO, 5, MARK, True)]
    granted.writer.reads.granted = {**granted.writer.reads.granted, "deployments": Access.READ}
    assert granted.swept(dry_run=True) == SweptPermissions("permissions: would close #5", None)
    assert seams.opened == granted.opened == ["reads"]


@holds("test_permission_notice::test_s060_15")
def test_a_refused_installation_token_files_nothing_and_is_the_notices_error(tmp_path: Path) -> None:
    api, writer = InstallationApi(mint_status=403), noticing().writer
    who = Identity(APP.app_id, APP.slug, APP.bot_id, key_file(tmp_path))
    seams: Seams[Identity] = Seams(lambda i: open_reads(i, REPO, FakeSigner(), api, lambda: NOW), lambda i: writer)
    found = sweep_permissions(seams, who, REPO, (), False)
    assert found.line.startswith("permissions failed: POST /app/installations/77/access_tokens")
    assert "answered 403" in found.line and writer.created == []
    assert found.stored == Notice(error=found.line.removeprefix("permissions failed: "))


@holds("test_permission_notice::test_s060_14")
def test_the_installation_wide_token_is_in_nothing_a_notice_gives_back_and_writes_nothing(tmp_path: Path) -> None:
    api, written = InstallationApi(), list[Identity]()
    held: list[ApiReads] = []

    def reads(who: Identity) -> ApiReads:
        held.append(open_reads(who, REPO, FakeSigner(), api, lambda: NOW))
        return held[-1]

    def writer(who: Identity) -> FakeWriter:
        written.append(who)
        return noticing().writer

    who = Identity(APP.app_id, APP.slug, APP.bot_id, key_file(tmp_path))
    found = sweep_permissions(Seams(reads, writer), who, REPO, (), False)
    assert "permissions: " in found.line and found.stored is not None and found.stored.error is None
    assert "ghs_installation-wide" not in f"{held!r} {found!r} {json.dumps(found.stored.record())}"
    assert [call for call in api.calls if call.startswith("POST")] == ["POST /app/installations/77/access_tokens"]
    assert written == []  # that repo's config isn't on the fake API, so nothing is filed


# -- when each is due (D-171)

V1, V2 = Version.parse("1.0.0"), Version.parse("2.0.0")


@dataclass
class Gate:
    """The due writes of one gate over its ticks, with what it keeps between them in proposed.json"""

    path: Path
    upgrading: Upgrading = field(default_factory=Upgrading)
    noticing: Noticing = field(default_factory=noticing)
    version: Version = V1

    def tick(self, sweeping: bool = False) -> tuple[str | None, str | None]:
        """What each said, None where it wasn't due"""
        due = Proposing(
            proposed.load(self.path),
            self.version,
            self.upgrading.swept,
            lambda: config_digest(self.upgrading.upgrader(), APP),
            self.noticing.swept,
        )
        upgrades, permissions = due.upgrades(sweeping), due.permissions(sweeping)
        proposed.save(self.path, due.ran)
        return (None if upgrades is None else upgrades.line, None if permissions is None else permissions.line)

    def record(self) -> dict[str, Any]:
        found: dict[str, Any] = json.loads(self.path.read_text(encoding="utf-8"))
        return found


@pytest.fixture
def due(tmp_path: Path) -> Gate:
    return Gate(tmp_path / proposed.PROPOSED)


@holds("test_proposed_on_change::test_s047_21_s060_16_a_gates")
def test_a_gates_first_tick_runs_both_and_keeps_what_they_ran_at(due: Gate) -> None:
    assert due.tick() == ("upgrades: 1 opened", FILED)
    assert due.record() == {
        "upgrades": {"version": "1.0.0", "config": digest_of(tomllib.loads(PENDING)).value, "failed": False},
        "permissions": {"version": "1.0.0", "config": None, "failed": False},
    }


@holds(
    "test_proposed_on_change::test_s047_21_s060_16_ticks",
    "test_gate_upgrades::test_s047_21",
    "test_permission_notice::test_s060_16_a_tick",
)
def test_at_the_same_version_and_config_neither_runs_a_sweep_or_not(due: Gate) -> None:
    due.tick()
    due.upgrading.opened.clear()
    due.noticing.opened.clear()
    kept = due.record()
    assert [due.tick(), due.tick(sweeping=True)] == [(None, None)] * 2
    assert set(due.upgrading.opened) == {"config"} and due.noticing.opened == []
    assert due.record() == kept


def test_at_a_new_version_both_run_once(due: Gate) -> None:
    due.tick()
    due.version = V2
    assert due.tick() == ("upgrades: 1 unchanged", f"permissions: Deployments: read in {REPO}#100")
    assert {run["version"] for run in due.record().values()} == {"2.0.0"}
    assert due.tick(sweeping=True) == (None, None)


@holds("test_proposed_on_change::test_s047_21_s060_16_a_config")
def test_a_config_edit_runs_the_proposal_once_and_not_the_notice(due: Gate) -> None:
    due.tick()
    due.upgrading.config = OBSERVED
    assert due.tick() == ("upgrades: 1 closed, [autonomy] upgrade = observe", None)
    assert due.record()["upgrades"]["config"] == digest_of(tomllib.loads(OBSERVED)).value
    assert due.tick(sweeping=True) == (None, None)


@holds("test_proposed_on_change::test_s047_21_s060_16_a_failed")
def test_a_failed_run_waits_for_the_next_sweep(tmp_path: Path) -> None:
    due = Gate(tmp_path / proposed.PROPOSED, Upgrading(github=Refused()), noticing(Refusing))

    def failed(said: tuple[str | None, str | None]) -> bool:
        upgrades, permissions = said
        assert upgrades is not None and permissions is not None
        return upgrades.startswith("upgrades failed: ") and permissions.startswith("permissions failed: ")

    assert failed(due.tick())
    assert [run["failed"] for run in due.record().values()] == [True, True]
    assert due.tick() == (None, None)
    assert failed(due.tick(sweeping=True))
    due.upgrading.github = FakeGitHub()
    due.noticing = noticing()
    assert due.tick(sweeping=True) == ("upgrades: 1 opened", FILED)
    assert [run["failed"] for run in due.record().values()] == [False, False]


@holds("test_proposed_on_change::test_s047_21_s060_16_an")
def test_an_unreadable_record_reads_as_neither_ran_and_is_written_again(due: Gate) -> None:
    due.tick()
    kept = due.record()
    due.path.write_text("{not json", encoding="utf-8")
    assert proposed.load(due.path) == WriteRuns()
    assert due.tick() == ("upgrades: 1 unchanged", f"permissions: Deployments: read in {REPO}#100")
    assert due.record() == kept


@holds("test_proposed_on_change::test_s047_21_the")
def test_a_record_is_behind_at_a_new_version_for_what_the_gate_proposes() -> None:
    """What the pre-check's gate side asks before it wants a change check"""
    ran = WriteRuns(WriteRun(V1, None, False), WriteRun(V1, None, False))
    assert not ran.behind(Proposes(V1, True, True))
    assert ran.behind(Proposes(V2, True, False)) and ran.behind(Proposes(V2, False, True))
    assert not ran.behind(Proposes(V2, False, False))
    assert WriteRuns().behind(Proposes(V1, True, True))


# -- S-131-4: what a sweep no longer keeps


@holds("test_remove_state_labels::")
def test_no_module_at_any_depth_names_labels_json() -> None:
    """An earlier release's file is neither read nor written; the docstrings may speak of it"""
    named = [
        f"{path}: {node.value!r}"
        for path in source_tree.files()
        for node in source_tree.nodes(path)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.endswith("labels.json")
    ]
    assert named == []
