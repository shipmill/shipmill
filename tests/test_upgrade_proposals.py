"""Spec 014: `shipmill upgrade --propose`, land.yml's upgrade job, doctor's
permission warning, and the pending upgrades in `shipmill status`"""

import dataclasses
import json
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from shipmill import UVX
from shipmill.commands._doctor.row import Row
from shipmill.commands.status import Config, read_upgrades
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.status_report import Problem, ProblemKind, StatusVerdict
from shipmill.domain.items.label import Labels
from shipmill.domain.items.label_registry import UPGRADE, UPGRADE_LATER
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.marks import config_marks
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.caller import CALLER
from shipmill.domain.release.version import Version
from shipmill.domain.release.workflow_run import Forbidden
from shipmill.forge.labelled_issues import parse_labelled
from shipmill.ops.status_report import Issue as StatusIssue
from shipmill.ops.status_report import report
from shipmill.policy import Style, VersionFiles
from shipmill.policy.callers import Detected, caller_text
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.upgrade import UpgradeId
from shipmill.policy.upgrade_catalogue import find
from shipmill.policy.upgrade_issue import Offer, asked, body, marker, renewed

from . import configs
from .conftest import POLICY, FakeGitHub, Repo
from .doctoring import a_row, doctor, main
from .test_status_picture import REPO, facts
from .upgrading import refusal, upgraded

ROOT = Path(__file__).parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
AGENTS = '\n[agents]\nprompt = "triage {repo}"\n\n[autonomy]\nland = "propose"\n'  # agent-autonomy decided
FRAGMENTS = find(UpgradeId("changelog-fragments"))
# a second upgrade to list beside the fragments one; the catalogue offers no other that adds a key
OTHER = dataclasses.replace(FRAGMENTS, id=UpgradeId("other-upgrade"), changes="another opt-in")
DECIDED = POLICY.replace("[changelog]\n", '[changelog]\nfragments = "changelog.d"\n')
NO_MAJOR = POLICY.replace('major = ["Breaking"]\n', "")  # no breaking stable candidate (spec 029)


def write_config(root: Path, text: str) -> None:
    path = root / CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def propose(root: Path, github: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> list[str]:
    assert upgraded(root, "--propose", github=github) == 0
    return capsys.readouterr().out.splitlines()


def by_id(github: FakeGitHub) -> dict[str, LabelledIssue]:
    """The open shipmill-upgrade issues by the id their upgrade pair names"""
    found = {}
    for issue in github.open_labelled_issues(UPGRADE):
        mark = config_marks.upgrade(issue.body)
        assert mark is not None, f"#{issue.number} opens with no upgrade pair"
        found[mark.id] = issue
    return found


def recorded(body: str, version: str) -> str:
    """The fragments issue's body with its pair recording version in place of 0.37.0"""
    return configs.asked_again(body, "changelog-fragments", "0.37.0", version)


# -- proposing (S-014-5) ---------------------------------------------------------------------


def test_s014_5_propose_opens_one_issue_per_pending_upgrade_with_its_pair_first(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    write_config(repo.root, POLICY + AGENTS)
    out = propose(repo.root, repo.github, capsys)
    issues = by_id(repo.github)
    assert sorted(issues) == ["changelog-fragments"]
    for upgrade in (FRAGMENTS,):
        issue = issues[str(upgrade.id)]
        pair = f"Upgrade {upgrade.id} from 0.37.0.\n<!-- shipmill:upgrade id={upgrade.id} version=0.37.0 -->"
        assert issue.body.startswith(f"{pair}\n") and marker(upgrade) == pair
        assert repo.github.labels[issue.number] == (UPGRADE,)
        assert f"opened #{issue.number}: {upgrade.id}" in out
    text = issues["changelog-fragments"].body
    assert '```toml\n[changelog]\nfragments = "changelog.d"\n```' in text
    assert "creates `changelog.d/README.md`" in text
    assert "upgrade --apply changelog-fragments" in text and "close this issue" in text


def test_s014_5_the_next_run_updates_the_same_issue_in_place(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    propose(repo.root, repo.github, capsys)
    (number,) = repo.github.issues
    assert propose(repo.root, repo.github, capsys) == [f"unchanged #{number}: changelog-fragments"]
    assert repo.github.edits == 0
    stale = repo.github.issues[number]
    older = recorded(stale.body, "0.36.0").replace("Why:", "Why (old):")
    repo.github.update_issue(number, "an older title", older)
    edits = repo.github.edits
    assert propose(repo.root, repo.github, capsys) == [f"updated #{number}: changelog-fragments"]
    assert list(repo.github.issues) == [number] and repo.github.edits == edits + 1
    assert repo.github.issues[number].body == marked(body(FRAGMENTS))
    assert repo.github.issues[number].title == "shipmill upgrade: turn on changelog-fragments"


def test_s014_5_observe_opens_none_and_act_opens_them(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    write_config(repo.root, POLICY + '\n[autonomy]\nupgrade = "observe"\n')
    out = propose(repo.root, repo.github, capsys)
    assert repo.github.issues == {}
    assert out == ["upgrade autonomy is observe: no upgrade issue opened or updated"]
    write_config(repo.root, POLICY + '\n[autonomy]\nupgrade = "act"\n')
    propose(repo.root, repo.github, capsys)
    assert sorted(by_id(repo.github)) == ["changelog-fragments"]


def test_s014_5_propose_prints_json(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    assert upgraded(repo.root, "--propose", "--json", github=repo.github) == 0
    (number,) = repo.github.issues
    assert json.loads(capsys.readouterr().out) == [{"id": "changelog-fragments", "issue": number, "outcome": "opened"}]


def test_propose_and_apply_go_alone(repo: Repo) -> None:
    assert "not allowed with argument" in refusal(repo.root, "--propose", "--apply", "changelog-fragments")


# -- a declined upgrade (S-014-6) ------------------------------------------------------------


def test_s014_6_an_issue_closed_without_the_key_is_never_proposed_again_nor_listed(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    write_config(repo.root, POLICY + AGENTS)
    propose(repo.root, repo.github, capsys)
    declined = by_id(repo.github)["changelog-fragments"].number
    repo.github.close_issue(declined, "not for us")  # a person closes it, as not planned or completed
    for _ in range(2):
        out = propose(repo.root, repo.github, capsys)
        assert by_id(repo.github) == {}
        assert not any("changelog-fragments" in line for line in out)
    assert upgraded(repo.root, "--json", github=repo.github) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert upgraded(repo.root, github=repo.github) == 0
    assert "changelog-fragments" not in capsys.readouterr().out


def test_s014_6_a_reopened_issue_is_proposed_again(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    propose(repo.root, repo.github, capsys)
    (number,) = repo.github.issues
    repo.github.close_issue(number, "")
    reopened = repo.github.closed_issues.pop(number)
    repo.github.issues[number] = LabelledIssue(number, reopened.title, reopened.body)
    assert propose(repo.root, repo.github, capsys) == [f"unchanged #{number}: changelog-fragments"]


def test_s014_6_an_issue_its_pair_doesnt_open_is_not_a_proposal(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    number = repo.github.create_issue("about fragments", f"see below\n{marker(FRAGMENTS)}\n", (UPGRADE,))
    repo.github.issues[number] = LabelledIssue(
        number, "about fragments", f"see below\n{marker(FRAGMENTS)}\n"
    )  # a person's
    repo.github.close_issue(number, "")
    out = propose(repo.root, repo.github, capsys)
    assert len(out) == 1 and out[0].startswith("opened #")


# -- a decided upgrade (S-014-7) -------------------------------------------------------------


@pytest.mark.parametrize("level", ["propose", "observe"])
@pytest.mark.parametrize("value", ['"changelog.d"', "false"])  # any value is a decision
def test_s014_7_a_config_that_holds_the_key_closes_its_open_issue_as_completed(
    repo: Repo, capsys: pytest.CaptureFixture[str], level: str, value: str
) -> None:
    propose(repo.root, repo.github, capsys)
    (number,) = repo.github.issues
    decided = POLICY.replace("[changelog]\n", f"[changelog]\nfragments = {value}\n")
    write_config(repo.root, decided + f'\n[autonomy]\nupgrade = "{level}"\n')
    out = propose(repo.root, repo.github, capsys)
    assert out[0] == f"closed #{number}: changelog-fragments"
    assert repo.github.issues == {} and number in repo.github.closed_issues
    assert "sets `fragments`" in repo.github.closed[number]  # closed with gh's default reason: completed
    assert not any(line.startswith("closed") for line in propose(repo.root, repo.github, capsys))


@pytest.mark.parametrize("level", ["propose", "observe"])
def test_s031_21_propose_closes_an_open_plugin_update_issue_as_withdrawn(
    repo: Repo, capsys: pytest.CaptureFixture[str], level: str
) -> None:
    # 0.37.0 to 0.59.1 proposed plugin-update; its open issue names an id `upgrade --apply` no longer knows
    old = configs.upgrade_pair("plugin-update", "0.37.0") + "\nshipmill 0.37.0 offers **plugin-update**\n"
    number = repo.github.create_issue("shipmill upgrade: turn on plugin-update", old, (UPGRADE,))
    write_config(repo.root, DECIDED + AGENTS + f'upgrade = "{level}"\n')  # AGENTS ends in [autonomy]
    out = propose(repo.root, repo.github, capsys)
    assert out[0] == f"withdrawn #{number}: plugin-update"
    assert number in repo.github.closed_issues and repo.github.issues == {}
    assert "no longer offers plugin-update" in repo.github.closed[number]
    assert "spec 031" in repo.github.closed[number]
    assert not any(line.startswith("withdrawn") for line in propose(repo.root, repo.github, capsys))


# -- "not now" (S-014-14) ---------------------------------------------------------------------


def later(repo: Repo, capsys: pytest.CaptureFixture[str], recorded: str) -> int:
    """The fragments issue, answered "not now" while its pair recorded the version given"""
    propose(repo.root, repo.github, capsys)
    (number,) = repo.github.issues
    issue = repo.github.issues[number]
    stale = configs.asked_again(issue.body, "changelog-fragments", "0.37.0", recorded)
    repo.github.issues[number] = LabelledIssue(number, issue.title, stale)
    repo.github.labels[number] = (UPGRADE, UPGRADE_LATER)
    return number


@pytest.mark.parametrize("recorded", ["0.37.0", "0.100.0", "0.37.1", "1.0.0rc1"])
def test_s014_14_propose_keeps_the_later_label_while_the_upgrade_is_not_newer(
    repo: Repo, capsys: pytest.CaptureFixture[str], recorded: str
) -> None:
    # 0.100.0 sorts before 0.37.0 as text and after it as a version: the order is the version's;
    # a newer recorded version is a newer shipmill's issue, left as it is (S-047-7)
    number = later(repo, capsys, recorded)
    for _ in range(2):  # the label holds on the next run too
        assert propose(repo.root, repo.github, capsys) == [f"unchanged #{number}: changelog-fragments"]
        assert repo.github.labels[number] == (UPGRADE, UPGRADE_LATER)


@pytest.mark.parametrize("recorded", ["0.36.0", "0.9.0", "0.37.0rc2", "0.37.0.dev1"])
def test_s014_14_propose_takes_the_later_label_off_once_the_upgrade_is_newer(
    repo: Repo, capsys: pytest.CaptureFixture[str], recorded: str
) -> None:
    # 0.9.0 sorts after 0.37.0 as text and before it as a version
    number = later(repo, capsys, recorded)
    assert propose(repo.root, repo.github, capsys) == [f"renewed #{number}: changelog-fragments"]
    assert repo.github.labels[number] == (UPGRADE,)
    assert repo.github.issues[number].body == marked(body(FRAGMENTS))  # the pair now records 0.37.0
    assert propose(repo.root, repo.github, capsys) == [f"unchanged #{number}: changelog-fragments"]


def test_s014_14_an_unreadable_recorded_version_keeps_the_label(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    number = later(repo, capsys, "someday")
    assert propose(repo.root, repo.github, capsys) == [f"updated #{number}: changelog-fragments"]
    assert repo.github.labels[number] == (UPGRADE, UPGRADE_LATER)


def test_s014_14_only_an_issue_with_the_label_renews(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    number = later(repo, capsys, "0.36.0")
    repo.github.labels[number] = (UPGRADE,)  # never answered "not now": no label to take off
    assert propose(repo.root, repo.github, capsys) == [f"updated #{number}: changelog-fragments"]
    newer = dataclasses.replace(FRAGMENTS, version=Version.parse("0.38.0"))
    waiting = LabelledIssue(number, "t", marked(marker(FRAGMENTS)), labels=Labels.of([UPGRADE, UPGRADE_LATER]))
    assert asked(waiting) == Version.parse("0.37.0")
    assert renewed(newer, waiting)
    assert not renewed(FRAGMENTS, waiting)
    assert not renewed(newer, dataclasses.replace(waiting, labels=Labels.of([UPGRADE])))


# -- two shipmills on one issue (spec 047) ---------------------------------------------------


@pytest.mark.parametrize("recorded", ["0.38.0", "0.100.0", "1.0.0rc1"])
@pytest.mark.parametrize("labels", [(UPGRADE,), (UPGRADE, UPGRADE_LATER)])
def test_s047_7_an_issue_a_newer_shipmill_wrote_keeps_its_title_body_and_labels(
    repo: Repo, capsys: pytest.CaptureFixture[str], recorded: str, labels: tuple[str, ...]
) -> None:
    # 0.100.0 sorts before 0.37.0 as text and after it as a version: the order is the version's
    propose(repo.root, repo.github, capsys)
    (number,) = repo.github.issues
    issue = repo.github.issues[number]
    newer = configs.asked_again(issue.body, "changelog-fragments", "0.37.0", recorded).replace("Why:", "Why (newer):")
    repo.github.issues[number] = LabelledIssue(number, "shipmill upgrade: a newer title", newer)
    repo.github.labels[number] = labels
    edits = repo.github.edits
    for _ in range(2):
        assert propose(repo.root, repo.github, capsys) == [f"unchanged #{number}: changelog-fragments"]
        assert repo.github.issues[number].title == "shipmill upgrade: a newer title"
        assert repo.github.issues[number].body == newer
        assert repo.github.labels[number] == labels
        assert repo.github.edits == edits and list(repo.github.issues) == [number]
    assert upgraded(repo.root, "--propose", "--json", github=repo.github) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"id": "changelog-fragments", "issue": number, "outcome": "unchanged"}
    ]


@pytest.mark.parametrize("level", ["propose", "observe"])
def test_s047_8_an_issue_naming_an_id_shipmill_doesnt_know_stays_open_and_unchanged(
    repo: Repo, capsys: pytest.CaptureFixture[str], level: str
) -> None:
    # a newer shipmill's upgrade: neither the catalogue nor WITHDRAWN names it
    text = configs.upgrade("some-future-upgrade", "9.0.0", "shipmill 9.0.0 offers **some-future-upgrade**\n")
    labels = (UPGRADE, UPGRADE_LATER)
    number = repo.github.create_issue("shipmill upgrade: turn on some-future-upgrade", text, labels)
    edits = repo.github.edits
    write_config(repo.root, DECIDED + AGENTS + f'upgrade = "{level}"\n')  # AGENTS ends in [autonomy]
    for _ in range(2):
        assert upgraded(repo.root, "--propose", "--json", github=repo.github) == 0
        assert json.loads(capsys.readouterr().out) == []  # not listed: the run did nothing to it
        assert list(repo.github.issues) == [number] and repo.github.closed_issues == {}
        assert repo.github.issues[number].title == "shipmill upgrade: turn on some-future-upgrade"
        assert repo.github.issues[number].body == marked(text)
        assert repo.github.labels[number] == labels and repo.github.edits == edits


def test_s014_14_the_labels_are_read_with_the_issues() -> None:
    labels = [{"name": UPGRADE}, {"name": UPGRADE_LATER}]
    found = [{"number": 7, "title": "t", "body": "b", "state": "OPEN", "closedAt": None, "labels": labels}]
    (issue,) = parse_labelled(json.dumps(found))
    assert issue.labels.names == (UPGRADE, UPGRADE_LATER)


# -- the release workflow (S-014-8) ----------------------------------------------------------


def _job(text: str, name: str) -> str:
    start = text.index(f"\n  {name}:\n")
    following = re.search(r"\n  [\w-]+:\n", text[start + 1 :])
    return text[start : start + 1 + following.start()] if following else text[start:]


def test_s014_8_land_yml_proposes_in_its_own_job_after_a_release_landed() -> None:
    text = (WORKFLOWS / "land.yml").read_text(encoding="utf-8")
    job = _job(text, "upgrade")
    # only after a release landed, never a dry run, nor a land that found nothing to land (#3600)
    assert job.startswith("\n  upgrade:\n    needs: land\n    if: needs.land.outputs.landed != 'false'\n")
    # no permissions: the caller's land grant, `issues: write` included; a nested job asking
    # for more than the caller grants fails the whole run, release included
    assert "permissions:" not in job
    assert 'shipmill upgrade --propose | tee -a "$GITHUB_STEP_SUMMARY"' in job
    assert "shell: bash" in job  # -eo pipefail: a failed propose fails the job despite the tee
    for other in ("land", "close-proposal", "cleanup"):  # no job waits on it: it never stops a release
        assert not re.search(r"^    (?:needs|if):.*upgrade", _job(text, other), re.MULTILINE)
    assert "upgrade" not in (WORKFLOWS / "prepare.yml").read_text(encoding="utf-8").split("\njobs:", 1)[1]


@pytest.mark.parametrize("caller", ["release.yml", "init"])
def test_s014_8_the_caller_needs_no_job_of_its_own_only_its_land_grant(caller: str) -> None:
    if caller == "init":
        text = caller_text(Detected("demo", "main", Style.KEEP_A_CHANGELOG, VersionFiles.NONE), "ci.yml")
    else:
        text = (WORKFLOWS / caller).read_text(encoding="utf-8")
    assert "\n  upgrade:\n" not in text and "upgrade.yml" not in text
    assert re.search(r"^      issues: write\b", _job(text, "land"), re.MULTILINE)
    assert not (WORKFLOWS / "upgrade.yml").exists()


class Refusing(FakeGitHub):
    """GitHub refusing every write, as for a job without `issues: write`"""

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> int:
        raise Forbidden("gh issue create --title failed: Resource not accessible by integration (HTTP 403)")

    def close_issue(self, number: int, comment: str) -> None:
        raise Forbidden("gh issue close failed: Resource not accessible by integration (HTTP 403)")


def test_s014_8_a_failure_names_the_upgrade_and_the_fix(repo: Repo) -> None:
    with pytest.raises(ShipmillError, match=r"^upgrade changelog-fragments: gh issue create .*HTTP 403.*") as found:
        upgraded(repo.root, "--propose", github=Refusing())
    assert f"grant `issues: write` to the job in {CALLER} that calls shipmill's land.yml" in str(found.value)
    refusing = Refusing()
    number = FakeGitHub.create_issue(refusing, "t", f"{marker(FRAGMENTS)}\n", (UPGRADE,))
    write_config(repo.root, DECIDED)
    with pytest.raises(ShipmillError, match=r"^upgrade changelog-fragments: gh issue close"):
        upgraded(repo.root, "--propose", github=refusing)
    assert number in refusing.issues


class Unreadable(FakeGitHub):
    def labelled_issues(self, label: str) -> list[LabelledIssue]:
        raise ShipmillError("gh issue list --label failed: HTTP 401: Bad credentials")


def test_s014_8_a_failed_read_names_the_pending_upgrades(repo: Repo) -> None:
    with pytest.raises(ShipmillError, match=r"^can't read the shipmill-upgrade issues \(changelog-fragments\): "):
        upgraded(repo.root, "--propose", github=Unreadable())


# -- doctor (S-014-9) ------------------------------------------------------------------------

LAND_JOB = """\
jobs:
  prepare:
    uses: shipmill/shipmill/.github/workflows/prepare.yml@v0
    permissions:
      contents: write
      issues: write
  land:
    uses: shipmill/shipmill/.github/workflows/land.yml@v0
    permissions:
      contents: write
      actions: write
      issues: {issues}
"""


def upgrade_checks(repo: Repo) -> list[Row]:
    return [c for c in doctor(repo.root, repo.github, repo=REPO) if c.name in ("upgrade", "upgrades", "permissions")]


def test_s014_9_doctor_warns_about_issues_write_only_when_upgrades_propose_and_one_is_pending(repo: Repo) -> None:
    write_config(repo.root, NO_MAJOR)  # spec 029's breaking-candidate reason stays out of this test
    repo.write(str(CALLER), LAND_JOB.split("  land:\n")[0])  # no land job: the workflow check's failure
    assert [c.status for c in upgrade_checks(repo)] == ["PASS"]
    repo.write(str(CALLER), LAND_JOB.format(issues="read"))
    (warn,) = [c for c in upgrade_checks(repo) if c.status == "WARN"]
    assert warn.name == "permissions"
    assert warn.detail == (
        "upgrade autonomy is propose and 1 upgrade(s) pending, but the land job in .github/workflows/release.yml,"
        " whose grant proposes them, grants no `issues: write`: add it"
    )
    write_config(repo.root, NO_MAJOR + '\n[autonomy]\nupgrade = "act"\n')
    assert [c.status for c in upgrade_checks(repo)] == ["PASS", "WARN"]
    write_config(repo.root, NO_MAJOR + '\n[autonomy]\nupgrade = "observe"\n')  # observe: no issue to open
    assert [c.status for c in upgrade_checks(repo)] == ["PASS"]
    (repo.root / "changelog.d").mkdir()
    write_config(repo.root, DECIDED.replace('major = ["Breaking"]\n', ""))  # nothing pending
    assert upgrade_checks(repo) == []
    write_config(repo.root, NO_MAJOR)
    repo.github.close_issue(repo.github.create_issue("t", f"{marker(FRAGMENTS)}\n", (UPGRADE,)), "")
    assert upgrade_checks(repo) == []  # declined: nothing pending either
    repo.github.closed_issues.clear()
    repo.write(str(CALLER), LAND_JOB.format(issues="write"))
    assert [c.status for c in upgrade_checks(repo)] == ["PASS"]


def test_s014_9_pending_upgrades_alone_never_make_doctor_exit_1(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write(str(CALLER), LAND_JOB.format(issues="read"))
    (repo.root / "changelog.d").mkdir()
    write_config(repo.root, DECIDED + AGENTS)
    decided = {c.name for c in doctor(repo.root, repo.github) if c.status == "FAIL"}
    no_claude = {"PATH": ""}  # no claude on PATH: no hook self-test against this host's real install
    code = main(["--repo", str(repo.root), "doctor"], github=repo.github, environ=no_claude)
    assert "PASS upgrade:" not in capsys.readouterr().out
    write_config(repo.root, POLICY + AGENTS)
    assert main(["--repo", str(repo.root), "doctor"], github=repo.github, environ=no_claude) == code
    assert "PASS upgrade: changelog-fragments pending" in capsys.readouterr().out
    checks = doctor(repo.root, repo.github, repo=REPO)
    assert {c.name for c in checks if c.status == "FAIL"} == decided
    shown = [c for c in checks if c.name == "upgrade"]
    assert [c.status for c in shown] == ["PASS"]
    assert shown[0].detail.startswith(f"changelog-fragments pending (shipmill 0.37.0): {FRAGMENTS.changes}; fix: ")
    fixes = (f"{form} upgrade --apply changelog-fragments" for form in ("shipmill", UVX))
    assert shown[0].detail.endswith(tuple(fixes))  # bare or the uvx form
    number = repo.github.create_issue("t", f"{marker(FRAGMENTS)}\n", (UPGRADE,))
    shown = [c for c in doctor(repo.root, repo.github, repo=REPO) if c.name == "upgrade"]
    assert shown[0].detail.endswith(f"fix: https://github.com/{REPO}/issues/{number}")


def test_doctor_says_when_it_cant_read_the_upgrade_issues(repo: Repo) -> None:
    (check,) = [c for c in doctor(repo.root, None) if c.name == "upgrades"]
    assert check == a_row("WARN", "upgrades", f"can't read the {UPGRADE} issues: gh isn't installed")


# -- status (S-014-15) -----------------------------------------------------------------------


def test_s014_15_status_lists_each_pending_upgrade_with_its_issue_or_the_apply_command() -> None:
    found = report(facts(upgrades=[Offer(FRAGMENTS, None), Offer(OTHER, 42)]))
    offered, kind = "a config upgrade is offered: ", ProblemKind.CONFIG_UPGRADE
    assert found.machinery.notices == (
        Problem(
            kind, f"{offered}changelog-fragments, {FRAGMENTS.changes}", "shipmill upgrade --apply changelog-fragments"
        ),
        Problem(
            kind,
            f"{offered}other-upgrade, {OTHER.changes}",
            f"https://github.com/{REPO}/issues/42",
            (ItemRef(REPO, 42),),
        ),
    )
    assert found.verdict is StatusVerdict.IDLE  # an offer, not a reason for the verdict


@pytest.mark.parametrize("state", ["NEW", "DECIDED"])
def test_s014_15_status_lists_an_upgrade_issue_on_its_upgrade_notice_only(state: str) -> None:
    # triage_state.py reads an upgrade issue as any issue (NEW, or DECIDED once its question is
    # answered), but github-ship-watch owns it: with no UPGRADE_PENDING row, so put off or with its
    # pull request open (S-014-10), it is no work an agent can take
    found = report(facts(upgrades=[Offer(OTHER, 42)], issues=[StatusIssue(42, state), StatusIssue(7, "NEW")]))
    assert [notice.fix for notice in found.machinery.notices] == [f"https://github.com/{REPO}/issues/42"]
    assert [str(work.ref) for work in found.next.items] == [f"{REPO}#7"]


class Gh:
    def __init__(self, answer: list[dict[str, object]]) -> None:
        self.answer = answer
        self.seen: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(self.answer), "")


def committed(root: Path) -> Config:
    """The config as status reads it, its text at origin/HEAD (#3237): here the file's"""
    path = root / CONFIG_PATH
    return Config(path.read_text(encoding="utf-8") if path.is_file() else None, None)


def test_s014_15_status_reads_the_issues_and_leaves_out_a_declined_upgrade(tmp_path: Path) -> None:
    write_config(tmp_path, POLICY + AGENTS)
    opened = {"number": 5, "title": "t", "body": marked(marker(FRAGMENTS)), "state": "OPEN", "closedAt": None}
    opened["labels"] = [{"name": UPGRADE}]
    gh = Gh([opened])
    assert read_upgrades(REPO, committed(tmp_path), gh) == (Offer(FRAGMENTS, 5),)
    (cmd,) = gh.seen
    assert cmd[:3] == ["gh", "issue", "list"] and cmd[-2:] == ["-R", REPO] and UPGRADE in cmd
    closed = {"number": 3, "title": "t", "body": marked(marker(FRAGMENTS)), "state": "CLOSED", "labels": []}
    closed["closedAt"] = "2026-10-01T00:00:00Z"
    declined = Gh([closed])
    assert read_upgrades(REPO, committed(tmp_path), declined) == ()  # closed without the key: declined
    write_config(tmp_path, DECIDED)  # nothing pending: GitHub isn't asked
    assert read_upgrades(REPO, committed(tmp_path), gh) == () and len(gh.seen) == 1
    assert read_upgrades(REPO, committed(tmp_path / "none"), gh) == ()  # no config
