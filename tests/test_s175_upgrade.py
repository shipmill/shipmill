"""Spec 175, slice 4: `upgrade` from `commands/` (S-175-10), its issues in the item cache (S-175-11) and
the upgrade `workflows-major` (S-175-12)"""

import json
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from shipmill import commands
from shipmill.commands import upgrade
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label_registry import UPGRADE
from shipmill.domain.marks.agent_marker import marked, unmarked
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.land_job import LOCAL_LAND
from shipmill.domain.release.version import Version
from shipmill.domain.release.workflow_pin import Pin, pins, raised
from shipmill.forge.upgrade_issues import JobUpgradeIssues
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.host import workflow_files
from shipmill.host.land_job import text as local_land
from shipmill.host.origin_head import state_folder
from shipmill.host.tree import WorkingTree
from shipmill.ops.upgrade_apply import raise_workflows
from shipmill.ops.upgrade_issue import digest_of, propose
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.upgrade import UpgradeId
from shipmill.policy.upgrade_catalogue import find
from shipmill.policy.upgrade_issue import body, marker, offers, title
from shipmill.policy.workflows_major import WorkflowsMajor
from shipmill.store.cache import Cache, NoReads

from .conftest import POLICY, FakeGitHub
from .moved_commands import Ran, answer, command, text
from .test_downstream_start import JOB, LIBRARY
from .test_s166_store import LOCAL

REFUSED = POLICY + '\n[agents]\nprompt = "/t"\nstate_labels = false\n'  # a key `policy.load` refuses
DROPS = "drop-agents-state-labels"
RELEASE = """\
name: Release
on: push
jobs:
  prepare:
    uses: shipmill/shipmill/.github/workflows/prepare.yml@v0 # pinned
    secrets: inherit
  land:
    needs: prepare
    uses: "shipmill/shipmill/.github/workflows/land.yml@v0"
  exact:
    uses: shipmill/shipmill/.github/workflows/operate.yml@v0.400.0
  other:
    uses: someone/else/.github/workflows/land.yml@v0
  shell:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: |
          echo "uses: shipmill/shipmill/.github/workflows/land.yml@v0"
"""
RAISED = RELEASE.replace("prepare.yml@v0 #", "prepare.yml@v1 #").replace(
    'land.yml@v0"\n  exact', 'land.yml@v1"\n  exact'
)
ONE = Version(1, 2, 0)


def checkout(root: Path, config: str = REFUSED, workflows: Mapping[str, str] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    origin = f"https://github.com/{LIBRARY}.git"
    subprocess.run(["git", "-C", str(root), "remote", "add", "origin", origin], check=True)
    for name, written in {str(CONFIG_PATH): config, **(workflows or {})}.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(written, encoding="utf-8")
    return root


@dataclass
class Gh:
    """The library's issues as gh answers a job: the list read, the labels, and each write"""

    refuse: str | None = None
    issues: list[dict[str, object]] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    writes: list[list[str]] = field(default_factory=list)
    filed: list[str] = field(default_factory=list)  # the issues it opened, #7 the first

    def __call__(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        done = partial(subprocess.CompletedProcess[str], args)
        if args[:2] == ["issue", "list"]:
            return done(0, json.dumps(self.issues), "")
        if args[:2] == ["label", "list"]:
            return done(0, json.dumps([{"name": name} for name in self.labels]), "")
        self.writes.append(args)
        if self.refuse is not None:
            return done(1, "", self.refuse)
        if args[:2] == ["label", "create"]:
            self.labels.append(args[2])
            return done(0, "", "")
        if args[:2] == ["issue", "edit"]:
            return done(0, "", "")
        assert stdin is not None
        given = json.loads(stdin)
        self.filed.append(given["title"])
        if args[1] == f"repos/{LIBRARY}/issues":
            issue = _issue(6 + len(self.filed), given["title"], given["body"], given["labels"])
            return done(0, json.dumps(issue), "")
        raise AssertionError(args)


def _issue(number: int, name: str, said: str, labels: list[str]) -> dict[str, object]:
    return {
        "number": number,
        "title": name,
        "body": said,
        "state": "open",
        "labels": [{"name": label} for label in labels],
        "user": {"login": "github-actions[bot]"},
        "author_association": "NONE",
        "created_at": "2026-12-27T10:00:00Z",
        "updated_at": "2026-12-27T10:00:00Z",
        "assignees": [],
        "html_url": f"https://github.com/{LIBRARY}/issues/{number}",
    }


def in_job(gh: Gh, top: Path) -> JobUpgradeIssues:
    return JobUpgradeIssues(WorkflowWriter(top, upgrade.NAME, environ=JOB, gh=gh))


def stopped(ran: Ran) -> str:
    """The refusal `upgrade` stopped with, exit 2: lines on stderr, as the command declares (`ERRORS_AS_LINES`)"""
    assert (ran.code, ran.out) == (2, ""), ran
    return ran.err.removeprefix("shipmill: ")


def run(root: Path, *argv: str, gh: Gh | None = None, at: Version | None = None) -> Ran:
    given: dict[str, Any] = {"issues": lambda top: (), "job": partial(in_job, gh or Gh())}
    if at is not None:
        given["running"] = lambda: at
    return command(upgrade, "--repo", str(root), *argv, **given)


# --- S-175-10: from commands/, on a config `policy.load` refuses


def test_s175_10_upgrade_runs_from_commands_on_a_config_with_a_removed_key(tmp_path: Path) -> None:
    assert commands.MOVED[("upgrade",)] == "upgrade"
    top = checkout(tmp_path)
    found = answer(run(top))["upgrades"]
    dropped = next(one for one in found if one["id"] == DROPS)
    assert (dropped["removes"], dropped["issue"]) == ("state_labels", None)
    assert f"{DROPS} (shipmill " in text(run(top, "--text"))

    done = answer(run(top, "--apply", DROPS))
    assert (done["removed"], done["refused"]) == ("state_labels", [])
    assert "state_labels" not in (top / CONFIG_PATH).read_text(encoding="utf-8")
    assert DROPS not in [one["id"] for one in answer(run(top))["upgrades"]]


def test_s175_10_propose_prints_lines_off_a_terminal(tmp_path: Path) -> None:
    top = checkout(tmp_path, REFUSED + '\n[autonomy]\nland = "propose"\n')
    subprocess.run(["git", "-C", str(top), "add", "-A"], check=True)
    listed = [one["id"] for one in answer(run(top))["upgrades"]]
    assert DROPS in listed
    gh = Gh()
    assert text(run(top, "--propose", gh=gh)) == "".join(
        f"opened #{number}: {name}\n" for number, name in enumerate(listed, 7)
    )
    assert gh.writes[0][:3] == ["label", "create", UPGRADE] and gh.labels == [UPGRADE]
    assert json.loads(run(top, "--propose", "--json").out)[0] == {"id": listed[0], "issue": 7, "outcome": "opened"}


def test_s175_10_propose_is_refused_outside_a_job_and_its_failure_names_the_grant(tmp_path: Path) -> None:
    top = checkout(tmp_path)
    outside = run(top, "--propose", gh=None)
    assert outside.code == 0  # the stand-in job
    with pytest.raises(ShipmillError, match="only in a GitHub Actions job"):
        JobUpgradeIssues(WorkflowWriter(top, upgrade.NAME, environ={}, gh=Gh()))
    refused = Gh(refuse="gh: Resource not accessible by integration (HTTP 403)")
    done = run(top, "--propose", gh=refused)
    assert done.code != 0 and "grant `issues: write` to the job in" in done.out + done.err


def test_s175_10_an_unknown_id_is_refused_naming_every_upgrade(tmp_path: Path) -> None:
    said = stopped(run(checkout(tmp_path), "--apply", "nightly-builds"))
    assert "unknown upgrade nightly-builds; known: changelog-fragments" in said and "workflows-major" in said


# --- S-175-11: the item cache's rows


def test_s175_11_a_proposed_upgrade_shows_in_the_item_caches_rows(tmp_path: Path) -> None:
    top = checkout(tmp_path, REFUSED + '\n[autonomy]\nland = "propose"\n')
    folder = state_folder(top)
    assert folder is not None
    Cache(folder, NoReads(), login=lambda: None, listed_mounts=LOCAL).close()
    assert run(top, "--propose").code == 0
    cache = Cache(folder, NoReads(), login=lambda: None, listed_mounts=LOCAL)
    try:
        row = cache.known(ItemRef(LIBRARY, 7))
    finally:
        cache.close()
    assert row is not None and UPGRADE in {str(label) for label in row.facts.labels}


# --- S-175-12: workflows-major

FILES = {".github/workflows/release.yml": RELEASE}


def major_of(root: Path, running: Version = ONE) -> WorkflowsMajor | None:
    return WorkflowsMajor.of(running, partial(workflow_files.in_checkout, root))


def test_s175_12_only_a_major_version_above_the_pin_offers_it(tmp_path: Path) -> None:
    top = checkout(tmp_path, workflows=FILES)

    def unread() -> Mapping[str, str]:
        raise AssertionError("a 0.x shipmill reads no workflow")

    assert WorkflowsMajor.of(Version(0, 423, 0), unread) is None
    assert WorkflowsMajor.of(Version.parse("1.0.0rc1"), unread) is None  # no tag v1 yet
    assert "workflows-major" not in [one["id"] for one in answer(run(top, at=Version(0, 423, 0)))["upgrades"]]
    offered = next(one for one in answer(run(top, at=ONE))["upgrades"] if one["id"] == "workflows-major")
    assert (offered["version"], offered["files"]) == ("1.0.0", [".github/workflows/release.yml"])
    (top / ".github/workflows/release.yml").write_text(RAISED, encoding="utf-8")
    assert "workflows-major" not in [one["id"] for one in answer(run(top, at=ONE))["upgrades"]]
    two = major_of(top, Version(2, 0, 0))
    assert two is not None and {pin.major for pin in two.below} == {1}


def test_s175_12_it_changes_shipmills_uses_lines_and_nothing_else(tmp_path: Path) -> None:
    ci = "on: push\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: pytest\n"
    top = checkout(tmp_path, workflows={**FILES, ".github/workflows/ci.yml": ci})
    config = (top / CONFIG_PATH).read_bytes()
    done = answer(run(top, "--apply", "workflows-major", at=ONE))
    assert (done["workflows"], done["config"], done["lines"]) == ([".github/workflows/release.yml"], None, [])
    assert (top / ".github/workflows/release.yml").read_text(encoding="utf-8") == RAISED
    assert (top / ".github/workflows/ci.yml").read_text(encoding="utf-8") == ci
    assert (top / CONFIG_PATH).read_bytes() == config
    assert not (top / LOCAL_LAND).exists()
    again = stopped(run(top, "--apply", "workflows-major", at=ONE))
    assert "upgrade workflows-major doesn't apply" in again
    below = checkout(tmp_path / "b", workflows=FILES)
    assert "doesn't apply" in stopped(run(below, "--apply", "workflows-major", at=Version(0, 423, 0)))


def test_s175_12_crlf_stays_and_an_exact_tag_a_sha_and_a_branch_are_no_pin() -> None:
    assert raised(RELEASE.replace("\n", "\r\n"), 1) == RAISED.replace("\n", "\r\n")
    found = pins({"release.yml": RELEASE})
    assert found == (Pin("release.yml", "prepare", "prepare.yml", 0), Pin("release.yml", "land", "land.yml", 0))
    for ref in ("main", "v0.1.0", "0" * 40):
        assert pins({"x.yml": f"jobs:\n  a:\n    uses: shipmill/shipmill/.github/workflows/land.yml@{ref}\n"}) == ()


def test_s175_12_a_local_land_job_is_written_anew_where_a_workflow_calls_it(tmp_path: Path) -> None:
    local = RELEASE.replace('"shipmill/shipmill/.github/workflows/land.yml@v0"', f"./{LOCAL_LAND.as_posix()}", 1)
    top = checkout(tmp_path, workflows={".github/workflows/release.yml": local, LOCAL_LAND.as_posix(): "jobs: {}\n"})
    wrote = raise_workflows(WorkingTree(top), major_of(top), workflow_files.in_checkout(top), local_land)
    assert wrote == (Path(".github/workflows/release.yml"), LOCAL_LAND)
    assert (top / LOCAL_LAND).read_text(encoding="utf-8") == local_land()


def test_s175_12_its_issue_opens_names_the_lines_and_closes_once_they_moved(tmp_path: Path) -> None:
    top = checkout(tmp_path, workflows=FILES)
    major, github = major_of(top), FakeGitHub()
    assert major is not None
    raw: dict[str, object] = {}
    (opened,) = propose(raw, Autonomy.PROPOSE, github, "fix", major)
    issue = github.issues[opened.issue]
    assert (opened.id, issue.title) == ("workflows-major", title(major))
    assert "- `.github/workflows/release.yml`, job `prepare`: `prepare.yml@v0`" in unmarked(issue.body)
    propose(raw, Autonomy.PROPOSE, github, "fix")  # a 0.x run knows nothing of the pins, and leaves it
    assert opened.issue not in github.closed_issues
    (top / ".github/workflows/release.yml").write_text(RAISED, encoding="utf-8")
    (closed,) = propose(raw, Autonomy.PROPOSE, github, "fix", major_of(top))
    assert (closed.issue, str(closed.outcome)) == (opened.issue, "closed")


def test_s175_12_a_declined_major_stays_declined_and_the_next_one_is_offered(tmp_path: Path) -> None:
    top = checkout(tmp_path, workflows=FILES)
    one, two = major_of(top), major_of(top, Version(2, 1, 0))
    assert one is not None and two is not None
    declined = FakeGitHub()
    number = declined.create_issue(title(one), body(one), (UPGRADE,))
    declined.close_issue(number, "not now")
    issues = declined.labelled_issues(UPGRADE)
    assert offers({}, issues, one) == ()
    assert [offer.upgrade for offer in offers({}, issues, two)] == [two]
    assert marked(marker(one)) != marked(marker(two))


def test_s175_12_a_pin_changes_what_the_gate_compares_its_last_proposals_by(tmp_path: Path) -> None:
    raw = {"name": "demo"}
    top = checkout(tmp_path, workflows=FILES)
    assert digest_of(raw, major_of(top)) != digest_of(raw)
    (top / ".github/workflows/release.yml").write_text(RAISED, encoding="utf-8")
    assert digest_of(raw, major_of(top)) == digest_of(raw)


def test_s175_12_the_config_catalogue_has_no_such_id() -> None:
    with pytest.raises(ShipmillError, match="unknown upgrade workflows-major"):
        find(UpgradeId("workflows-major"))
