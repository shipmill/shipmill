"""Spec 047: the gate's sweep proposes the config upgrades as the App, before its own read.
The proposal's seams (the config at the default branch's head, GitHub as the App, GitHub for
a dry run's read) are fakes that log each call beside the source's reads, so the order shows"""

import json
import subprocess
from pathlib import Path

import pytest

from shipmill.commands.status import Config, read_upgrades
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.sweep_writes import Outcome, Proposals, ProposedUpgrade
from shipmill.domain.gate.walk_records import Swept
from shipmill.host.git import Git, state_dir
from shipmill.host.landing_config import head_config
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.upgrade import UpgradeId
from shipmill.policy.upgrade_catalogue import find
from shipmill.policy.upgrade_issue import Offer
from shipmill.store.gate_job import with_tick
from shipmill.store.walk_records import SWEEP, load_swept, save_swept

from .conftest import POLICY
from .test_factory import fake_host, run_checks
from .test_gate import checkout, git_
from .test_gate_walk import NOW, REPO
from .test_status_picture import gate

__all__ = ["checkout"]  # the fixture, imported for the tests below

FRAGMENTS = find(UpgradeId("changelog-fragments"))
AUTONOMY = find(UpgradeId("agent-autonomy"))
# changelog-fragments pending; agent-autonomy decided by [autonomy] land
PENDING = POLICY + '\n[agents]\nprompt = "/t"\n\n[autonomy]\nland = "propose"\n'


def test_s047_2_the_sweep_reads_the_config_at_the_default_branchs_head(tmp_path: Path) -> None:
    origin = tmp_path / "origin.git"
    git_("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    pusher = tmp_path / "pusher"
    git_("clone", "-q", str(origin), str(pusher), cwd=tmp_path)
    for k, v in (("user.name", "t"), ("user.email", "t@t")):
        git_("config", k, v, cwd=pusher)
    config = pusher / CONFIG_PATH
    config.parent.mkdir()
    config.write_text(POLICY + '\n[agents]\nprompt = "/first"\n', encoding="utf-8")
    git_("add", ".", cwd=pusher)
    git_("commit", "-q", "-m", "config", cwd=pusher)
    git_("push", "-q", "origin", "main", cwd=pusher)
    root = tmp_path / "gate"
    git_("clone", "-q", str(origin), str(root), cwd=tmp_path)
    for k, v in (("user.name", "t"), ("user.email", "t@t")):
        git_("config", k, v, cwd=root)
    # a session left the checkout on its branch, its config changed there and in the working tree
    git_("switch", "-q", "-c", "session", cwd=root)
    (root / CONFIG_PATH).write_text(POLICY + '\n[agents]\nprompt = "/session"\n', encoding="utf-8")
    git_("commit", "-q", "-am", "session", cwd=root)
    (root / CONFIG_PATH).write_text(POLICY + '\n[agents]\nprompt = "/unsaved"\n', encoding="utf-8")
    # the default branch moved since the checkout last fetched
    config.write_text(POLICY + '\n[agents]\nprompt = "/head"\n', encoding="utf-8")
    git_("commit", "-q", "-am", "head", cwd=pusher)
    git_("push", "-q", "origin", "main", cwd=pusher)
    assert head_config(Git(root))["agents"] == {"prompt": "/head"}
    assert git_("rev-parse", "--abbrev-ref", "HEAD", cwd=root).strip() == "session"  # nothing moved


def test_s047_2_a_default_branch_without_a_config_proposes_nothing_and_says_why(tmp_path: Path) -> None:
    origin = tmp_path / "origin.git"
    git_("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    root = tmp_path / "gate"
    git_("clone", "-q", str(origin), str(root), cwd=tmp_path)
    for k, v in (("user.name", "t"), ("user.email", "t@t")):
        git_("config", k, v, cwd=root)
    git_("commit", "-q", "--allow-empty", "-m", "one", cwd=root)
    git_("push", "-q", "origin", "main", cwd=root)
    with pytest.raises(ShipmillError, match=r"no \.github/shipmill\.toml at origin/main to propose config upgrades"):
        head_config(Git(root))


def test_s047_4_status_reads_the_pending_upgrade_from_the_config(tmp_path: Path) -> None:
    (tmp_path / CONFIG_PATH).parent.mkdir()
    (tmp_path / CONFIG_PATH).write_text(PENDING, encoding="utf-8")

    def gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, "[]", "")

    committed = Config((tmp_path / CONFIG_PATH).read_text(encoding="utf-8"), None)  # #3237: origin/HEAD's text
    assert read_upgrades(REPO, committed, gh) == (Offer(FRAGMENTS, None),)


def test_s047_9_a_gate_check_reads_an_older_sweep_json_and_refuses_a_malformed_one(checkout: Git) -> None:
    path = state_dir(checkout) / SWEEP
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"at": NOW.isoformat(), "rows": [], "tag": None}), encoding="utf-8")
    read = with_tick(gate(), state_dir(checkout))
    assert read.upgrades is None and read.sweep_error is None
    assert run_checks(fake_host(found=read))[0].ok
    path.write_text(json.dumps({"at": NOW.isoformat(), "rows": [], "tag": None, "upgrades": {}}), encoding="utf-8")
    read = with_tick(gate(), state_dir(checkout))
    assert read.sweep_error is not None and "malformed" in read.sweep_error
    assert run_checks(fake_host(found=read))[0].value.startswith("ERROR: ")


def test_s047_9_sweep_json_keeps_the_proposals_through_a_round_trip(tmp_path: Path) -> None:
    done = Proposals(
        (ProposedUpgrade(str(FRAGMENTS.id), 4, Outcome.OPENED), ProposedUpgrade(str(AUTONOMY.id), 5, Outcome.UNCHANGED))
    )
    for upgrades in (done, Proposals(error="upgrade x: refused"), None):
        save_swept(tmp_path / SWEEP, Swept(NOW, (), None, upgrades))
        assert load_swept(tmp_path / SWEEP) == Swept(NOW, (), None, upgrades)
    assert done.line() == "upgrades: 1 opened, 1 unchanged" and Proposals().line() == "upgrades: none"
