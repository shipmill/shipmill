"""shipmill operate (#30): health checks recorded as deployment statuses, promotion after an
unbroken bake, a missed lane deploy, autonomy and the hold, --approve, and the operate caller;
rollback and incidents (#31)"""

import datetime as dt
import json
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from shipmill import cli_command
from shipmill.commands import operate as operate_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label_registry import PROPOSAL
from shipmill.domain.items.labelled_issue import AuthoredIssue, LabelledIssue
from shipmill.domain.release.answers import changes_answers
from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.domain.release.deployment import (
    COMPARE_PREFIX,
    STATUS_PREFIX,
    Deployment,
    DeploymentState,
    DeploymentStatus,
    StartedRun,
    address,
    tag_of,
)
from shipmill.domain.release.health import BODY_LIMIT, HttpResponse, Unreachable, excerpt, named_version, probe
from shipmill.domain.release.incident_issue import CommitIncident, Incident, read_incident
from shipmill.domain.release.plan import Decision, Event
from shipmill.domain.release.release_marks import Cause, IncidentState
from shipmill.domain.release.release_marks import incident as said
from shipmill.domain.release.version import Version
from shipmill.forge.operate_gh import OperateGh
from shipmill.forge.workflow_writer import WorkflowWriter
from shipmill.host.git import pull_numbers
from shipmill.host.release_tree import ReleaseTree
from shipmill.ops import area_record
from shipmill.ops.deploy_proposal import deploy_marker
from shipmill.ops.incident import shown_url
from shipmill.ops.operate_approve import approve, approve_rollback
from shipmill.policy import Lane
from shipmill.policy.autonomy import HOLD_LABEL
from shipmill.policy.callers import BOT_REPO, major_tag, operate_caller_text
from shipmill.policy.decide import CleanReleases
from shipmill.reconcile.compare_answers import PROBE_BODY_LIMIT
from shipmill.reconcile.operate_pass import Pass, Report, operate, summary
from shipmill.reconcile.release_plan import Planner

from . import releases
from .conftest import POLICY, T0, FakeGitHub, Repo
from .connecting import init_operate
from .doctoring import doctor
from .gh_fakes import SH_DROP
from .moved_commands import command
from .test_downstream_start import JOB

S = DeploymentState
STAGING = "https://staging.example.com/health"
PRODUCTION = "https://example.com/health"
ENVIRONMENTS = f"""
[environments.staging]
lane = "rc"
workflow = "deploy.yml"
health = "{STAGING}"

[environments.production]
from = "staging"
workflow = "deploy.yml"
health = "{PRODUCTION}"
bake_minutes = 60
"""
TO_PRODUCTION = ("deploy.yml", "v1.1.0rc1", "v1.1.0rc1", {"environment": "production"})


@dataclass
class FakeHttp:
    """Health answers by URL: a response, or Unreachable"""

    answers: dict[str, HttpResponse | Unreachable] = field(default_factory=dict)
    asked: list[tuple[str, float]] = field(default_factory=list)
    limits: dict[str, int] = field(default_factory=dict)  # the bytes each URL's last read was capped at
    # answers given in turn before the one in `answers`, by URL: a release that answers differently each time
    turns: dict[str, list[HttpResponse | Unreachable]] = field(default_factory=dict)

    def get(self, url: str, timeout: float, limit: int = BODY_LIMIT) -> HttpResponse:
        self.asked.append((url, timeout))
        self.limits[url] = limit
        queued = self.turns.get(url)
        answer = queued.pop(0) if queued else self.answers[url]
        if isinstance(answer, Unreachable):
            raise answer
        return answer

    def answer(self, url: str, body: str = "ok", status: int = 200, seconds: float = 0.2) -> None:
        self.answers[url] = HttpResponse(status, body, seconds)


@dataclass
class JobGh:
    """gh in operate.yml's job, answering every call alike: the token and the arguments of each"""

    answer: str = "{}"
    calls: list[tuple[str, list[str]]] = field(default_factory=list)

    def __call__(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        self.calls.append((env["GH_TOKEN"], args))
        return subprocess.CompletedProcess(args, 0, self.answer, "")


def operate_gh(tmp_path: Path, script: Path) -> OperateGh:
    """operate's GitHub in a workflow's job, with script as its gh"""

    def gh(args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        return subprocess.run([script, *args], input=stdin or "", capture_output=True, text=True, check=False)

    return OperateGh(WorkflowWriter(tmp_path, "operate", environ=JOB, gh=gh), "CHANGELOG.md")


def minutes(n: float) -> dt.datetime:
    return T0 + dt.timedelta(minutes=n)


def configure(repo: Repo, autonomy: str = "") -> None:
    repo.write(repo.policy_file, POLICY + ENVIRONMENTS + (f"\n[autonomy]\n{autonomy}" if autonomy else ""))


def tag(repo: Repo, name: str, at: dt.datetime) -> None:
    repo.at(at)
    repo.git.run("tag", "-a", name, "-m", name)


@pytest.fixture
def setup(repo: Repo) -> tuple[Repo, FakeHttp]:
    """production runs v1.0.0, staging got v1.1.0rc1 at T0; both answer healthy"""
    configure(repo)
    tag(repo, "v1.1.0rc1", minutes(-5))
    repo.github.deploy("production", "v1.0.0", T0 - dt.timedelta(days=20), S.IN_PROGRESS, S.SUCCESS)
    repo.github.deploy("staging", "v1.1.0rc1", minutes(-1), S.IN_PROGRESS, S.SUCCESS)  # success at T0
    http = FakeHttp()
    http.answer(STAGING, '{"status": "ok", "version": "1.1.0rc1"}')
    http.answer(PRODUCTION, '{"version": "v1.0.0"}')
    return repo, http


def whole_pass(repo: Repo, http: FakeHttp, at: dt.datetime, dry_run: bool = False) -> Pass:
    repo.github.now = at
    return operate(repo.policy, repo.git, repo.github, http, at, dry_run)


def run(repo: Repo, http: FakeHttp, at: dt.datetime, dry_run: bool = False) -> dict[str, Report]:
    return {r.environment: r for r in whole_pass(repo, http, at, dry_run).reports}


def staging_writes(repo: Repo) -> list[DeploymentState]:
    [staging] = repo.github.envs["staging"]
    return [state for deployment, state, _ in repo.github.status_writes if deployment == staging.id]


# -- health ----------------------------------------------------------------------------------


def test_the_version_rule_reads_a_json_version_only() -> None:
    assert named_version('{"version": "1.2.0", "python": "3.14.0"}') == "1.2.0"
    assert named_version("ok 1.2.0") is None  # plain text names no version
    assert named_version('{"version": 3}') is None
    assert named_version('["1.2.0"]') is None


@pytest.mark.parametrize(
    "body",
    [
        pytest.param('{"version": "1.0.0", "n": ' + "9" * 5000 + "}", id="an integer past Python's digit limit"),
        pytest.param("[" * BODY_LIMIT, id="nested past Python's stack"),
    ],
)
def test_3840_a_body_python_cannot_read_names_no_version_and_ends_no_pass(
    setup: tuple[Repo, FakeHttp], body: str
) -> None:
    assert named_version(body) is None
    repo, http = setup
    http.answer(STAGING, body)
    assert run(repo, http, minutes(5))["staging"].health == "healthy (HTTP 200), baking 5 of 60 min"
    http.answer(STAGING, body, status=503)
    assert run(repo, http, minutes(10))["staging"].health.startswith("unhealthy: HTTP 503")
    assert staging_writes(repo) == [S.IN_PROGRESS, S.FAILURE]


def test_a_version_mismatch_is_unhealthy_and_holds_the_promotion(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    http.answer(STAGING, '{"version": "1.0.0"}')  # a stale instance answering 200
    found = run(repo, http, minutes(90))
    assert found["staging"].health.startswith("unhealthy: answers version 1.0.0, but v1.1.0rc1 is deployed")
    assert staging_writes(repo) == [S.FAILURE]
    assert repo.github.dispatched == []
    assert "staging is unhealthy on v1.1.0rc1" in found["production"].action


@pytest.mark.parametrize(
    ("answer", "detail"),
    [
        (HttpResponse(503, "", 0.1), "HTTP 503"),
        (HttpResponse(200, "ok", 12.0), "answered in 12.0 s, over 10 s"),
        (Unreachable("connection refused"), "unreachable: connection refused"),
    ],
)
def test_a_failed_check_is_unhealthy(setup: tuple[Repo, FakeHttp], answer: HttpResponse, detail: str) -> None:
    repo, http = setup
    http.answers[STAGING] = answer
    assert run(repo, http, minutes(5))["staging"].health.startswith(f"unhealthy: {detail}")
    assert (STAGING, 10.0) in http.asked


def test_no_health_url_is_reported_and_bakes_on_time_alone(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    repo.write(repo.policy_file, repo.read(repo.policy_file).replace(f'health = "{STAGING}"\n', ""))
    assert run(repo, http, minutes(30))["staging"].health == "no health URL"
    assert repo.github.dispatched == []
    run(repo, http, minutes(61))
    assert repo.github.dispatched == [TO_PRODUCTION]
    assert staging_writes(repo) == []  # nothing checked, nothing recorded


# -- promotion -------------------------------------------------------------------------------


def test_promotion_only_after_an_unbroken_bake(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    found = run(repo, http, minutes(10))
    assert found["staging"].health == "healthy (HTTP 200, version 1.1.0rc1), baking 10 of 60 min"
    assert "v1.1.0rc1 baking on staging: 10 of 60 min" in found["production"].action
    run(repo, http, minutes(59))
    assert repo.github.dispatched == []
    found = run(repo, http, minutes(61))
    # dispatched on the tag, so the deployment GitHub records names it
    assert repo.github.dispatched == [TO_PRODUCTION]
    assert "dispatch deploy.yml with v1.1.0rc1 (healthy on staging for the 60 min bake)" in found["production"].action
    assert staging_writes(repo) == [S.IN_PROGRESS, S.SUCCESS]
    # production's own latest status was success already, and nothing is promoted from it
    assert len(repo.github.status_writes) == 2


def test_a_failed_check_restarts_the_bake(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    run(repo, http, minutes(10))
    http.answer(STAGING, "", status=500)
    assert "failing for 0 min" in run(repo, http, minutes(30))["staging"].health
    assert "failing for 5 min" in run(repo, http, minutes(35))["staging"].health
    http.answer(STAGING, '{"version": "1.1.0rc1"}')
    run(repo, http, minutes(40))
    run(repo, http, minutes(61))  # 61 min since the success, but only 21 since the recovery
    assert repo.github.dispatched == []
    run(repo, http, minutes(101))
    assert repo.github.dispatched == [TO_PRODUCTION]
    # a failure per failed check, up to rollback_after (3): they count the checks failed in a row
    assert staging_writes(repo) == [S.IN_PROGRESS, S.FAILURE, S.FAILURE, S.IN_PROGRESS, S.SUCCESS]


def test_a_promotion_is_dispatched_once(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    run(repo, http, minutes(61))
    repo.github.deploy("production", "v1.1.0rc1", minutes(62), S.IN_PROGRESS)
    found = run(repo, http, minutes(71))
    assert repo.github.dispatched == [TO_PRODUCTION]
    assert "v1.1.0rc1 was deployed here already (in_progress)" in found["production"].action


def test_a_promotion_still_queued_is_not_dispatched_again(setup: tuple[Repo, FakeHttp]) -> None:
    # a deploy job creates its deployment only when it starts: behind a build job or a wait
    # for a runner, the next operate run finds no deployment of the tag yet, but the run
    repo, http = setup
    run(repo, http, minutes(61))
    found = run(repo, http, minutes(71))
    assert repo.github.dispatched == [TO_PRODUCTION]
    assert "deploy.yml already ran with v1.1.0rc1 (queued, run 1)" in found["production"].action


def test_a_deploy_run_that_failed_before_its_deployment_is_not_retried(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    run(repo, http, minutes(61))
    workflow, ref, queued = repo.github.runs[0]
    repo.github.runs[0] = (workflow, ref, replace(queued, status="completed"))  # its build job failed
    found = run(repo, http, minutes(81))
    assert repo.github.dispatched == [TO_PRODUCTION]
    assert "deploy.yml already ran with v1.1.0rc1 (completed, run 1)" in found["production"].action


def test_the_source_run_of_a_shared_workflow_does_not_block_the_promotion(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    repo.github.now = minutes(-3)  # staging's own deploy.yml run on the tag, before its deployment
    repo.github.dispatch("deploy.yml", "v1.1.0rc1", "v1.1.0rc1", {"environment": "staging"})
    repo.github.dispatched.clear()
    run(repo, http, minutes(61))
    assert repo.github.dispatched == [TO_PRODUCTION]


def test_approve_refuses_while_a_run_of_the_tag_is_queued(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    configure(repo, 'deploy.production = "propose"\n')
    run(repo, http, minutes(61))
    repo.github.dispatch(*TO_PRODUCTION)  # approved by hand already; its run is still queued
    with pytest.raises(ShipmillError, match=r"deploy.yml is running with v1.1.0rc1 already \(run 1, queued\)"):
        approve(repo.policy, repo.github, "production", dry_run=False)


def test_repeated_runs_write_no_duplicate_statuses(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    for at in (5, 10, 20):
        run(repo, http, minutes(at))
    assert staging_writes(repo) == [S.IN_PROGRESS]
    for at in (70, 80, 90):
        run(repo, http, minutes(at))
    assert staging_writes(repo) == [S.IN_PROGRESS, S.SUCCESS]
    assert all(d.startswith(STATUS_PREFIX) for _, _, d in repo.github.status_writes)


def test_a_dry_run_acts_on_nothing(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    assert run(repo, http, minutes(30), dry_run=True)["staging"].action.startswith("would mark in_progress")
    found = run(repo, http, minutes(90), dry_run=True)
    assert found["production"].action.startswith("would dispatch deploy.yml with v1.1.0rc1")
    configure(repo, 'deploy.production = "propose"\n')
    assert run(repo, http, minutes(90), dry_run=True)["production"].action.startswith("would propose v1.1.0rc1")
    assert repo.github.status_writes == [] and repo.github.dispatched == [] and repo.github.issues == {}


# -- autonomy and the hold -------------------------------------------------------------------


def test_propose_opens_one_issue_and_keeps_it(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    configure(repo, 'deploy.production = "propose"\n')
    found = run(repo, http, minutes(61))
    assert repo.github.dispatched == []
    [issue] = repo.github.issues.values()
    assert issue.title == "Ready to promote v1.1.0rc1 to production"
    assert deploy_marker("production") in issue.body
    assert "gh workflow run operate.yml -f approve=production -f dry-run=false" in issue.body
    opened = f"proposal #{issue.number} opened: v1.1.0rc1 (deploy.production autonomy is propose)"
    assert found["production"].action == opened
    run(repo, http, minutes(71))
    assert len(repo.github.issues) == 1 and repo.github.edits == 0


def test_a_proposer_opens_the_proposal_and_nothing_else(setup: tuple[Repo, FakeHttp]) -> None:
    """#1371: with the App's token (operate.yml's SHIPMILL_PROPOSAL_TOKEN), the "Ready to
    promote" issue is opened through it, so it is the App's and reaches the maintainer queue;
    the statuses, deploys, and every other read stay with the workflow token's client"""
    repo, http = setup
    configure(repo, 'deploy.production = "propose"\n')
    app = FakeGitHub()
    repo.github.now = minutes(61)
    reports = operate(repo.policy, repo.git, repo.github, http, minutes(61), False, proposer=app).reports
    [issue] = app.issues.values()
    assert issue.title == "Ready to promote v1.1.0rc1 to production"
    assert app.labels[issue.number] == (PROPOSAL,)
    assert repo.github.issues == {} and app.status_writes == [] and app.dispatched == []
    assert {r.environment: r for r in reports}["production"].action.startswith(f"proposal #{issue.number} opened")


def test_observe_only_reports(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    configure(repo, 'deploy.production = "observe"\n')
    found = run(repo, http, minutes(61))
    assert repo.github.dispatched == [] and repo.github.issues == {}
    assert "would deploy v1.1.0rc1" in found["production"].action
    assert found["production"].action.endswith("but deploy.production autonomy is observe")


def test_the_hold_turns_a_promotion_into_a_proposal(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    repo.github.holds = ["#7 Investigating"]
    run(repo, http, minutes(61))
    assert repo.github.dispatched == []
    [issue] = repo.github.issues.values()
    assert f"but held by {HOLD_LABEL} #7." in issue.body
    assert f"Close the open `{HOLD_LABEL}` issues first" in issue.body


def test_approve_deploys_the_proposed_tag_once(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    configure(repo, 'deploy.production = "propose"\n')
    run(repo, http, minutes(61))
    [number] = repo.github.issues
    repo.github.holds = ["#7 Investigating"]
    with pytest.raises(ShipmillError, match=f"held by {HOLD_LABEL} #7; close it to approve a deploy"):
        approve(repo.policy, repo.github, "production", dry_run=False)
    repo.github.holds = []
    assert approve(repo.policy, repo.github, "production", dry_run=True).startswith("would dispatch")
    assert repo.github.dispatched == []
    done = approve(repo.policy, repo.github, "production", dry_run=False)
    assert done == f"dispatched deploy.yml with v1.1.0rc1 to production; closed #{number}"
    assert repo.github.dispatched == [TO_PRODUCTION]
    assert "Approved" in repo.github.closed[number]
    with pytest.raises(ShipmillError, match="no open proposal to deploy to production"):
        approve(repo.policy, repo.github, "production", dry_run=False)
    with pytest.raises(ShipmillError, match="no environment 'qa'"):
        approve(repo.policy, repo.github, "qa", dry_run=False)


def test_a_proposal_closes_once_its_tag_is_deployed(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    configure(repo, 'deploy.production = "propose"\n')
    run(repo, http, minutes(61))
    [number] = repo.github.issues
    deployment = repo.github.deploy("production", "v1.1.0rc1", minutes(62), S.IN_PROGRESS)  # a person deploys it
    run(repo, http, minutes(64))
    assert number in repo.github.issues  # not running there yet
    repo.github.deploy("production", "v1.1.0rc1", minutes(65), S.IN_PROGRESS, S.SUCCESS)
    deployment += 1
    http.answer(PRODUCTION, '{"version": "v1.1.0rc1"}')
    assert run(repo, http, minutes(67), dry_run=True)["production"].action.endswith(
        f"would close proposal #{number}: v1.1.0rc1 deployed"
    )
    found = run(repo, http, minutes(67))
    assert found["production"].action.endswith(f"closed proposal #{number}: v1.1.0rc1 deployed")
    assert repo.github.closed == {number: f"production runs v1.1.0rc1 now (deployment {deployment})."}
    assert repo.github.dispatched == []


def test_a_proposal_for_an_older_tag_closes_naming_it(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    configure(repo, 'deploy.production = "propose"\n')
    run(repo, http, minutes(61))
    [number] = repo.github.issues
    tag(repo, "v1.1.0rc2", minutes(62))
    repo.github.deploy("production", "v1.1.0rc2", minutes(62), S.IN_PROGRESS, S.SUCCESS)
    http.answer(PRODUCTION, '{"version": "v1.1.0rc2"}')
    run(repo, http, minutes(70))
    assert repo.github.closed[number].endswith("This issue proposed v1.1.0rc1, so it is closed too.")


# -- a missed lane deploy --------------------------------------------------------------------


def test_a_missed_lane_deploy_is_dispatched_once(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    tag(repo, "v1.1.0rc2", minutes(100))  # land's dispatch to staging failed
    assert "v1.1.0rc2 just landed" in run(repo, http, minutes(110))["staging"].action
    rc2 = ("deploy.yml", "v1.1.0rc2", "v1.1.0rc2", {"environment": "staging"})
    assert rc2 not in repo.github.dispatched
    found = run(repo, http, minutes(131))
    assert rc2 in repo.github.dispatched
    assert "the newest rc release, which its deploy missed" in found["staging"].action
    repo.github.deploy("staging", "v1.1.0rc2", minutes(132), S.IN_PROGRESS, S.FAILURE)
    found = run(repo, http, minutes(141))
    assert repo.github.dispatched.count(rc2) == 1
    assert "v1.1.0rc2 was deployed here already (failure)" in found["staging"].action


# -- reading deployments ---------------------------------------------------------------------


def test_a_deployment_names_its_tag_by_ref_or_sha(repo: Repo) -> None:
    tags = repo.git.tags()
    sha = tags[0].commit

    def of(ref: str) -> Version | None:
        return tag_of(Deployment(1, ref, sha, T0), tags)

    assert of("v1.2.0") == Version(1, 2, 0)
    assert of("refs/tags/v1.2.0rc1") == Version(1, 2, 0, "rc", 1)
    assert of(sha) == Version(1, 0, 0)
    assert of("main") is None


def test_a_deployment_that_never_succeeded_is_not_current(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    repo.github.deploy("production", "v1.1.0rc1", minutes(1), S.IN_PROGRESS, S.FAILURE)
    assert run(repo, http, minutes(5))["production"].tag == "v1.0.0"


# -- the CLI, init, doctor, and the workflow -------------------------------------------------


def test_cli_operate_writes_the_summary(setup: tuple[Repo, FakeHttp], tmp_path: Path) -> None:
    repo, http = setup
    summary = tmp_path / "summary.md"
    argv = ["--repo", str(repo.root), "--now", minutes(61).isoformat(), "--step-summary", str(summary)]
    assert command(operate_command, *argv, environ={}, hub=repo.github, http=http).code == 0
    text = summary.read_text()
    assert "| Environment | Tag | Health | Action |" in text
    assert "| production | v1.0.0 |" in text
    assert repo.github.dispatched == [TO_PRODUCTION]


def test_init_operate_writes_the_caller_and_doctor_wants_it_only_when_used(repo: Repo) -> None:
    def operate_check() -> tuple[str, str] | None:
        found = {c.name: (c.status, c.detail) for c in doctor(repo.root, repo.github)}
        return found.get("operate")

    repo.write(repo.policy_file, POLICY + '\n[environments.staging]\nlane = "rc"\nworkflow = "deploy.yml"\n')
    assert operate_check() is None  # D-9: no from, no health, no warning
    configure(repo)
    status, detail = operate_check() or ("", "")
    assert status == "WARN" and f"`{cli_command()} init --operate` writes it" in detail
    init_operate(repo.root, force=False)
    assert operate_check() == (
        "PASS",
        f"{OPERATE_CALLER} runs shipmill operate with deployments, actions, issues: write; rolls back after 3"
        " failed checks in a row and opens an incident labelled 'incident', which holds rc, stable",
    )
    with pytest.raises(ShipmillError, match="exists; pass --force"):
        init_operate(repo.root, force=False)
    caller = operate_caller_text()
    repo.write(str(OPERATE_CALLER), caller.replace("      deployments: write", "      deployments: read"))
    assert operate_check() == ("WARN", f"the job in {OPERATE_CALLER} that calls operate.yml lacks deployments: write")
    repo.write(str(OPERATE_CALLER), caller.replace("      issues: write", "      issues: read"))
    lacks_issues = ("WARN", f"the job in {OPERATE_CALLER} that calls operate.yml lacks issues: write")
    assert operate_check() == lacks_issues  # a health URL: a failing environment opens an incident
    unchecked = re.sub(r'health = ".*"\n', "", POLICY + ENVIRONMENTS)
    repo.write(repo.policy_file, unchecked)  # promoted, but no health URL: no incident can open
    assert operate_check() == ("PASS", f"{OPERATE_CALLER} runs shipmill operate with deployments, actions: write")
    repo.write(repo.policy_file, unchecked + '\n[autonomy]\ndeploy.production = "propose"\n')  # a deploy opens one
    assert operate_check() == lacks_issues


SHIPMILL = Path(__file__).parent.parent  # this repository, which hosts shipmill's workflows
LOCAL_CALLER = ".github/workflows/operate-self.yml"


def test_doctor_accepts_the_bot_repo_calling_its_own_operate_yml_locally(repo: Repo) -> None:
    """In the repository hosting shipmill, operate.yml is the reusable workflow, so its caller
    has another name and calls it as ./.github/workflows/operate.yml (#53)"""

    def operate_check() -> tuple[str, str] | None:
        found = {c.name: (c.status, c.detail) for c in doctor(repo.root, repo.github)}
        return found.get("operate")

    configure(repo)
    repo.write(str(OPERATE_CALLER), (SHIPMILL / OPERATE_CALLER).read_text(encoding="utf-8"))
    uncalled = f"staging, production use from or health, but no job in {OPERATE_CALLER} calls shipmill's operate.yml"
    assert operate_check() == ("WARN", uncalled)
    local = operate_caller_text().replace(
        f"{BOT_REPO}/.github/workflows/operate.yml@{major_tag()}", f"./{OPERATE_CALLER}"
    )
    assert f"uses: ./{OPERATE_CALLER}\n" in local
    repo.write(LOCAL_CALLER, local)
    rolls_back = (
        "runs shipmill operate with deployments, actions, issues: write; rolls back after 3 failed checks in a row"
        " and opens an incident labelled 'incident', which holds rc, stable"
    )
    assert operate_check() == ("PASS", f"{LOCAL_CALLER} {rolls_back}")
    repo.write(LOCAL_CALLER, local.replace("      issues: write", "      issues: read"))
    assert operate_check() == ("WARN", f"the job in {LOCAL_CALLER} that calls operate.yml lacks issues: write")
    # a repository not hosting shipmill: its own operate.yml is the caller, whatever else calls it
    repo.write(str(OPERATE_CALLER), operate_caller_text())
    assert operate_check() == ("PASS", f"{OPERATE_CALLER} {rolls_back}")


def test_shipmills_own_pages_environment_and_operate_caller_pass_doctor(repo: Repo) -> None:
    """This repository's config and workflows, checked in a scratch repository so doctor asks
    no real remote"""
    for path in (SHIPMILL / ".github").rglob("*"):
        if path.is_file():
            repo.write(str(path.relative_to(SHIPMILL)), path.read_text(encoding="utf-8"))
    repo.write("changelog.d/README.md", (SHIPMILL / "changelog.d" / "README.md").read_text(encoding="utf-8"))
    checks = {c.name: (c.status, c.detail) for c in doctor(repo.root, repo.github)}
    assert checks["operate"] == (
        "PASS",
        f"{LOCAL_CALLER} runs shipmill operate with deployments, actions, issues: write; rolls back after 3 failed"
        " checks in a row and opens an incident labelled 'incident', which holds stable",
    )
    assert checks["environment"] == (
        "PASS",
        "deploy.yml (github-pages) runs on workflow_dispatch with 'tag' and 'environment' inputs; fails a run that"
        " isn't on the tag; starts operate-self.yml after the deploy",
    )
    pages = repo.policy.environments["github-pages"]
    assert (pages.lane, pages.workflow, pages.health) == (
        Lane.STABLE,
        "deploy.yml",
        "https://shipmill.dev/health.json",
    )
    assert repo.policy.operate.rollback_after == 3


def test_the_deploy_workflow_reports_the_tag_as_the_version_operate_checks() -> None:
    """health.json names the tag without its v, which operate's version rule accepts; the
    drill's fault names another version"""
    text = (SHIPMILL / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert 'version="${TAG#v}"' in text and 'version="0.0.0-simulated-failure"' in text
    assert '"$ENVIRONMENT" != "github-pages"' in text
    assert '"$GITHUB_REF" != "refs/tags/$TAG"' in text  # a run off the tag fails (#80)
    # operate starts in a job of its own, after the deploy job, so its failure can't fail the deployment (#84)
    operate_job = text[text.index("\n  operate:\n") :]
    assert "    needs: deploy\n" in operate_job and "      actions: write" in operate_job
    deployed = Version.parse("1.2.0")
    http = FakeHttp()
    http.answer("u", '{"version": "1.2.0"}')
    assert probe(http, "u", deployed).healthy
    http.answer("u", '{"version": "0.0.0-simulated-failure"}')
    assert not probe(http, "u", deployed).healthy


def test_operate_yml_runs_one_at_a_time_and_takes_the_callers_grant() -> None:
    text = (Path(__file__).parent.parent / ".github" / "workflows" / "operate.yml").read_text()
    assert re.search(r"^    concurrency:\n      group: shipmill-operate\n      cancel-in-progress: false$", text, re.M)
    assert not re.search(r"^\s*permissions:", text, re.MULTILINE)
    assert 'cron: "*/10 * * * *"' in operate_caller_text()


# -- rollback and incidents (#31) ------------------------------------------------------------

ROLLBACK = ("deploy.yml", "v1.0.0", "v1.0.0", {"environment": "production"})


@pytest.fixture
def failing(setup: tuple[Repo, FakeHttp]) -> tuple[Repo, FakeHttp]:
    """production got v1.1.0rc1 (it ran v1.0.0 before), and its health check answers 503"""
    repo, http = setup
    repo.github.deploy("production", "v1.1.0rc1", minutes(-2), S.IN_PROGRESS, S.SUCCESS)
    http.answer(PRODUCTION, "<h1>Service Unavailable</h1>\n  database  is down", status=503)
    return repo, http


def production_writes(repo: Repo) -> list[DeploymentState]:
    """The statuses written on production's v1.1.0rc1 deployment"""
    [bad] = [d for d in repo.github.envs["production"] if d.ref == "v1.1.0rc1"]
    return [state for deployment, state, _ in repo.github.status_writes if deployment == bad.id]


def fail_three_times(repo: Repo, http: FakeHttp) -> dict[str, Report]:
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    return run(repo, http, minutes(20))


def incident(repo: Repo) -> LabelledIssue:
    [found] = [i for n, i in repo.github.issues.items() if "incident" in repo.github.labels[n]]
    return found


def test_three_failed_checks_roll_back_to_the_last_good_tag_and_open_one_incident(
    failing: tuple[Repo, FakeHttp],
) -> None:
    repo, http = failing
    found = run(repo, http, minutes(0))
    assert "HTTP 503, failing for 0 min, 1 of 3 failed checks to roll back" in found["production"].health
    run(repo, http, minutes(10))
    assert repo.github.dispatched == [] and repo.github.issues == {}
    found = run(repo, http, minutes(20))
    # v1.0.0 ran here before: a rollback is the deploy exempt from deploying a tag at most once
    assert repo.github.dispatched == [ROLLBACK]
    issue = incident(repo)
    assert issue.title == "Incident: production fails its health checks on v1.1.0rc1"
    assert said(issue.body) == releases.mark("production", "rolled-back", tag="v1.1.0rc1", to="v1.0.0")
    assert "**production** failed 3 health checks in a row on **v1.1.0rc1**, since 2026-10-05 00:00 UTC" in issue.body
    assert f"- Health check: `{PRODUCTION}`" in issue.body
    assert "- Last check: HTTP 503" in issue.body
    assert "- Body: `<h1>Service Unavailable</h1> database is down`" in issue.body
    assert "started deploy.yml with v1.0.0: https://github.com/o/demo/actions/runs/1" in issue.body
    assert "the rc, stable lanes don't release" in issue.body
    assert found["production"].action.startswith(f"marked failure; opened incident #{issue.number}; rolled back")
    # three failure statuses count the checks; a fourth run writes none, opens and starts nothing
    found = run(repo, http, minutes(30))
    assert production_writes(repo) == [S.FAILURE, S.FAILURE, S.FAILURE]
    assert repo.github.dispatched == [ROLLBACK] and len(repo.github.issues) == 1
    assert f"incident #{issue.number} open (rolled-back)" in found["production"].action
    assert "3 of 3 failed checks" in found["production"].health


def test_the_incident_comments_once_when_the_rollback_is_healthy(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    fail_three_times(repo, http)
    number = incident(repo).number
    repo.github.deploy("production", "v1.0.0", minutes(25), S.IN_PROGRESS, S.SUCCESS)  # the rollback ran
    http.answer(PRODUCTION, '{"version": "1.0.0"}')
    found = run(repo, http, minutes(30))
    assert repo.github.comments[number] == ["production is healthy again on v1.0.0 (HTTP 200, version 1.0.0)."]
    assert "state=healthy" in incident(repo).body
    assert f"comment on incident #{number}: healthy again" in found["production"].action
    found = run(repo, http, minutes(200))
    assert len(repo.github.comments[number]) == 1
    # staging baked v1.1.0rc1 long ago, but it was deployed here already: no promotion again
    assert repo.github.dispatched == [ROLLBACK]
    assert "v1.1.0rc1 was deployed here already (failure)" in found["production"].action


def test_a_rollback_that_fails_too_comments_and_stops(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    fail_three_times(repo, http)
    number = incident(repo).number
    repo.github.deploy("production", "v1.0.0", minutes(25), S.IN_PROGRESS, S.SUCCESS)  # the rollback ran
    for at in (30, 40):
        assert "fails too" not in run(repo, http, minutes(at))["production"].action
    found = run(repo, http, minutes(50))
    [comment] = repo.github.comments[number]
    assert comment.startswith("v1.0.0, the rollback, fails its health checks too (HTTP 503)")
    assert "doesn't roll production back a second time" in comment
    assert "no second rollback" in found["production"].action
    assert "state=stopped" in incident(repo).body
    found = run(repo, http, minutes(60))
    assert repo.github.dispatched == [ROLLBACK] and len(repo.github.comments[number]) == 1
    assert len(repo.github.issues) == 1
    assert "waiting for a person" in found["production"].action


def test_an_open_incident_holds_the_blocker_lanes(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    fail_three_times(repo, http)
    issue = incident(repo)
    repo.merge(1, "Added", "Feature A")
    configure(repo)  # the merge reset the checkout to main

    def plan(lane: Lane) -> Decision:
        repo.git.fetch("+refs/heads/main:refs/remotes/origin/main")
        repo.git.run("checkout", "-q", "--detach", "origin/main")
        return Planner(repo.git, repo.files, repo.policy, repo.github, minutes(40)).plan(Event.MANUAL, lane)

    held = plan(Lane.RC)
    assert held.action == "skip"
    assert f"held, open 'incident' issues: #{issue.number} {issue.title}" in held.reason
    assert plan(Lane.DEV).action == "release"  # dev isn't in blocker_lanes
    repo.github.close_issue(issue.number, "Fixed by the hotfix")
    assert plan(Lane.RC).action == "release"


def test_the_hold_opens_the_incident_but_rolls_nothing_back(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    repo.github.holds = ["#7 Investigating"]
    found = fail_three_times(repo, http)
    assert repo.github.dispatched == []
    body = incident(repo).body
    assert "state=proposed" in body
    assert f"would roll back to v1.0.0, but held by {HOLD_LABEL} #7." in body
    assert f"Close the open `{HOLD_LABEL}` issues first; then approve the rollback:" in body
    assert "would roll back to v1.0.0, but held by" in found["production"].action
    with pytest.raises(ShipmillError, match=f"held by {HOLD_LABEL} #7; close it to approve a rollback"):
        approve_rollback(repo.policy, repo.github, "production", dry_run=False)
    assert repo.github.dispatched == []


def test_propose_has_the_incident_propose_and_approve_rolls_back_once(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    configure(repo, 'rollback = "propose"\n')
    fail_three_times(repo, http)
    assert repo.github.dispatched == []
    issue = incident(repo)
    assert "would roll back to v1.0.0, but rollback autonomy is propose." in issue.body
    assert "gh workflow run operate.yml -f approve-rollback=production -f dry-run=false" in issue.body
    assert approve_rollback(repo.policy, repo.github, "production", dry_run=True).startswith("would dispatch")
    assert repo.github.dispatched == []
    done = approve_rollback(repo.policy, repo.github, "production", dry_run=False)
    assert done == f"dispatched deploy.yml with v1.0.0 to production; rolled back for incident #{issue.number}"
    assert repo.github.dispatched == [ROLLBACK]
    assert "state=rolled-back" in incident(repo).body
    [comment] = repo.github.comments[issue.number]
    assert comment.startswith("Approved: rolled back, started `deploy.yml` with v1.0.0")
    with pytest.raises(ShipmillError, match="no open incident proposes a rollback of production"):
        approve_rollback(repo.policy, repo.github, "production", dry_run=False)
    run(repo, http, minutes(30))
    assert repo.github.dispatched == [ROLLBACK]


def test_observe_opens_the_incident_and_only_says_what_it_would_roll_back(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    configure(repo, 'rollback = "observe"\n')
    fail_three_times(repo, http)
    assert repo.github.dispatched == []
    body = incident(repo).body
    assert "state=failing" in body and "would roll back to v1.0.0, but rollback autonomy is observe." in body
    assert "approve-rollback" not in body


@dataclass
class RefusingIssues(FakeGitHub):
    """GitHub refusing the first issue shipmill opens, as for a job without issues: write"""

    refused: bool = False

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> int:
        if not self.refused:
            self.refused = True
            raise ShipmillError("gh issue create failed: HTTP 403")
        return super().create_issue(title, body, labels)


def test_a_queued_rollback_is_not_dispatched_again(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    refusing = RefusingIssues(envs=repo.github.envs, statuses=repo.github.statuses)
    repo.github = refusing
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    [failed] = whole_pass(repo, http, minutes(20)).failed
    assert failed.startswith("production: incident not opened: gh issue create failed: HTTP 403")
    assert "grant `issues: write`" in failed
    assert refusing.dispatched == [ROLLBACK] and refusing.issues == {}
    # the third check, and the mark that the rollback has no incident yet (#3814)
    assert production_writes(repo) == [S.FAILURE] * 4
    found = run(repo, http, minutes(30))  # the rollback's run is still queued
    assert refusing.dispatched == [ROLLBACK]
    assert "rollback to v1.0.0 started already (run 1, queued)" in found["production"].action
    assert "rollback to v1.0.0 started already (run 1, queued)" in incident(repo).body


def test_no_earlier_good_tag_opens_the_incident_without_a_rollback(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    http.answer(STAGING, "", status=500)
    found = fail_three_times(repo, http)
    assert repo.github.dispatched == []
    assert "no rollback: no earlier tag reached success here" in found["staging"].action
    assert said(incident(repo).body) == releases.mark("staging", tag="v1.1.0rc1")  # no to: no rollback


def test_a_closed_incident_is_not_opened_again(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    configure(repo, 'rollback = "observe"\n')
    fail_three_times(repo, http)
    number = incident(repo).number
    repo.github.close_issue(number, "Known; fixing it")
    found = run(repo, http, minutes(30))
    assert repo.github.issues == {}
    assert f"incident #{number} for v1.1.0rc1 was closed while it failed" in found["production"].action


def test_failing_again_after_the_incident_closed_opens_another(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    configure(repo, 'rollback = "observe"\n')
    fail_three_times(repo, http)
    first = incident(repo).number
    http.answer(PRODUCTION, "ok")
    run(repo, http, minutes(30))  # healthy again
    repo.github.now = minutes(35)
    repo.github.close_issue(first, "Resolved")
    http.answer(PRODUCTION, "", status=503)
    for at in (40, 50):
        run(repo, http, minutes(at))
    found = run(repo, http, minutes(60))
    # a stretch of failed checks begun after the close: the person closed the old one, not this
    second = incident(repo).number
    assert second != first and "state=failing" in incident(repo).body
    assert f"opened incident #{second}" in found["production"].action


def test_the_rollback_tag_failing_after_its_incident_closed_opens_another(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    fail_three_times(repo, http)
    first = incident(repo).number
    repo.github.deploy("production", "v1.0.0", minutes(25), S.IN_PROGRESS, S.SUCCESS)  # the rollback ran
    http.answer(PRODUCTION, '{"version": "1.0.0"}')
    run(repo, http, minutes(30))
    repo.github.now = minutes(35)
    repo.github.close_issue(first, "Resolved")
    http.answer(PRODUCTION, "", status=503)
    for at in (40, 50):
        run(repo, http, minutes(at))
    found = run(repo, http, minutes(60))
    issue = incident(repo)
    assert issue.number != first and said(issue.body) == releases.mark("production", tag="v1.0.0")
    assert f"opened incident #{issue.number}; no rollback" in found["production"].action
    assert repo.github.dispatched == [ROLLBACK]  # never back to v1.1.0rc1, whose checks failed


def test_a_dry_run_opens_no_incident(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    found = run(repo, http, minutes(20), dry_run=True)
    assert "would open an incident; would roll back: start deploy.yml with v1.0.0" in found["production"].action
    assert repo.github.issues == {} and repo.github.dispatched == []


def test_an_incident_shows_no_secret_of_the_health_url_and_caps_the_body() -> None:
    assert shown_url("https://user:pw@Example.com:8443/health?token=s3cret#x") == "https://example.com:8443/health"
    quoted = excerpt("`x`" + "a" * 1000)
    assert len(quoted) == 300 and quoted.startswith("'x'") and quoted.endswith("...")


def test_an_incident_quotes_no_token_of_the_health_body() -> None:
    body = (
        '{"error": "db down", "password": "hunter2", "api_key":"k-123", "Authorization": "Bearer abc.def"}'
        " dsn=postgres://app:s3cret@db:5432/x token=ghp_0123456789abcdefABCDEF0123456789abcd"
    )
    quoted = excerpt(body)
    for secret in ("hunter2", "k-123", "abc.def", "s3cret", "ghp_0123456789abcdefABCDEF0123456789abcd"):
        assert secret not in quoted
    assert '"error": "db down"' in quoted and "postgres://[redacted]@db:5432/x" in quoted
    assert excerpt("x " + "Zm9vYmFyYmF6cXV4MTIzNDU2Nzg5MGFiY2RlZg") == "x [redacted]"  # a long opaque run


def test_a_bearer_token_after_an_unquoted_authorization_header_is_redacted() -> None:
    """#2260: the header's scheme is no secret's value; the token after it is"""
    assert excerpt("curl -H Authorization: Bearer short-tok3n failed") == (
        "curl -H Authorization: Bearer [redacted] failed"
    )
    assert excerpt("auth=Basic dXNlcjpw done") == "auth=Basic [redacted] done"
    assert excerpt("token=bearer-ish ok") == "token=[redacted] ok"  # a value that only starts like one


def test_the_operate_section_is_read_strictly(repo: Repo) -> None:
    configure(repo)
    assert (repo.policy.operate.rollback_after, repo.policy.operate.incident_label) == (3, "incident")
    base = POLICY + ENVIRONMENTS
    repo.write(repo.policy_file, base + '\n[operate]\nrollback_after = 5\nincident_label = "sev"\n')
    assert (repo.policy.operate.rollback_after, repo.policy.incident_label) == (5, "sev")
    for bad, match in (
        ("rollback_after = 0", r"rollback_after must be in 1\.\.20"),
        ('incident_label = " "', "incident_label must not be empty"),
        ("rollback = 3", r"unknown keys \['rollback'\]"),
    ):
        repo.write(repo.policy_file, base + f"\n[operate]\n{bad}\n")
        with pytest.raises(ShipmillError, match=match):
            _ = repo.policy
    repo.write(repo.policy_file, base + "\n[operate]\nrollback_after = 0\n")
    assert {c.name: c.status for c in doctor(repo.root, repo.github)}["policy"] == "FAIL"


def test_cli_approve_rollback(failing: tuple[Repo, FakeHttp], tmp_path: Path) -> None:
    repo, http = failing
    configure(repo, 'rollback = "propose"\n')
    fail_three_times(repo, http)
    summary = tmp_path / "summary.md"
    argv = ["--repo", str(repo.root), "--approve-rollback", "production", "--step-summary", str(summary)]
    assert command(operate_command, *argv, environ={}, hub=repo.github, http=http).code == 0
    assert summary.read_text().startswith("dispatched deploy.yml with v1.0.0 to production")
    assert repo.github.dispatched == [ROLLBACK]


def test_a_deploy_proposal_is_labelled_and_approved_by_its_label(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    configure(repo, 'deploy.production = "propose"\n')
    run(repo, http, minutes(61))
    [number] = repo.github.issues
    assert repo.github.labels[number] == (PROPOSAL,)
    repo.github.create_issue("Bug", "something broke")
    repo.github.scan_limit = 1  # the proposal is past the page find_issue reads
    run(repo, http, minutes(71))
    assert list(repo.github.issues) == [number, number + 1]  # no duplicate
    assert approve(repo.policy, repo.github, "production", dry_run=False).endswith(f"closed #{number}")


def test_a_deployed_proposal_is_closed_when_found_by_its_label_past_the_scan(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    configure(repo, 'deploy.production = "propose"\n')
    run(repo, http, minutes(61))
    [number] = repo.github.issues
    repo.github.create_issue("Bug", "something broke")
    repo.github.scan_limit = 1
    repo.github.deploy("production", "v1.1.0rc1", minutes(62), S.IN_PROGRESS, S.SUCCESS)
    http.answer(PRODUCTION, '{"version": "v1.1.0rc1"}')
    assert run(repo, http, minutes(70))["production"].action.endswith(f"closed proposal #{number}: v1.1.0rc1 deployed")


# -- compare (spec 084) ----------------------------------------------------------------------

OLD = "https://v1-0-0rc1---staging.example.run.app"  # the previous release, still addressable
NEW = "https://staging.example.com/"
NEW_AT = NEW.rstrip("/")
ITEMS = "/api/items?limit=100"
PROBES = f"""
[environments.staging]
lane = "rc"
workflow = "deploy.yml"
health = "{STAGING}"

[[environments.staging.probes]]
name = "items"
path = "{ITEMS}"
ignore = ["/generated_at", "/items/*/updated_at"]

[[environments.staging.probes]]
name = "home"
path = "/"

[environments.production]
from = "staging"
workflow = "deploy.yml"
bake_minutes = 60
"""
SAME = f"{COMPARE_PREFIX} same answers as v1.0.0rc1 on 2 probes"


def differ(names: str) -> str:
    """The failure compare status an unexplained difference writes"""
    return f"{COMPARE_PREFIX} answers differ from v1.0.0rc1 on {names}"


def items(stamp: str, count: int = 2, request: str = "r1") -> str:
    found = [{"id": i, "updated_at": stamp} for i in range(count)]
    return json.dumps({"generated_at": stamp, "request_id": request, "items": found})


def located(repo: Repo, deployment: int, url: str) -> None:
    """The deploy job's `environment: url`, as GitHub Actions records it on the success status"""
    statuses = repo.github.statuses[deployment]
    statuses[-1] = replace(statuses[-1], environment_url=url)


def probes_asked(http: FakeHttp) -> list[str]:
    return [url for url, _ in http.asked if url != STAGING]


def compare_writes(repo: Repo) -> list[tuple[DeploymentState, str]]:
    return [(state, text) for _, state, text in repo.github.status_writes if text.startswith(COMPARE_PREFIX)]


@dataclass
class Probed:
    repo: Repo
    http: FakeHttp
    old: int  # the previous release's deployment
    new: int  # the current one's


@pytest.fixture
def probed(repo: Repo) -> Probed:
    """staging ran v1.0.0rc1 and runs v1.1.0rc1 since T0; both answer the probes alike, but
    for the time stamps the probe ignores"""
    repo.write(repo.policy_file, POLICY + PROBES)
    tag(repo, "v1.0.0rc1", T0 - dt.timedelta(days=3))
    tag(repo, "v1.1.0rc1", minutes(-5))
    old = repo.github.deploy("staging", "v1.0.0rc1", T0 - dt.timedelta(days=2), S.IN_PROGRESS, S.SUCCESS)
    new = repo.github.deploy("staging", "v1.1.0rc1", minutes(-1), S.IN_PROGRESS, S.SUCCESS)
    located(repo, old, OLD)
    located(repo, new, NEW)
    http = FakeHttp()
    http.answer(STAGING, '{"version": "1.1.0rc1"}')
    http.answer(OLD + ITEMS, items("2026-10-03T00:00:00Z"))
    http.answer(OLD + "/", "<h1>Home</h1>")
    http.answer(NEW_AT + ITEMS, items("2026-10-05T00:00:00Z"))
    http.answer(NEW_AT + "/", "<h1>Home</h1>")
    return Probed(repo, http, old, new)


def test_s084_1_an_environment_without_probes_sends_only_its_health_check(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    found = run(repo, http, minutes(10))
    assert sorted({url for url, _ in http.asked}) == [PRODUCTION, STAGING]
    assert not any("compare" in r.action for r in found.values())
    assert compare_writes(repo) == []


def test_s084_2_a_deployment_status_carries_its_environment_url(tmp_path: Path) -> None:
    statuses = [
        {"id": 1, "state": "in_progress", "created_at": "2026-10-05T00:00:00Z", "description": ""},
        {"id": 2, "state": "success", "created_at": "2026-10-05T00:01:00Z", "description": "", "environment_url": NEW},
        {"id": 3, "state": "success", "created_at": "2026-10-05T00:02:00Z", "description": SAME, "environment_url": ""},
    ]
    (tmp_path / "statuses.json").write_text(json.dumps(statuses), encoding="utf-8")
    script = tmp_path / "gh"
    script.write_text(f"#!/bin/sh\ncat {tmp_path / 'statuses.json'}\n", encoding="utf-8")
    script.chmod(0o755)
    found = operate_gh(tmp_path, script).deployment_statuses(1000)
    assert [s.environment_url for s in found] == ["", NEW, ""]
    assert address(found) == NEW  # the newest non-empty one
    assert address(found[:1]) is None


@pytest.mark.parametrize("which", ["new", "old"])
def test_s084_2_a_release_without_an_address_is_not_compared(probed: Probed, which: str) -> None:
    repo, http = probed.repo, probed.http
    located(repo, probed.new if which == "new" else probed.old, "")
    missing = "v1.1.0rc1" if which == "new" else "v1.0.0rc1"
    for at in (0, 10):  # the next run tries again
        found = run(repo, http, minutes(at))
        assert f"not compared: {missing} has no environment_url" in found["staging"].action
    assert probes_asked(http) == [] and compare_writes(repo) == [] and repo.github.issues == {}


def test_s084_2_a_previous_release_answering_no_probe_is_unreachable(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.answers[OLD + ITEMS] = Unreachable("connection refused")
    http.answers[OLD + "/"] = Unreachable("connection refused")
    found = run(repo, http, minutes(0))
    assert f"not compared: v1.0.0rc1 at {OLD} unreachable" in found["staging"].action
    assert compare_writes(repo) == [] and repo.github.issues == {}
    asked = len(probes_asked(http))
    run(repo, http, minutes(10))  # the next run tries again
    assert len(probes_asked(http)) == 2 * asked


def test_s084_3_each_probe_is_a_get_twice_to_the_previous_release_and_once_to_the_new(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    found = run(repo, http, minutes(0))
    assert "compared with v1.0.0rc1: same on 2 probes" in found["staging"].action
    assert probes_asked(http) == [OLD + ITEMS, OLD + ITEMS, NEW_AT + ITEMS, OLD + "/", OLD + "/", NEW_AT + "/"]
    # through the Http protocol, which sends no body and no credential: a URL, a timeout, a read cap
    assert {timeout for _, timeout in http.asked} == {10.0}
    assert {http.limits[url] for url in probes_asked(http)} == {PROBE_BODY_LIMIT} == {1024 * 1024}
    assert http.limits[STAGING] == BODY_LIMIT  # the health check reads as before


def test_s084_3_json_noise_of_the_previous_release_is_removed(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.turns[OLD + ITEMS] = [HttpResponse(200, items("2026-10-03T00:00:00Z", request="r1"), 0.1)]
    http.answer(OLD + ITEMS, items("2026-10-03T00:00:00Z", request="r2"))  # a request id: noise
    http.answer(NEW_AT + ITEMS, items("2026-10-05T00:00:00Z", request="r3"))
    found = run(repo, http, minutes(0))
    assert "same on 2 probes" in found["staging"].action
    assert compare_writes(repo) == [(S.SUCCESS, SAME)]


def test_s084_3_a_non_json_probe_whose_previous_answers_differ_is_unstable(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.turns[OLD + "/"] = [HttpResponse(200, "<h1>Home</h1><!-- 1 -->", 0.1)]
    found = run(repo, http, minutes(0))
    assert "compared with v1.0.0rc1: same on 1 probes (unstable: home)" in found["staging"].action
    assert compare_writes(repo) == [(S.SUCCESS, f"{COMPARE_PREFIX} same answers as v1.0.0rc1 on 1 probes")]


def test_no_steady_probe_writes_nothing_and_the_next_run_tries_again(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.turns[OLD + "/"] = [HttpResponse(200, "<h1>Home</h1><!-- 1 -->", 0.1)]
    http.turns[OLD + ITEMS] = [HttpResponse(500, "", 0.1)]  # the previous release's statuses differ
    found = run(repo, http, minutes(0))
    assert "not compared: no probe answered steadily on v1.0.0rc1 (unstable: items, home)" in found["staging"].action
    assert compare_writes(repo) == []
    assert "same on 2 probes" in run(repo, http, minutes(10))["staging"].action


def test_s084_3_non_json_answers_read_the_same_only_when_identical(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.answer(NEW_AT + "/", "<h1>Home </h1>")
    found = run(repo, http, minutes(0))
    assert "compared with v1.0.0rc1: differs on home" in found["staging"].action
    assert compare_writes(repo) == [(S.FAILURE, differ("home"))]


@pytest.mark.parametrize(
    ("answer", "differs"),
    [
        (items("2026-10-05T00:00:00Z", count=1), True),  # half the items
        (items("2026-10-05T00:00:00Z").replace('"id"', '"key"'), True),  # a field gone
        (items("2026-10-05T00:00:00Z", request="r9"), True),  # the previous release's two answers agreed on it
        ("not json", True),
        (items("2026-10-06T00:00:00Z"), False),  # differs only at the ignore pointers
    ],
)
def test_s084_3_json_answers_differ_beyond_the_ignore_pointers(probed: Probed, answer: str, differs: bool) -> None:
    repo, http = probed.repo, probed.http
    http.answer(NEW_AT + ITEMS, answer)
    found = run(repo, http, minutes(0))["staging"].action
    assert ("differs on items" in found) is differs
    assert compare_writes(repo) == ([(S.FAILURE, differ("items"))] if differs else [(S.SUCCESS, SAME)])


def test_s084_3_a_status_that_differs_is_a_difference(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.answer(NEW_AT + ITEMS, "", status=404)
    assert "differs on items" in run(repo, http, minutes(0))["staging"].action


def test_s084_4_a_difference_is_sent_again_and_counts_only_when_it_holds(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.turns[NEW_AT + ITEMS] = [HttpResponse(200, items("2026-10-05T00:00:00Z", count=1), 0.1)]  # once
    found = run(repo, http, minutes(0))
    assert "compared with v1.0.0rc1: same on 2 probes" in found["staging"].action
    assert probes_asked(http)[:5] == [OLD + ITEMS, OLD + ITEMS, NEW_AT + ITEMS, OLD + ITEMS, NEW_AT + ITEMS]
    assert compare_writes(repo) == [(S.SUCCESS, SAME)]


def test_s084_4_a_difference_that_holds_is_sent_three_times_to_the_previous_release(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.answer(NEW_AT + ITEMS, items("2026-10-05T00:00:00Z", count=1))
    found = run(repo, http, minutes(0))
    assert "compared with v1.0.0rc1: differs on items" in found["staging"].action
    assert compare_writes(repo) == [(S.FAILURE, differ("items"))]
    assert probes_asked(http).count(OLD + ITEMS) == 3


def test_s084_4_no_answer_from_the_new_release_is_a_difference(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.answers[NEW_AT + "/"] = Unreachable("timed out")
    found = run(repo, http, minutes(0))
    assert "compared with v1.0.0rc1: differs on home" in found["staging"].action


def test_s084_4_no_answer_from_the_previous_release_leaves_a_probe_unchecked(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.answers[OLD + "/"] = Unreachable("timed out")
    found = run(repo, http, minutes(0))
    assert "compared with v1.0.0rc1: same on 1 probes (unchecked: home)" in found["staging"].action


def test_s084_5_same_answers_write_one_success_status_and_are_not_compared_again(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    found = run(repo, http, minutes(0))
    assert "; compared with v1.0.0rc1: same on 2 probes, marked success;" in found["staging"].action
    assert compare_writes(repo) == [(S.SUCCESS, SAME)]
    assert [d for d, _, text in repo.github.status_writes if text == SAME] == [probed.new]
    asked = len(probes_asked(http))
    for at in (10, 20):
        found = run(repo, http, minutes(at))
        assert "compare" not in found["staging"].action
    assert len(probes_asked(http)) == asked and len(compare_writes(repo)) == 1


def test_a_compare_status_is_not_a_health_status(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    run(repo, http, minutes(0))  # baking for production: in_progress, then the compare's success
    run(repo, http, minutes(10))
    staging = [(s, t) for d, s, t in repo.github.status_writes if d == probed.new]
    assert staging == [(S.IN_PROGRESS, f"{STATUS_PREFIX}: baking for 60 min"), (S.SUCCESS, SAME)]  # no second
    http.answer(STAGING, "", status=500)
    assert "1 of 3 failed checks" in run(repo, http, minutes(20))["staging"].health
    assert "2 of 3 failed checks" in run(repo, http, minutes(30))["staging"].health
    http.answer(STAGING, '{"version": "1.1.0rc1"}')
    found = run(repo, http, minutes(40))  # the bake restarts at the recovery, not at the compare
    assert "baking 0 of 60 min" in found["staging"].health


def test_a_dry_run_compares_and_writes_nothing(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    found = run(repo, http, minutes(0), dry_run=True)
    assert "compared with v1.0.0rc1: same on 2 probes, would mark success" in found["staging"].action
    assert repo.github.status_writes == []


def test_s084_11_a_rollback_is_not_compared_with_the_release_it_replaced(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    back = repo.github.deploy("staging", "v1.0.0rc1", minutes(5), S.IN_PROGRESS, S.SUCCESS)
    located(repo, back, OLD)
    http.answer(STAGING, '{"version": "1.0.0rc1"}')
    found = run(repo, http, minutes(10))
    assert "compare" not in found["staging"].action
    assert probes_asked(http) == [] and compare_writes(repo) == []


def test_s084_11_a_deployment_compared_already_is_not_compared_again(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    repo.github.statuses[probed.new].append(
        DeploymentStatus(99, S.SUCCESS, minutes(0), f"{COMPARE_PREFIX} answers differ from v1.0.0rc1 on items")
    )
    run(repo, http, minutes(10))
    assert probes_asked(http) == [] and compare_writes(repo) == []


def test_s084_11_a_failed_health_check_this_run_sends_no_probe(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.answer(STAGING, "", status=503)
    found = run(repo, http, minutes(0))
    assert found["staging"].health.startswith("unhealthy: HTTP 503")
    assert probes_asked(http) == [] and compare_writes(repo) == []


def test_without_health_a_deployment_is_compared_on_its_success(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    repo.write(repo.policy_file, repo.read(repo.policy_file).replace(f'health = "{STAGING}"\n', ""))
    found = run(repo, http, minutes(0))
    assert STAGING not in [url for url, _ in http.asked]
    assert "same on 2 probes" in found["staging"].action


def test_s084_3_an_answer_json_cannot_hold_is_compared_as_text(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    huge = "1" * 5000  # past Python's limit on an integer's digits: json.loads raises ValueError
    http.answer(OLD + "/", huge)
    http.answer(NEW_AT + "/", huge)
    assert "same on 2 probes" in run(repo, http, minutes(0))["staging"].action


# -- a difference: explained, or an incident and a rollback (#1436) ---------------------------

ROLLBACK_STAGING = ("deploy.yml", "v1.0.0rc1", "v1.0.0rc1", {"environment": "staging"})
HALF = items("2026-10-05T00:00:00Z", count=1)  # half the items the previous release answers


def land(repo: Repo) -> None:
    """Between v1.0.0rc1 and v1.1.0rc1 on main: a squash (#7), a merge commit (#8) whose
    branch holds a squash subject (#9) off the first-parent line, and a commit naming none"""
    repo.git.run("commit", "-q", "--allow-empty", "-m", "Halve the page (#7)")
    repo.git.run("checkout", "-q", "-b", "side")
    repo.git.run("commit", "-q", "--allow-empty", "-m", "Side work (#9)")
    repo.git.run("checkout", "-q", "main")
    repo.git.run("merge", "-q", "--no-ff", "side", "-m", "Merge pull request #8 from o/side")
    repo.git.run("commit", "-q", "--allow-empty", "-m", "Tidy up")
    repo.git.run("tag", "-f", "-a", "v1.1.0rc1", "-m", "v1.1.0rc1")


def rollback_autonomy(repo: Repo, level: str) -> None:
    repo.write(repo.policy_file, POLICY + PROBES + f'\n[autonomy]\nrollback = "{level}"\n')


def test_s084_6_a_difference_a_pull_request_names_is_explained(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    land(repo)
    repo.github.bodies = {7: "Halves the page.\r\n\r\nChanges answers: items\r\n", 8: "Refactor"}
    http.answer(NEW_AT + ITEMS, HALF)
    found = run(repo, http, minutes(0))
    explained = f"{COMPARE_PREFIX} differs from v1.0.0rc1 on items, explained by #7"
    assert compare_writes(repo) == [(S.SUCCESS, explained)]
    assert "compared with v1.0.0rc1: differs on items, explained by #7, marked success" in found["staging"].action
    # the first-parent subjects, newest first: #9 is off that line, so its body is never read
    assert repo.github.body_reads == [8, 7]
    assert repo.github.issues == {} and repo.github.dispatched == []


def test_s084_6_bodies_are_read_only_when_a_difference_holds(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    land(repo)
    assert "same on 2 probes" in run(repo, http, minutes(0))["staging"].action
    assert repo.github.body_reads == []


def test_s084_6_a_failed_read_of_a_body_leaves_the_environment_unread_and_unpromoted(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    land(repo)
    repo.github.bodies = {7: "Changes answers: items"}  # #8, read first, is not found
    http.answer(NEW_AT + ITEMS, HALF)
    done = whole_pass(repo, http, minutes(61))
    assert done.failed == ("staging: not read: gh api -X GET repos/o/demo/issues/8 failed: Not Found (HTTP 404)",)
    # not even staging's health status, and no promotion of a tag whose difference nobody read
    assert repo.github.status_writes == [] and repo.github.issues == {} and repo.github.dispatched == []


def test_s084_6_a_difference_on_a_probe_no_body_names_is_unexplained(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    land(repo)
    repo.github.bodies = {7: "Changes answers: home", 8: "Changes answers: items-v2"}
    http.answer(NEW_AT + ITEMS, HALF)
    run(repo, http, minutes(0))
    assert compare_writes(repo) == [(S.FAILURE, differ("items"))]


def test_s084_6_a_pull_requests_body_is_read_through_the_issues_endpoint(tmp_path: Path) -> None:
    script = tmp_path / "gh"
    log = tmp_path / "args"
    answer = tmp_path / "answer.json"
    script.write_text(f'#!/bin/sh\n{SH_DROP}echo "$@" > {log}\ncat {answer}\n', encoding="utf-8")
    script.chmod(0o755)
    gh = operate_gh(tmp_path, script)
    answer.write_text(json.dumps({"number": 7, "body": "Changes answers: items", "pull_request": {}}), encoding="utf-8")
    assert gh.pull_body(7) == "Changes answers: items"
    assert log.read_text(encoding="utf-8").split() == ["api", "repos/{owner}/{repo}/issues/7"]
    answer.write_text(json.dumps({"number": 7, "body": None, "pull_request": {}}), encoding="utf-8")
    assert gh.pull_body(7) == ""
    # a subject's number that names an issue, which anyone may file, names no pull request
    answer.write_text(json.dumps({"number": 7, "body": "Changes answers: items"}), encoding="utf-8")
    assert gh.pull_body(7) == ""


def test_pull_numbers_read_squash_and_merge_subjects() -> None:
    subjects = ["Fix it (#12)", "Merge pull request #13 from o/b", "Fix it again (#12)", "Tidy (#x)", "Release 1.0"]
    assert pull_numbers(subjects) == [12, 13]
    assert changes_answers("Changes answers: items, `orders` ,\n  Changes answers: home\nchanges answers: x") == {
        "items",
        "orders",
        "home",
    }


def test_s084_7_an_unexplained_difference_writes_one_failure_outside_health_and_promotion(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    rollback_autonomy(repo, "observe")
    http.answer(NEW_AT + ITEMS, HALF)
    found = run(repo, http, minutes(0))
    assert "compared with v1.0.0rc1: differs on items, marked failure; opened incident" in found["staging"].action
    assert compare_writes(repo) == [(S.FAILURE, differ("items"))]
    # a health status, not the compare's, counts the bake: still from the success at T0
    assert run(repo, http, minutes(10))["staging"].health.endswith("baking 10 of 60 min")
    assert len(compare_writes(repo)) == 1  # compared once
    found = run(repo, http, minutes(61))
    assert "staging answers differently on v1.1.0rc1" in found["production"].action
    http.answer(STAGING, "", status=500)
    assert "1 of 3 failed checks" in run(repo, http, minutes(70))["staging"].health
    assert repo.github.dispatched == []


def test_s084_7_a_deployment_that_answers_differently_is_no_rollback_target(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    rollback_autonomy(repo, "observe")
    http.answer(NEW_AT + ITEMS, HALF)
    run(repo, http, minutes(0))
    repo.github.deploy("staging", "v1.2.0rc1", minutes(5), S.IN_PROGRESS, S.SUCCESS)
    http.answer(STAGING, "", status=503)
    for at in (10, 20, 30):
        found = run(repo, http, minutes(at))
    rolls = [i.body for i in repo.github.issues.values() if "tag=v1.2.0rc1" in i.body]
    assert len(rolls) == 1 and "tag=v1.2.0rc1 to=v1.0.0rc1 state=failing -->" in rolls[0]
    assert "would roll back to v1.0.0rc1" in found["staging"].action


def test_s084_7_a_promotion_from_a_source_with_only_same_answers_goes_ahead(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    run(repo, http, minutes(0))
    assert compare_writes(repo) == [(S.SUCCESS, SAME)]
    run(repo, http, minutes(61))
    assert ("deploy.yml", "v1.1.0rc1", "v1.1.0rc1", {"environment": "production"}) in repo.github.dispatched


def test_s084_8_an_unexplained_difference_opens_the_incident_at_once_quoting_no_value(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    secret = {"owner": "alice-Distinctive-7731", "items": [{"id": i, "name": "Widget-Secret-9137"} for i in range(3)]}
    changed = {"owner": "bob-Distinctive-4410", "items": [{"id": 0, "name": "Widget-Secret-9137"}]}
    http.answer(OLD + ITEMS, json.dumps(secret))
    http.answer(NEW_AT + ITEMS, json.dumps(changed))
    http.answer(OLD + "/", json.dumps({f"a{i:02}": "old-value-5521" for i in range(12)}))
    http.answer(NEW_AT + "/", json.dumps({f"a{i:02}": "new-value-6632" for i in range(12)}))
    found = run(repo, http, minutes(0))  # its first check: no failed check counted at all
    issue = incident(repo)
    assert issue.title == "Incident: staging answers differently on v1.1.0rc1 than v1.0.0rc1"
    pair = releases.mark("staging", "rolled-back", tag="v1.1.0rc1", to="v1.0.0rc1", cause="compare").pair()
    assert issue.body.startswith(pair + "\n")
    assert (
        "- `items` (`/api/items`): HTTP 200 on v1.0.0rc1, HTTP 200 on v1.1.0rc1; differs at `/items`: 3 vs 1 items,"
        " `/owner`\n" in issue.body
    )
    home = [text for text in issue.body.splitlines() if text.startswith("- `home`")]
    assert home == [
        "- `home` (`/`): HTTP 200 on v1.0.0rc1, HTTP 200 on v1.1.0rc1; differs at "
        + ", ".join(f"`/a{i:02}`" for i in range(10))
        + ", and 2 more"
    ]
    for value in ("Distinctive", "Widget-Secret", "old-value", "new-value", "limit=100", OLD, NEW_AT):
        assert value not in issue.body
    assert f"opened incident #{issue.number}; rolled back" in found["staging"].action
    assert compare_writes(repo) == [(S.FAILURE, differ("items, home"))]


def test_s084_8_the_incident_names_both_statuses(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.answer(NEW_AT + ITEMS, "Not Found: item-store-secret", status=404)
    http.answers[NEW_AT + "/"] = Unreachable("connection refused")
    run(repo, http, minutes(0))
    body = incident(repo).body
    assert "- `items` (`/api/items`): HTTP 200 on v1.0.0rc1, HTTP 404 on v1.1.0rc1\n" in body
    assert "- `home` (`/`): HTTP 200 on v1.0.0rc1, no HTTP answer on v1.1.0rc1\n" in body
    assert "item-store-secret" not in body and "connection refused" not in body


def test_s084_8_an_incident_pair_without_a_cause_is_a_health_incident() -> None:
    old = releases.incident("production", "rolled-back", tag="v1.1.0rc1", to="v1.0.0", text="body")
    found = Incident.read(LabelledIssue(5, "Incident: production fails its health checks on v1.1.0rc1", old))
    assert found is not None and found.cause is Cause.HEALTH and found.state is IncidentState.ROLLED_BACK
    healthy = releases.incident("production", "healthy", tag="v1.1.0rc1", to="v1.0.0", text="body")
    assert found.moved(IncidentState.HEALTHY, found.to) == healthy  # still no cause, the rest kept
    compared = releases.incident("production", "rolled-back", tag="v1.1.0rc1", to="v1.0.0", cause="compare")
    compare = Incident.read(LabelledIssue(6, "t", compared))
    assert compare is not None and compare.cause is Cause.COMPARE and compare.to == Version(1, 0, 0)
    # a cause the registry doesn't list is a malformed pair (MARKER_MALFORMED), which holds no incident
    drift = compared.replace("cause=compare -->", "cause=drift -->").replace("cause compare.", "cause drift.")
    assert Incident.read(LabelledIssue(7, "t", drift)) is None


@pytest.mark.parametrize("level", ["act", "propose", "hold", "observe"])
def test_s084_9_the_compare_rollback_follows_the_rollback_autonomy(probed: Probed, level: str) -> None:
    repo, http = probed.repo, probed.http
    rollback_autonomy(repo, "act" if level == "hold" else level)
    if level == "hold":
        repo.github.holds = ["#7 Investigating"]
    http.answer(NEW_AT + ITEMS, HALF)
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    body = incident(repo).body
    if level == "act":
        assert repo.github.dispatched == [ROLLBACK_STAGING]
        assert "state=rolled-back cause=compare" in body
        return
    assert repo.github.dispatched == []
    if level == "observe":
        assert "state=failing cause=compare" in body and "but rollback autonomy is observe." in body
        with pytest.raises(ShipmillError, match="no open incident proposes a rollback of staging"):
            approve_rollback(repo.policy, repo.github, "staging", dry_run=False)
        return
    assert "state=proposed cause=compare" in body
    assert "gh workflow run operate.yml -f approve-rollback=staging -f dry-run=false" in body
    repo.github.holds = []
    approve_rollback(repo.policy, repo.github, "staging", dry_run=False)
    assert repo.github.dispatched == [ROLLBACK_STAGING]
    with pytest.raises(ShipmillError, match="no open incident proposes a rollback of staging"):
        approve_rollback(repo.policy, repo.github, "staging", dry_run=False)


def test_s084_9_a_compare_failure_comments_on_the_tags_open_incident(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    healthy = releases.incident("staging", "healthy", tag="v1.1.0rc1", to="v1.0.0rc1", text="Checks failed.")
    number = repo.github.create_issue("Incident: staging fails its health checks on v1.1.0rc1", healthy, ("incident",))
    http.answer(NEW_AT + ITEMS, HALF)
    found = run(repo, http, minutes(0))
    assert list(repo.github.issues) == [number]
    [comment] = repo.github.comments[number]
    assert comment.startswith("staging answers differently on v1.1.0rc1 than v1.0.0rc1.\n\n- `items` (`/api/items`)")
    assert "state=rolled-back cause=compare -->" in incident(repo).body
    assert repo.github.dispatched == [ROLLBACK_STAGING]
    assert f"comment on incident #{number}: answers differently; rolled back" in found["staging"].action


def test_s084_10_a_compare_incident_stays_open_on_the_bad_tag_and_heals_on_another(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.answer(NEW_AT + ITEMS, HALF)
    run(repo, http, minutes(0))
    number = incident(repo).number
    for at in (10, 20):  # the bad tag still runs and passes its health check
        assert "healthy again" not in run(repo, http, minutes(at))["staging"].action
    assert number not in repo.github.comments and "state=rolled-back cause=compare" in incident(repo).body
    back = repo.github.deploy("staging", "v1.0.0rc1", minutes(25), S.IN_PROGRESS, S.SUCCESS)  # the rollback ran
    located(repo, back, OLD)
    http.answer(STAGING, '{"version": "1.0.0rc1"}')
    asked = len(probes_asked(http))
    found = run(repo, http, minutes(30))
    assert repo.github.comments[number] == ["staging is healthy again on v1.0.0rc1 (HTTP 200, version 1.0.0rc1)."]
    assert "state=healthy cause=compare" in incident(repo).body
    assert f"comment on incident #{number}: healthy again" in found["staging"].action
    assert len(probes_asked(http)) == asked  # the rollback is not compared with the release it replaced
    run(repo, http, minutes(40))
    assert len(repo.github.comments[number]) == 1


def test_s084_10_without_health_a_compare_incident_heals_once_another_tag_succeeds(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    repo.write(repo.policy_file, repo.read(repo.policy_file).replace(f'health = "{STAGING}"\n', ""))
    http.answer(NEW_AT + ITEMS, HALF)
    run(repo, http, minutes(0))
    issue = incident(repo)
    number = issue.number
    assert "state=rolled-back cause=compare" in issue.body
    assert "runs a tag other than v1.1.0rc1 whose deployment reaches success" in issue.body
    assert "healthy again" not in run(repo, http, minutes(10))["staging"].action  # the bad tag still runs
    repo.github.deploy("staging", "v1.0.0rc1", minutes(15), S.IN_PROGRESS)  # the rollback, not yet done
    assert "healthy again" not in run(repo, http, minutes(20))["staging"].action
    assert number not in repo.github.comments and "state=rolled-back cause=compare" in incident(repo).body
    back = repo.github.deploy("staging", "v1.0.0rc1", minutes(25), S.IN_PROGRESS, S.SUCCESS)
    located(repo, back, OLD)
    dry = run(repo, http, minutes(30), dry_run=True)
    assert f"would comment on incident #{number}: healthy again" in dry["staging"].action
    assert number not in repo.github.comments
    found = run(repo, http, minutes(30))
    assert repo.github.comments[number] == [
        "staging is healthy again on v1.0.0rc1 (its deployment reached success; staging has no health check)."
    ]
    assert "state=healthy cause=compare" in incident(repo).body
    assert f"comment on incident #{number}: healthy again" in found["staging"].action
    assert STAGING not in [url for url, _ in http.asked]
    run(repo, http, minutes(40))
    assert len(repo.github.comments[number]) == 1
    assert len(repo.github.issues) == 1  # no health incident opens without a health check


def test_a_dry_run_of_a_difference_writes_nothing(probed: Probed) -> None:
    repo, http = probed.repo, probed.http
    http.answer(NEW_AT + ITEMS, HALF)
    found = run(repo, http, minutes(0), dry_run=True)
    assert (
        "differs on items, would mark failure; would open an incident; would roll back: start deploy.yml with v1.0.0rc1"
        in found["staging"].action
    )
    assert repo.github.status_writes == [] and repo.github.issues == {} and repo.github.dispatched == []


def written(repo: Repo) -> tuple[object, ...]:
    """Every write the fake records: statuses, issues, comments, edits, labels, closes, dispatches"""
    gh = repo.github
    return (
        list(gh.status_writes),
        dict(gh.issues),
        {n: list(c) for n, c in gh.comments.items()},
        gh.edits,
        dict(gh.labels),
        dict(gh.closed),
        list(gh.dispatched),
    )


@pytest.mark.parametrize(
    ("case", "action"),
    [
        ("same", "compared with v1.0.0rc1: same on 2 probes, would mark success"),
        ("explained", "compared with v1.0.0rc1: differs on items, explained by #7, would mark success"),
        (
            "act",
            "compared with v1.0.0rc1: differs on items, would mark failure; would open an incident;"
            " would roll back: start deploy.yml with v1.0.0rc1",
        ),
        (
            "propose",
            "differs on items, would mark failure; would open an incident;"
            " would roll back to v1.0.0rc1, but rollback autonomy is propose",
        ),
        (
            "hold",
            "differs on items, would mark failure; would open an incident;"
            " would roll back to v1.0.0rc1, but held by shipmill-hold #7",
        ),
        (
            "observe",
            "differs on items, would mark failure; would open an incident;"
            " would roll back to v1.0.0rc1, but rollback autonomy is observe",
        ),
        (
            "open",
            "differs on items, would mark failure; would comment on incident #100: answers differently;"
            " would roll back: start deploy.yml with v1.0.0rc1",
        ),
    ],
)
def test_s084_12_a_dry_run_reports_the_outcome_it_would_write_and_writes_nothing(
    probed: Probed, case: str, action: str
) -> None:
    repo, http = probed.repo, probed.http
    if case in ("propose", "observe"):
        rollback_autonomy(repo, case)
    if case == "hold":
        repo.github.holds = ["#7 Investigating"]
    if case == "explained":
        land(repo)
        repo.github.bodies = {7: "Changes answers: items", 8: "Refactor"}
    if case == "open":  # the tag's incident, healthy again: a compare failure comments on it
        healthy = releases.incident("staging", "healthy", tag="v1.1.0rc1", to="v1.0.0rc1", text="Checks failed.")
        repo.github.create_issue("Incident: staging fails its health checks on v1.1.0rc1", healthy, ("incident",))
    if case != "same":
        http.answer(NEW_AT + ITEMS, HALF)
    before = written(repo)
    found = run(repo, http, minutes(0), dry_run=True)
    assert action in found["staging"].action
    assert written(repo) == before  # no status, issue, comment, label, close, or workflow run
    assert OLD + ITEMS in probes_asked(http)  # the probes are sent: reads are allowed
    assert repo.github.body_reads == ([8, 7] if case == "explained" else [])
    # the next run, for real, still compares: a dry run marked nothing
    assert "compared with v1.0.0rc1" in run(repo, http, minutes(1))["staging"].action


def test_s084_12_the_summary_names_the_compare_outcome_and_the_unstable_and_unchecked_probes(
    probed: Probed,
) -> None:
    repo, http = probed.repo, probed.http
    http.turns[OLD + "/"] = [HttpResponse(200, "<h1>Home</h1><!-- 1 -->", 0.1)]  # home: unstable
    http.answer(NEW_AT + ITEMS, HALF)
    repo.github.now = minutes(0)
    shown = summary(operate(repo.policy, repo.git, repo.github, http, minutes(0), True).reports, True)
    assert shown.startswith("### shipmill operate (dry run)\n")
    [row] = [line for line in shown.splitlines() if line.startswith("| staging |")]
    assert "compared with v1.0.0rc1: differs on items (unstable: home), would mark failure" in row
    for value in ("Home", "updated_at", "2026-10-05"):  # no answer's value in the summary
        assert value not in shown
    http.answers[OLD + "/"] = Unreachable("timed out")  # home: unchecked
    http.answer(NEW_AT + ITEMS, items("2026-10-05T00:00:00Z"))
    shown = summary(operate(repo.policy, repo.git, repo.github, http, minutes(0), True).reports, True)
    assert "compared with v1.0.0rc1: same on 1 probes (unchecked: home), would mark success" in shown
    assert repo.github.status_writes == [] and repo.github.issues == {}


# -- an environment with probes and no health URL (#1453) ------------------------------------

PROBES_ONLY = """
[environments.staging]
lane = "rc"
workflow = "deploy.yml"

[[environments.staging.probes]]
name = "home"
path = "/"
"""
UNWATCHED = '\n[environments.staging]\nlane = "rc"\nworkflow = "deploy.yml"\n'  # neither health nor probes


def test_a_compare_incident_holds_the_blocker_lanes_without_a_health_url(repo: Repo) -> None:
    """#1453: an environment with probes and no health URL opens compare incidents, so the
    planner reads the incident label there as it does with a health URL; with neither, an
    issue labelled incident holds nothing, as before (D-63)"""
    repo.merge(1, "Added", "Feature A")
    body = releases.incident("staging", "rolled-back", tag="v1.1.0rc1", to="v1.0.0rc1", cause="compare", text="body")
    title = "Incident: staging answers differently on v1.1.0rc1 than v1.0.0rc1"
    number = repo.github.create_issue(title, body, ("incident",))

    def plan(environments: str, lane: Lane) -> Decision:
        repo.write(repo.policy_file, POLICY + environments)
        repo.git.fetch("+refs/heads/main:refs/remotes/origin/main")
        repo.git.run("checkout", "-q", "--detach", "origin/main")
        return Planner(repo.git, repo.files, repo.policy, repo.github, minutes(40)).plan(Event.MANUAL, lane)

    held = plan(PROBES_ONLY, Lane.RC)
    assert held.action == "skip"
    assert f"held, open 'incident' issues: #{number} {title}" in held.reason
    assert plan(PROBES_ONLY, Lane.DEV).action == "release"  # dev isn't in blocker_lanes
    repo.github.labels_read.clear()
    assert plan(UNWATCHED, Lane.RC).action == "release"  # no health, no probes: the label isn't read
    assert "incident" not in repo.github.labels_read
    repo.github.close_issue(number, "Fixed by the hotfix")
    assert plan(PROBES_ONLY, Lane.RC).action == "release"


def test_doctor_asks_for_issues_write_for_an_environment_with_probes_and_no_health_url(repo: Repo) -> None:
    """#1453: operate compares the probes and opens a compare incident, so doctor wants the
    operate caller with issues: write once an environment declares probes (D-9); with neither
    health nor probes nor from, no operate row, as before"""

    def operate_check() -> tuple[str, str] | None:
        found = {c.name: (c.status, c.detail) for c in doctor(repo.root, repo.github)}
        return found.get("operate")

    repo.write(repo.policy_file, POLICY + UNWATCHED)
    assert operate_check() is None
    repo.write(repo.policy_file, POLICY + PROBES_ONLY)
    status, detail = operate_check() or ("", "")
    assert status == "WARN" and detail.startswith("staging uses from, health, or probes, but no ")
    init_operate(repo.root, force=False)
    assert operate_check() == (
        "PASS",
        f"{OPERATE_CALLER} runs shipmill operate with deployments, actions, issues: write; rolls back and opens an"
        " incident labelled 'incident' when an environment answers differently than the previous release,"
        " which holds rc, stable",
    )
    repo.write(str(OPERATE_CALLER), operate_caller_text().replace("      issues: write", "      issues: read"))
    assert operate_check() == ("WARN", f"the job in {OPERATE_CALLER} that calls operate.yml lacks issues: write")


# -- every dispatch as the App (#2276, D-141) ------------------------------------------------


def the_app(repo: Repo) -> FakeGitHub:
    """The App's client, as operate.yml's SHIPMILL_DISPATCH_TOKEN makes it: a run it starts is
    one the workflow token's client lists, as GitHub shows every run of the repository"""
    return FakeGitHub(runs=repo.github.runs)


def run_as(repo: Repo, http: FakeHttp, at: dt.datetime, app: FakeGitHub | None) -> dict[str, Report]:
    """One operate run, with the App's dispatcher when given"""
    repo.github.now = at
    if app is not None:
        app.now = at
    reports = operate(repo.policy, repo.git, repo.github, http, at, False, dispatcher=app).reports
    return {r.environment: r for r in reports}


def started(repo: Repo, app: FakeGitHub | None) -> tuple[list[object], list[object]]:
    """The dispatches the App made, then those the workflow token made"""
    return list(app.dispatched if app is not None else []), list(repo.github.dispatched)


def expected(app: FakeGitHub | None, *dispatches: object) -> tuple[list[object], list[object]]:
    """With the App every dispatch is its own and none the workflow token's; without it, the
    workflow token's, as before"""
    return (list(dispatches), []) if app is not None else ([], list(dispatches))


@pytest.mark.parametrize("as_app", [True, False])
def test_a_promotion_after_the_bake_is_dispatched_with_the_apps_token_when_given(
    setup: tuple[Repo, FakeHttp], as_app: bool
) -> None:
    repo, http = setup
    app = the_app(repo) if as_app else None
    found = run_as(repo, http, minutes(61), app)
    assert started(repo, app) == expected(app, TO_PRODUCTION)
    assert "dispatch deploy.yml with v1.1.0rc1" in found["production"].action
    # the run the App started counts as started: the next run doesn't dispatch it again
    found = run_as(repo, http, minutes(71), app)
    assert started(repo, app) == expected(app, TO_PRODUCTION)
    assert "deploy.yml already ran with v1.1.0rc1 (queued, run 1)" in found["production"].action


@pytest.mark.parametrize("as_app", [True, False])
def test_a_missed_lane_deploy_is_dispatched_with_the_apps_token_when_given(
    setup: tuple[Repo, FakeHttp], as_app: bool
) -> None:
    repo, http = setup
    app = the_app(repo) if as_app else None
    tag(repo, "v1.1.0rc2", minutes(100))
    found = run_as(repo, http, minutes(131), app)
    rc2 = ("deploy.yml", "v1.1.0rc2", "v1.1.0rc2", {"environment": "staging"})
    # the catch-up to staging, and production's promotion of the rc1 staging baked meanwhile
    assert started(repo, app) == expected(app, rc2, TO_PRODUCTION)
    assert "the newest rc release, which its deploy missed" in found["staging"].action


@pytest.mark.parametrize("as_app", [True, False])
def test_a_health_rollback_is_dispatched_with_the_apps_token_when_given(
    failing: tuple[Repo, FakeHttp], as_app: bool
) -> None:
    repo, http = failing
    app = the_app(repo) if as_app else None
    for at in (0, 10, 20):
        run_as(repo, http, minutes(at), app)
    assert started(repo, app) == expected(app, ROLLBACK)
    # the incident stays the workflow token's, and names the run the App started
    issue = incident(repo)
    assert "started deploy.yml with v1.0.0: https://github.com/o/demo/actions/runs/1" in issue.body
    if app is not None:  # the statuses and the incident stay the workflow token's
        assert app.issues == {} and app.comments == {} and app.status_writes == []
        assert repo.github.status_writes != []
    run_as(repo, http, minutes(30), app)
    assert started(repo, app) == expected(app, ROLLBACK)  # started once


@pytest.mark.parametrize("as_app", [True, False])
def test_a_compare_rollback_is_dispatched_with_the_apps_token_when_given(probed: Probed, as_app: bool) -> None:
    repo, http = probed.repo, probed.http
    rollback_autonomy(repo, "act")
    app = the_app(repo) if as_app else None
    http.answer(NEW_AT + ITEMS, HALF)
    run_as(repo, http, minutes(0), app)
    run_as(repo, http, minutes(10), app)
    assert started(repo, app) == expected(app, ROLLBACK_STAGING)
    assert "state=rolled-back cause=compare" in incident(repo).body
    if app is not None:
        assert app.issues == {}


@pytest.mark.parametrize("as_app", [True, False])
def test_approve_dispatches_with_the_apps_token_when_given(setup: tuple[Repo, FakeHttp], as_app: bool) -> None:
    repo, http = setup
    configure(repo, 'deploy.production = "propose"\n')
    run(repo, http, minutes(61))
    [number] = repo.github.issues
    app = the_app(repo) if as_app else None
    if app is not None:
        app.now = minutes(62)
    done = approve(repo.policy, repo.github, "production", dry_run=False, dispatcher=app)
    assert done == f"dispatched deploy.yml with v1.1.0rc1 to production; closed #{number}"
    assert started(repo, app) == expected(app, TO_PRODUCTION)
    assert "Approved" in repo.github.closed[number]  # the close stays the workflow token's


@pytest.mark.parametrize("as_app", [True, False])
def test_approve_rollback_dispatches_with_the_apps_token_when_given(
    failing: tuple[Repo, FakeHttp], as_app: bool
) -> None:
    repo, http = failing
    configure(repo, 'rollback = "propose"\n')
    fail_three_times(repo, http)
    issue = incident(repo)
    app = the_app(repo) if as_app else None
    done = approve_rollback(repo.policy, repo.github, "production", dry_run=False, dispatcher=app)
    assert done == f"dispatched deploy.yml with v1.0.0 to production; rolled back for incident #{issue.number}"
    assert started(repo, app) == expected(app, ROLLBACK)
    [comment] = repo.github.comments[issue.number]  # the comment stays the workflow token's
    assert comment.startswith("Approved: rolled back, started `deploy.yml` with v1.0.0")


REFUSED = "gh workflow run failed: HTTP 403: Resource not accessible by integration"


@dataclass
class RefusingDispatch(FakeGitHub):
    """GitHub refusing a dispatch, as for an App installed without Actions: write"""

    asked: list[str] = field(default_factory=list)  # the ref of each dispatch refused

    def dispatch(self, workflow: str, ref: str, tag: str | None, inputs: Mapping[str, str] | None = None) -> str | None:
        self.asked.append(ref)
        raise ShipmillError(REFUSED)


def test_a_dispatch_the_app_is_refused_names_actions_write(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    repo.github.now = minutes(61)
    refusing = RefusingDispatch(runs=repo.github.runs, now=minutes(61))
    [failed] = operate(repo.policy, repo.git, repo.github, http, minutes(61), False, dispatcher=refusing).failed
    assert failed.startswith("production: stopped: gh workflow run failed: HTTP 403")
    assert "give the App in [agents] app_id Actions: write on this repository" in failed
    assert repo.github.dispatched == []  # no fallback to the workflow token


@pytest.mark.parametrize("way", ["operate", "--approve", "--approve-rollback"])
def test_cli_dispatches_with_the_dispatch_token_through_gh(failing: tuple[Repo, FakeHttp], way: str) -> None:
    """operate.yml's SHIPMILL_DISPATCH_TOKEN reaches gh as GH_TOKEN for the dispatch alone, on
    every path the CLI starts one; the reads and other writes stay with the given client"""
    repo, http = failing
    if way == "--approve":
        configure(repo, 'deploy.production = "propose"\n')
        repo.github.envs["production"] = [d for d in repo.github.envs["production"] if d.ref != "v1.1.0rc1"]
        http.answer(PRODUCTION, '{"version": "v1.0.0"}')
        run(repo, http, minutes(61))
        argv, wanted = ["--approve", "production"], TO_PRODUCTION
    elif way == "--approve-rollback":
        configure(repo, 'rollback = "propose"\n')
        fail_three_times(repo, http)
        argv, wanted = ["--approve-rollback", "production"], ROLLBACK
    else:
        run(repo, http, minutes(0))
        run(repo, http, minutes(10))
        repo.github.now = minutes(20)
        argv, wanted = ["--now", minutes(20).isoformat()], ROLLBACK  # the third failed check rolls back
    gh = JobGh("https://github.com/o/demo/actions/runs/9\n")
    environ = {**JOB, operate_command.DISPATCH_TOKEN: "ghs_app"}
    argv = ["--repo", str(repo.root), *argv]
    assert command(operate_command, *argv, environ=environ, gh=gh, hub=repo.github, http=http).code == 0
    workflow, ref, tag_name, inputs = wanted
    fields = [a for k, v in {"tag": tag_name, **inputs}.items() for a in ("-f", f"{k}={v}")]
    assert gh.calls == [("ghs_app", ["workflow", "run", workflow, "--ref", ref, *fields])]
    assert wanted not in repo.github.dispatched


def test_a_dispatch_the_workflow_token_is_refused_is_told_as_it_is(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    refusing = RefusingDispatch(envs=repo.github.envs, statuses=repo.github.statuses, now=minutes(61))
    [failed] = operate(repo.policy, repo.git, refusing, http, minutes(61), False).failed
    assert failed == f"production: stopped: {REFUSED}"


# -- a push environment's rollback and incident (spec 125, #2317) ----------------------------


GOOD = "a1" * 20  # the commit production ran healthily before
BAD = "b2" * 20  # the commit whose health checks fail
BRANCH = "shipmill/rollback/production"
PUSH_ENV = f"""
[environments.production]
deploy = "push"
workflow = "deploy.yml"
health = "{PRODUCTION}"
"""
PUSH_ROLLBACK = ("deploy.yml", BRANCH, None, {"environment": "production"})


def push_configure(repo: Repo, autonomy: str = "", more: str = "") -> None:
    repo.write(repo.policy_file, POLICY + PUSH_ENV + more + (f"\n[autonomy]\n{autonomy}" if autonomy else ""))


def push_deploy(repo: Repo, sha: str, at: dt.datetime, *states: DeploymentState, ref: str = "main") -> int:
    """A deployment of the commit to production, from ref; its id"""
    number = repo.github.deploy("production", ref, at, *states)
    deployments = repo.github.envs["production"]
    repo.github.envs["production"] = [replace(d, sha=sha) if d.id == number else d for d in deployments]
    return number


@pytest.fixture
def pushing(repo: Repo) -> tuple[Repo, FakeHttp]:
    """production deploys each push: GOOD ran there healthily, then BAD, whose check answers 503"""
    push_configure(repo)
    push_deploy(repo, GOOD, T0 - dt.timedelta(days=1), S.IN_PROGRESS, S.SUCCESS)
    push_deploy(repo, BAD, minutes(-2), S.IN_PROGRESS, S.SUCCESS)
    http = FakeHttp()
    http.answer(PRODUCTION, "<h1>Service Unavailable</h1>", status=503)
    return repo, http


def test_s125_4_the_rollback_moves_the_branch_to_the_last_good_commit_and_dispatches_it(repo: Repo) -> None:
    push_configure(repo)
    push_deploy(repo, GOOD, minutes(-600), S.IN_PROGRESS, S.SUCCESS)
    failed = push_deploy(repo, "c3" * 20, minutes(-500), S.IN_PROGRESS, S.SUCCESS)
    repo.github.create_deployment_status(failed, S.FAILURE, f"{STATUS_PREFIX}: HTTP 500")  # its last check failed
    push_deploy(repo, "d4" * 20, minutes(-400), S.IN_PROGRESS, S.FAILURE)  # never reached success
    push_deploy(repo, BAD, minutes(-300), S.IN_PROGRESS, S.SUCCESS)  # an earlier deploy of the bad commit
    push_deploy(repo, BAD, minutes(-2), S.IN_PROGRESS, S.SUCCESS)
    repo.github.status_writes.clear()
    http = FakeHttp()
    http.answer(PRODUCTION, "", status=503)
    for at in (0, 10):
        run(repo, http, minutes(at))
    assert repo.github.branch_moves == [] and repo.github.dispatched == []
    found = run(repo, http, minutes(20))["production"]
    assert repo.github.branch_moves == [(BRANCH, GOOD)]
    # the environment input alone: a push deploy's workflow takes no tag
    assert repo.github.dispatched == [PUSH_ROLLBACK]
    assert (
        f"rolled back to {GOOD}: moved {BRANCH} to it and started deploy.yml on {BRANCH}:"
        " https://github.com/o/demo/actions/runs/1"
    ) in found.action


def test_s125_5_a_run_on_the_rollback_branch_since_the_checks_failed_is_started_already(
    pushing: tuple[Repo, FakeHttp],
) -> None:
    repo, http = pushing
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    repo.github.runs.append(("deploy.yml", BRANCH, StartedRun(7, "queued", minutes(5))))
    found = run(repo, http, minutes(20))["production"]
    assert repo.github.branch_moves == [] and repo.github.dispatched == []
    assert f"rollback to {GOOD} started already (run 7, queued)" in found.action
    assert "state=rolled-back" in incident(repo).body


def test_s125_5_a_newer_deployment_of_the_target_commit_is_started_already(pushing: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushing
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    rolled = push_deploy(repo, GOOD, minutes(15), S.IN_PROGRESS, ref=BRANCH)  # not success yet
    found = run(repo, http, minutes(20))["production"]
    assert repo.github.branch_moves == [] and repo.github.dispatched == []
    assert f"rollback to {GOOD} started already (deployment {rolled})" in found.action


def test_s125_6_propose_names_the_commit_and_approve_rollback_starts_it_once(pushing: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushing
    push_configure(repo, 'rollback = "propose"\n')
    fail_three_times(repo, http)
    assert repo.github.branch_moves == [] and repo.github.dispatched == []
    issue = incident(repo)
    assert f"would roll back to {GOOD}, but rollback autonomy is propose." in issue.body
    assert "gh workflow run operate.yml -f approve-rollback=production -f dry-run=false" in issue.body
    assert said(issue.body) == releases.mark("production", "proposed", commit=BAD, to_commit=GOOD)
    assert approve_rollback(repo.policy, repo.github, "production", dry_run=True).startswith(f"would move {BRANCH}")
    assert repo.github.branch_moves == [] and repo.github.dispatched == []
    done = approve_rollback(repo.policy, repo.github, "production", dry_run=False)
    assert done == (
        f"moved {BRANCH} to {GOOD} and started deploy.yml on it; rolled back production for incident #{issue.number}"
    )
    assert repo.github.branch_moves == [(BRANCH, GOOD)] and repo.github.dispatched == [PUSH_ROLLBACK]
    assert "state=rolled-back" in incident(repo).body
    [comment] = repo.github.comments[issue.number]
    assert comment.startswith(f"Approved: rolled back, moved `{BRANCH}` to {GOOD} and started `deploy.yml` on it")
    with pytest.raises(ShipmillError, match="no open incident proposes a rollback of production"):
        approve_rollback(repo.policy, repo.github, "production", dry_run=False)
    run(repo, http, minutes(30))
    assert repo.github.branch_moves == [(BRANCH, GOOD)] and repo.github.dispatched == [PUSH_ROLLBACK]


def test_s125_6_a_hold_under_act_proposes_and_observe_only_says(pushing: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushing
    repo.github.holds = ["#7 Investigating"]
    fail_three_times(repo, http)
    assert repo.github.branch_moves == [] and repo.github.dispatched == []
    body = incident(repo).body
    assert "state=proposed" in body and f"would roll back to {GOOD}, but held by {HOLD_LABEL} #7." in body
    with pytest.raises(ShipmillError, match=f"held by {HOLD_LABEL} #7; close it to approve a rollback"):
        approve_rollback(repo.policy, repo.github, "production", dry_run=False)
    assert repo.github.branch_moves == [] and repo.github.dispatched == []


def test_s125_6_observe_moves_and_dispatches_nothing(pushing: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushing
    push_configure(repo, 'rollback = "observe"\n')
    fail_three_times(repo, http)
    assert repo.github.branch_moves == [] and repo.github.dispatched == []
    body = incident(repo).body
    assert "state=failing" in body and f"would roll back to {GOOD}, but rollback autonomy is observe." in body
    assert "approve-rollback" not in body


def test_s125_6_no_earlier_successful_commit_means_no_rollback(pushing: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushing
    repo.github.envs["production"] = [d for d in repo.github.envs["production"] if d.sha == BAD]
    found = fail_three_times(repo, http)["production"]
    assert "no rollback: no earlier commit reached success here" in found.action
    body = incident(repo).body
    assert said(body) == releases.mark("production", commit=BAD)  # no to_commit: no rollback
    assert "no rollback: no earlier commit reached success here" in body
    assert repo.github.branch_moves == [] and repo.github.dispatched == []


def test_s125_7_one_incident_per_commit_names_the_sha_and_ref(pushing: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushing
    push_configure(repo, 'rollback = "observe"\n')
    found = fail_three_times(repo, http)["production"]
    issue = incident(repo)
    assert issue.title == f"Incident: production fails its health checks on {BAD[:7]}"
    assert said(issue.body) == releases.mark("production", commit=BAD, to_commit=GOOD)
    assert (
        f"**production** failed 3 health checks in a row on commit {BAD} (deployed from main), since"
        " 2026-10-05 00:00 UTC."
    ) in issue.body
    assert f"- Health check: `{PRODUCTION}`" in issue.body and "- Last check: HTTP 503" in issue.body
    assert "- Body: `<h1>Service Unavailable</h1>`" in issue.body
    assert found.action.startswith(f"marked failure; opened incident #{issue.number}")
    assert "incident" in repo.github.labels[issue.number]
    assert f"incident #{issue.number} open (failing)" in run(repo, http, minutes(30))["production"].action
    http.answer(PRODUCTION, "ok")
    run(repo, http, minutes(40))  # healthy again on the bad commit
    http.answer(PRODUCTION, "", status=503)
    for at in (50, 60):
        run(repo, http, minutes(at))
    found = run(repo, http, minutes(70))["production"]
    # failing again comments on the same incident rather than opening another
    assert len(repo.github.issues) == 1
    assert f"comment on incident #{issue.number}: failing again" in found.action
    assert repo.github.comments[issue.number][-1].startswith(
        f"production fails its health checks again on main@{BAD[:7]} (HTTP 503)."
    )


def test_s125_7_an_incident_pair_reads_as_a_tag_or_a_commit_incident() -> None:
    old = LabelledIssue(5, "t", releases.incident("production", tag="v1.1.0", to="v1.0.0"))
    tagged = read_incident(old)
    assert isinstance(tagged, Incident) and tagged == Incident.read(old)
    assert (tagged.tag, tagged.to, tagged.state) == (Version.of_tag("v1.1.0"), Version.of_tag("v1.0.0"), "failing")
    line = LabelledIssue(6, "t", releases.incident("production", "stopped", commit=BAD))
    assert read_incident(line) == CommitIncident(line, "production", BAD, None, IncidentState.STOPPED)
    assert Incident.read(line) is None  # a tag incident's reader takes no commit pair
    gone = releases.incident("production", "stopped", commit=BAD).replace("stopped", "gone")
    assert (
        read_incident(LabelledIssue(7, "t", gone)) is None
    )  # a state the registry doesn't list: malformed, no incident
    # D-199: a legacy incident line, opening the body with no visible line above it, holds none
    legacy = f"<!-- shipmill:incident env=production commit={BAD} to=- state=failing -->\n\nWritten by shipmill.\n"
    assert read_incident(LabelledIssue(8, "t", legacy + "<!-- shipmill:agent -->")) is None


@dataclass
class Listed:
    """The area record's reads: the incident issues, and no deployment"""

    issues: list[AuthoredIssue]

    def authored_issues(self, label: str) -> list[AuthoredIssue]:
        return list(self.issues)

    def deployments(self, environment: str) -> list[Deployment]:
        return []

    def deployment_statuses(self, deployment: int) -> list[DeploymentStatus]:
        return []


def test_s125_7_the_area_record_reads_a_commit_incident_and_raises_no_area(repo: Repo) -> None:
    body = releases.incident("production", "rolled-back", commit=BAD, to_commit=GOOD, text="failing")
    listed = [
        AuthoredIssue(
            LabelledIssue(9, f"Incident: production fails its health checks on {BAD[:7]}", body), True, "NONE"
        )
    ]
    assert area_record.counted(listed) == []
    record = area_record.read(ReleaseTree(repo.git), Listed(listed), "incident", CleanReleases())
    assert record.areas == ()


def test_s125_8_healthy_on_the_rollbacks_commit_comments_once(pushing: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushing
    fail_three_times(repo, http)
    number = incident(repo).number
    push_deploy(repo, GOOD, minutes(25), S.IN_PROGRESS, S.SUCCESS, ref=BRANCH)  # the rollback ran
    http.answer(PRODUCTION, "ok")
    found = run(repo, http, minutes(30))["production"]
    assert repo.github.comments[number] == [f"production is healthy again on {BRANCH}@{GOOD[:7]} (HTTP 200)."]
    assert said(incident(repo).body) == releases.mark("production", "healthy", commit=BAD, to_commit=GOOD)
    assert f"comment on incident #{number}: healthy again" in found.action
    run(repo, http, minutes(40))
    assert len(repo.github.comments[number]) == 1


def test_s125_8_a_rollback_commit_that_fails_too_stops(pushing: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushing
    fail_three_times(repo, http)
    number = incident(repo).number
    push_deploy(repo, GOOD, minutes(25), S.IN_PROGRESS, S.SUCCESS, ref=BRANCH)  # the rollback ran
    for at in (30, 40):
        assert "fails too" not in run(repo, http, minutes(at))["production"].action
    found = run(repo, http, minutes(50))["production"]
    [comment] = repo.github.comments[number]
    assert comment.startswith(f"{GOOD}, the rollback, fails its health checks too (HTTP 503)")
    assert "no second rollback" in found.action and "state=stopped" in incident(repo).body
    found = run(repo, http, minutes(60))["production"]
    assert "waiting for a person" in found.action
    assert repo.github.branch_moves == [(BRANCH, GOOD)] and repo.github.dispatched == [PUSH_ROLLBACK]
    assert len(repo.github.comments[number]) == 1 and len(repo.github.issues) == 1


@dataclass
class RefusingBranch(FakeGitHub):
    """GitHub refusing the rollback branch's move, as a protection rule on shipmill/rollback/* does"""

    def move_branch(self, branch: str, sha: str) -> None:
        raise ShipmillError("gh api -X PATCH failed: gh: Protected branch update failed (HTTP 422)")


STAGING_PUSH = f"""
[environments.staging]
deploy = "push"
workflow = "deploy.yml"
health = "{STAGING}"
"""


@pytest.mark.parametrize("refused", ["move", "dispatch"])
def test_s125_9_a_refused_rollback_opens_the_incident_failing_and_exits_2(
    pushing: tuple[Repo, FakeHttp], refused: str
) -> None:
    repo, http = pushing
    push_configure(repo, more=STAGING_PUSH)
    repo.github.deploy("staging", "main", minutes(-2), S.IN_PROGRESS, S.SUCCESS)
    http.answer(STAGING, "ok")
    kind = RefusingBranch if refused == "move" else RefusingDispatch
    refusing = kind(envs=repo.github.envs, statuses=repo.github.statuses)
    repo.github = refusing
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    refusing.now = minutes(20)
    argv = ["--repo", str(repo.root), "--now", minutes(20).isoformat()]
    done = command(operate_command, *argv, environ={}, hub=refusing, http=http)
    assert (done.code, done.err) == (2, "")
    told = (
        "gh api -X PATCH failed: gh: Protected branch update failed (HTTP 422)"
        if refused == "move"
        else "gh workflow run failed: HTTP 403: Resource not accessible by integration"
    )
    out = done.out  # every environment is reported, then the refusal is named
    assert out.splitlines()[-1].startswith(f"shipmill: production: rollback not started: {told}")
    assert "| production | main@b2b2b2b |" in out and "| staging | main@0000000 | healthy (HTTP 200) |" in out
    body = incident(repo).body
    assert said(body) == releases.mark("production", commit=BAD, to_commit=GOOD)
    assert f"rollback not started: {told}" in body
    assert refusing.dispatched == []


def test_s125_12_a_dry_run_names_the_target_and_writes_nothing(pushing: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushing
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    writes = list(repo.github.status_writes)
    found = run(repo, http, minutes(20), dry_run=True)["production"]
    assert (
        f"would open an incident; would roll back to {GOOD}: move {BRANCH} to it and start deploy.yml on {BRANCH}"
    ) in found.action
    assert repo.github.status_writes == writes and repo.github.issues == {}
    assert repo.github.branch_moves == [] and repo.github.dispatched == []


def gh_logging(tmp_path: Path, patch_error: str) -> tuple[OperateGh, Path]:
    """A gh that records each call's arguments, and an api call's stdin; a PATCH fails with
    patch_error when set"""
    tmp_path.mkdir(exist_ok=True)
    script = tmp_path / "gh"
    log = tmp_path / "calls"
    record = f'if [ "$1" = api ]; then echo "$* $(cat)" >> {log}; else echo "$*" >> {log}; fi\n'
    fail = f'if [ "$3" = PATCH ]; then echo "{patch_error}" >&2; exit 1; fi\n' if patch_error else ""
    script.write_text(f'#!/bin/sh\n{SH_DROP}{record}{fail}echo "{{}}"\n', encoding="utf-8")
    script.chmod(0o755)
    return operate_gh(tmp_path, script), log


def test_s125_4_move_branch_moves_by_force_and_creates_a_missing_branch(tmp_path: Path) -> None:
    gh, log = gh_logging(tmp_path, "")
    gh.move_branch(BRANCH, GOOD)
    patch = (
        f'api -X PATCH repos/{{owner}}/{{repo}}/git/refs/heads/{BRANCH} --input - {{"sha": "{GOOD}", "force": true}}'
    )
    assert log.read_text(encoding="utf-8").splitlines() == [patch]
    missing, log = gh_logging(tmp_path / "missing", "gh: Reference does not exist (HTTP 422)")
    missing.move_branch(BRANCH, GOOD)
    create = (
        f'api -X POST repos/{{owner}}/{{repo}}/git/refs --input - {{"ref": "refs/heads/{BRANCH}", "sha": "{GOOD}"}}'
    )
    assert log.read_text(encoding="utf-8").splitlines() == [patch, create]
    refused, log = gh_logging(tmp_path / "refused", "gh: Protected branch update failed (HTTP 422)")
    with pytest.raises(ShipmillError, match="Protected branch update failed"):
        refused.move_branch(BRANCH, GOOD)
    assert log.read_text(encoding="utf-8").splitlines() == [patch]  # nothing created


def test_s125_4_a_dispatch_without_a_tag_passes_no_tag_input(tmp_path: Path) -> None:
    gh, log = gh_logging(tmp_path, "")
    gh.dispatch("deploy.yml", BRANCH, None, {"environment": "production"})
    gh.dispatch("deploy.yml", "v1.0.0", "v1.0.0", {"environment": "production"})
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"workflow run deploy.yml --ref {BRANCH} -f environment=production",
        "workflow run deploy.yml --ref v1.0.0 -f tag=v1.0.0 -f environment=production",
    ]


# -- a tag environment's refused rollback (#3797) --------------------------------------------

EU = "https://eu.example.com/health"
EU_ENV = f"""
[environments.eu]
from = "staging"
workflow = "deploy.yml"
health = "{EU}"
bake_minutes = 600
"""


def with_eu(repo: Repo, http: FakeHttp) -> int:
    """A healthy environment the pass reaches after production; its deployment"""
    repo.write(repo.policy_file, POLICY + ENVIRONMENTS + EU_ENV)
    http.answer(EU, "ok")
    return repo.github.deploy("eu", "v1.0.0", minutes(-600), S.IN_PROGRESS, S.SUCCESS)


def refusing_dispatch(repo: Repo) -> RefusingDispatch:
    hub = RefusingDispatch(envs=repo.github.envs, statuses=repo.github.statuses, issues=repo.github.issues)
    hub.labels = repo.github.labels
    repo.github = hub
    return hub


def test_3797_a_refused_rollback_opens_the_incident_failing_and_exits_2(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    with_eu(repo, http)
    hub = refusing_dispatch(repo)
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    hub.now = minutes(20)
    argv = ["--repo", str(repo.root), "--now", minutes(20).isoformat()]
    done = command(operate_command, *argv, environ={}, hub=hub, http=http)
    assert (done.code, done.err) == (2, "")
    assert done.out.splitlines()[-1] == f"shipmill: production: rollback not started: {REFUSED}"
    assert "| eu | v1.0.0 | healthy (HTTP 200) |" in done.out
    body = incident(repo).body
    assert said(body) == releases.mark("production", tag="v1.1.0rc1", to="v1.0.0")  # failing
    assert f"**Rollback**: rollback not started: {REFUSED}." in body
    assert production_writes(repo) == [S.FAILURE, S.FAILURE, S.FAILURE]
    # the next pass finds the incident: no second rollback, no second incident, nothing new to fail on
    later = whole_pass(repo, http, minutes(30))
    assert hub.asked == ["v1.0.0"] and len(hub.issues) == 1
    assert (later.not_started, later.failed) == ((), ())
    assert "open (failing)" in {r.environment: r for r in later.reports}["production"].action


def test_3797_a_refused_rollback_of_an_incident_failing_again_is_commented(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    healthy = releases.incident("production", "healthy", tag="v1.1.0rc1", to="v1.0.0", text="Checks failed.")
    number = repo.github.create_issue("Incident", healthy, ("incident",))
    hub = refusing_dispatch(repo)
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    done = whole_pass(repo, http, minutes(20))
    assert done.not_started == (f"production: rollback not started: {REFUSED}",)
    [comment] = hub.comments[number]
    assert f"**Rollback**: rollback not started: {REFUSED}." in comment
    assert "state=failing" in incident(repo).body
    run(repo, http, minutes(30))
    assert hub.asked == ["v1.0.0"] and len(hub.comments[number]) == 1


@pytest.mark.parametrize("known", [False, True])
def test_3797_a_compare_incidents_refused_rollback_is_told_and_not_tried_again(probed: Probed, known: bool) -> None:
    repo, http = probed.repo, probed.http
    if known:  # an incident of this tag that was healthy again is commented on
        healthy = releases.incident("staging", "healthy", tag="v1.1.0rc1", to="v1.0.0rc1", text="Checks failed.")
        repo.github.create_issue("Incident", healthy, ("incident",))
    hub = refusing_dispatch(repo)
    http.answer(NEW_AT + ITEMS, HALF)
    done = whole_pass(repo, http, minutes(0))
    assert done.not_started == (f"staging: rollback not started: {REFUSED}",)
    assert [r.environment for r in done.reports] == ["staging", "production"]
    issue = incident(repo)
    assert "state=failing cause=compare" in issue.body
    told = hub.comments[issue.number][0] if known else issue.body
    assert f"**Rollback**: rollback not started: {REFUSED}." in told
    assert compare_writes(repo) == [(S.FAILURE, differ("items"))]
    assert whole_pass(repo, http, minutes(10)).not_started == ()
    assert hub.asked == ["v1.0.0rc1"] and len(hub.issues) == 1


# -- one environment that fails leaves the others their pass (#3798) -------------------------

BAD_GATEWAY = "gh api failed: HTTP 502"


@dataclass
class Unreadable(FakeGitHub):
    """GitHub failing the calls of one environment or one deployment"""

    environment: str = ""  # whose deployments can't be read
    unread: int = 0  # the deployment whose statuses can't be read
    unwritten: int = 0  # the deployment that takes no status

    def deployments(self, environment: str) -> list[Deployment]:
        if environment == self.environment:
            raise ShipmillError(BAD_GATEWAY)
        return super().deployments(environment)

    def deployment_statuses(self, deployment: int) -> list[DeploymentStatus]:
        if deployment == self.unread:
            raise ShipmillError(BAD_GATEWAY)
        return super().deployment_statuses(deployment)

    def create_deployment_status(self, deployment: int, state: DeploymentState, description: str) -> None:
        if deployment == self.unwritten:
            raise ShipmillError(BAD_GATEWAY)
        super().create_deployment_status(deployment, state, description)


def unreadable(repo: Repo, environment: str = "", unread: int = 0, unwritten: int = 0) -> Unreadable:
    hub = Unreadable(
        envs=repo.github.envs,
        statuses=repo.github.statuses,
        environment=environment,
        unread=unread,
        unwritten=unwritten,
    )
    repo.github = hub
    return hub


def test_3798_an_unread_environment_leaves_the_others_their_rollback(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    unreadable(repo, "staging")
    for at in (0, 10, 20):
        done = whole_pass(repo, http, minutes(at))
        assert done.failed == (f"staging: not read: {BAD_GATEWAY}",)
        assert done.reports[0] == Report("staging", "-", "not read", f"not read: {BAD_GATEWAY}")
    assert production_writes(repo) == [S.FAILURE, S.FAILURE, S.FAILURE]
    assert repo.github.dispatched == [ROLLBACK]
    assert "state=rolled-back" in incident(repo).body
    assert staging_writes(repo) == []


def test_3798_the_command_names_the_unread_environment_and_exits_2(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    hub = unreadable(repo, "staging")
    argv = ["--repo", str(repo.root), "--now", minutes(0).isoformat()]
    done = command(operate_command, *argv, environ={}, hub=hub, http=http)
    assert (done.code, done.err) == (2, "")
    assert done.out.splitlines()[-1] == f"shipmill: staging: not read: {BAD_GATEWAY}"
    assert "| production | v1.0.0 | healthy (HTTP 200, version v1.0.0) |" in done.out


@pytest.mark.parametrize("level", ["act", "propose"])
@pytest.mark.parametrize("unread", ["staging", "production"])
def test_3798_nothing_is_promoted_from_or_to_an_unread_environment(
    setup: tuple[Repo, FakeHttp], unread: str, level: str
) -> None:
    repo, http = setup
    configure(repo, f'deploy.production = "{level}"\n')
    hub = unreadable(repo, unread)
    found = run(repo, http, minutes(61))  # v1.1.0rc1 has baked on staging
    assert hub.dispatched == [] and hub.issues == {}
    if unread == "staging":
        assert "staging failed this run: nothing is promoted from it" in found["production"].action
    hub.environment = ""
    run(repo, http, minutes(71))  # read again: the promotion only waited
    assert (hub.dispatched == [TO_PRODUCTION]) if level == "act" else len(hub.issues) == 1


def test_3798_an_unread_rollback_target_is_not_guessed_and_stops_that_environment_alone(
    failing: tuple[Repo, FakeHttp],
) -> None:
    repo, http = failing
    eu = with_eu(repo, http)
    [good] = [d.id for d in repo.github.envs["production"] if d.ref == "v1.0.0"]
    run(repo, http, minutes(0))
    http.answer(EU, "", status=503)
    run(repo, http, minutes(10))
    http.answer(EU, "ok")  # recovered: its success status is due
    hub = unreadable(repo, unread=good)
    done = whole_pass(repo, http, minutes(20))
    assert done.failed == (f"production: stopped: {BAD_GATEWAY}",)
    assert hub.dispatched == [] and hub.issues == {}
    assert [d for d, _, _ in hub.status_writes] == [eu]  # not production's: its third check counts again
    assert [r.environment for r in done.reports] == ["staging", "production", "eu"]
    hub.unread = 0
    assert whole_pass(repo, http, minutes(30)).failed == ()
    assert hub.dispatched == [ROLLBACK] and "state=rolled-back" in incident(repo).body


def test_3798_nothing_is_promoted_from_an_environment_whose_turn_stopped(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    [staging] = repo.github.envs["staging"]
    run(repo, http, minutes(0))  # baking: its baked status is due at 61
    hub = unreadable(repo, unwritten=staging.id)
    done = whole_pass(repo, http, minutes(61))
    assert done.failed == (f"staging: stopped: {BAD_GATEWAY}",)
    assert hub.dispatched == []


def test_3798_nothing_is_promoted_from_a_stopped_source_the_config_lists_after_its_target(
    setup: tuple[Repo, FakeHttp],
) -> None:
    repo, http = setup
    staging, production = ENVIRONMENTS.split("[environments.production]")
    repo.write(repo.policy_file, POLICY + "[environments.production]" + production + staging)
    [deployment] = repo.github.envs["staging"]
    run(repo, http, minutes(0))
    hub = unreadable(repo, unwritten=deployment.id)
    done = whole_pass(repo, http, minutes(61))
    assert done.failed == (f"staging: stopped: {BAD_GATEWAY}",)
    assert hub.dispatched == []
    assert [r.environment for r in done.reports] == ["production", "staging"]  # the config's order


def test_3798_an_error_of_several_lines_stays_on_one_row() -> None:
    report = Report("staging", "-", "not read", "not read: gh failed:\n  HTTP 502 | retry")
    assert summary([report], False).splitlines()[-1] == (
        "| staging | - | not read | not read: gh failed: HTTP 502 / retry |"
    )


def test_3798_a_refused_rollback_is_told_though_the_next_write_fails(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    [bad] = [d.id for d in repo.github.envs["production"] if d.ref == "v1.1.0rc1"]
    unreadable(repo, unwritten=bad)
    app = RefusingDispatch()
    repo.github.now = minutes(20)
    done = operate(repo.policy, repo.git, repo.github, http, minutes(20), False, dispatcher=app)
    assert len(done.not_started) == 1 and done.failed == (f"production: stopped: {BAD_GATEWAY}",)
    [production] = [r for r in done.reports if r.environment == "production"]
    assert production.action.startswith(f"opened incident #{incident(repo).number}; rollback not started: {REFUSED}")


# -- an incident goes before its rollback, and a refused one follows it (#3814) --------------


@dataclass
class Faulty(FakeGitHub):
    """GitHub, or shipmill's own process, failing at one write of an incident's rollback"""

    issues_refused: int = 0  # create_issue calls still to refuse
    issue_answer_lost: bool = False  # the next create_issue lands, and its answer doesn't come back
    updates_refused: tuple[int, ...] = ()  # which update_issue calls, from 1, are refused
    updates: int = 0
    marks_refused: int = 0  # `shipmill rollback:` statuses still to refuse
    killed: str = ""  # the process dies "before" or "after" the next dispatch
    on_record: list[str] = field(default_factory=list)  # the open incidents' bodies at each dispatch

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> int:
        if self.issues_refused:
            self.issues_refused -= 1
            raise ShipmillError("gh issue create failed: HTTP 403")
        number = super().create_issue(title, body, labels)
        if self.issue_answer_lost:
            self.issue_answer_lost = False
            raise ShipmillError("gh issue create failed: HTTP 502")
        return number

    def update_issue(self, number: int, title: str, body: str, labels: Sequence[str] = ()) -> None:
        self.updates += 1
        if self.updates in self.updates_refused:
            raise ShipmillError("gh issue edit failed: HTTP 502")
        super().update_issue(number, title, body, labels)

    def create_deployment_status(self, deployment: int, state: DeploymentState, description: str) -> None:
        if self.marks_refused and description.startswith("shipmill rollback:"):
            self.marks_refused -= 1
            raise ShipmillError("gh api -X POST failed: HTTP 502")
        super().create_deployment_status(deployment, state, description)

    def dispatch(self, workflow: str, ref: str, tag: str | None, inputs: Mapping[str, str] | None = None) -> str | None:
        killed, self.killed = self.killed, ""
        if killed == "before":
            raise KeyboardInterrupt
        self.on_record += [i.body for i in self.issues.values()]
        url = super().dispatch(workflow, ref, tag, inputs)
        if killed == "after":
            raise KeyboardInterrupt
        return url


@dataclass
class Rolling:
    """An environment one pass away from its rollback, and how its incident names things"""

    repo: Repo
    http: FakeHttp
    hub: Faulty
    env: str
    at: int  # the minute of the pass that rolls back
    tag: str | None = None
    to: str | None = None
    commit: str | None = None
    to_commit: str | None = None
    cause: str = "health"

    def passes(self, after: int = 0) -> Pass:
        """The pass that rolls back, or one so many minutes after it"""
        return whole_pass(self.repo, self.http, minutes(self.at + after))

    def action(self, after: int) -> str:
        return {r.environment: r for r in self.passes(after).reports}[self.env].action

    def said(self, state: str) -> object:
        return releases.mark(
            self.env,
            state,
            tag=self.tag,
            to=self.to,
            commit=self.commit,
            to_commit=self.to_commit,
            cause=self.cause,
        )

    def recorded(self) -> object:
        """What the one incident says"""
        return said(incident(self.repo).body)

    def target_deploys(self, after: int, *states: DeploymentState) -> int:
        """The rollback's own deployment shows"""
        at = minutes(self.at + after)
        if self.to_commit is not None:
            return push_deploy(self.repo, self.to_commit, at, *states, ref=BRANCH)
        assert self.to is not None
        return self.hub.deploy(self.env, self.to, at, *states)

    def answers(self, status: int) -> None:
        self.http.answer(STAGING if self.env == "staging" else PRODUCTION, "ok", status=status)


@pytest.fixture(params=["tag", "push", "compare"])
def rolling(request: pytest.FixtureRequest) -> Rolling:
    if request.param == "compare":
        probed: Probed = request.getfixturevalue("probed")
        probed.http.answer(NEW_AT + ITEMS, HALF)
        repo, http = probed.repo, probed.http
        names: dict[str, str] = {"tag": "v1.1.0rc1", "to": "v1.0.0rc1", "cause": "compare"}
    elif request.param == "push":
        repo, http = request.getfixturevalue("pushing")
        names = {"commit": BAD, "to_commit": GOOD}
    else:
        repo, http = request.getfixturevalue("failing")
        names = {"tag": "v1.1.0rc1", "to": "v1.0.0"}
    hub = Faulty(envs=repo.github.envs, statuses=repo.github.statuses)
    repo.github = hub
    if request.param == "compare":
        return Rolling(repo, http, hub, "staging", 0, **names)
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    return Rolling(repo, http, hub, "production", 20, **names)


def test_3814_the_incident_is_on_record_when_its_rollback_starts(rolling: Rolling) -> None:
    rolling.passes()
    [body] = rolling.hub.on_record
    assert said(body) == rolling.said("proposed")
    assert "**Rollback**: starting deploy.yml" in body
    assert f"-f approve-rollback={rolling.env} -f dry-run=false" in body  # for a pass that dies here
    assert rolling.recorded() == rolling.said("rolled-back")
    done = incident(rolling.repo).body
    assert "https://github.com/o/demo/actions/runs/1" in done
    assert "**Rollback**: starting" not in done and "approve-rollback" not in done
    assert "While this issue is open" in done


def test_3814_a_refused_incident_does_not_stop_the_rollback_and_opens_later(rolling: Rolling) -> None:
    rolling.hub.issues_refused = 1
    [failed] = rolling.passes().failed
    assert failed.startswith(f"{rolling.env}: incident not opened: gh issue create failed: HTTP 403")
    assert "grant `issues: write`" in failed
    assert len(rolling.hub.dispatched) == 1 and rolling.hub.issues == {}
    # the rollback worked, so nothing but the record shipmill left tells that there was an incident
    rolling.target_deploys(5, S.IN_PROGRESS, S.SUCCESS)
    rolling.answers(200)
    assert rolling.passes(10).failed == ()
    assert rolling.recorded() == rolling.said("rolled-back")
    rolling.passes(20)
    assert rolling.recorded() == rolling.said("healthy")
    rolling.passes(30)
    assert len(rolling.hub.dispatched) == 1 and len(rolling.hub.issues) == 1


def test_3814_an_incident_refused_for_long_is_tried_on_each_pass_and_rolls_back_once(rolling: Rolling) -> None:
    rolling.hub.issues_refused = 100
    rolling.passes()
    rolling.target_deploys(5, S.IN_PROGRESS, S.SUCCESS)
    rolling.answers(503)  # the target fails its checks too: still no second rollback
    for after in (10, 20, 30, 40):
        [failed] = rolling.passes(after).failed
        assert "incident not opened: gh issue create failed: HTTP 403" in failed
    assert len(rolling.hub.dispatched) == 1
    rolling.hub.issues_refused = 0
    rolling.passes(50)
    assert rolling.recorded() == rolling.said("rolled-back")
    rolling.passes(60)
    assert rolling.recorded() == rolling.said("stopped")
    assert len(rolling.hub.dispatched) == 1 and len(rolling.hub.issues) == 1


def test_3814_a_refused_incident_opens_though_a_newer_release_runs(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    repo.github = hub = Faulty(envs=repo.github.envs, statuses=repo.github.statuses, issues_refused=2)
    fail_three_times(repo, http)
    hub.deploy("production", "v1.0.0", minutes(25), S.IN_PROGRESS, S.SUCCESS)
    http.answer(PRODUCTION, "ok")
    run(repo, http, minutes(30))  # refused again
    tag(repo, "v1.2.0", minutes(32))
    hub.deploy("production", "v1.2.0", minutes(33), S.IN_PROGRESS, S.SUCCESS)
    run(repo, http, minutes(40))
    assert said(incident(repo).body) == releases.mark("production", "rolled-back", tag="v1.1.0rc1", to="v1.0.0")
    run(repo, http, minutes(50))
    assert len(hub.issues) == 1


def test_3814_a_late_incident_is_not_opened_again_while_no_release_tag_runs(failing: tuple[Repo, FakeHttp]) -> None:
    """With no tag running anywhere no health check is made, so the incidents must still be read before a mark
    is answered: else every pass opens the marked rollback's incident once more"""
    repo, http = failing
    repo.github = hub = Faulty(envs=repo.github.envs, statuses=repo.github.statuses, issues_refused=1)
    fail_three_times(repo, http)
    hub.deploy("production", "v1.0.0", minutes(25), S.IN_PROGRESS, S.SUCCESS)
    http.answer(PRODUCTION, "ok")
    run(repo, http, minutes(30))
    assert len(hub.issues) == 1
    # a person deploys a branch to both environments: neither runs a release tag
    hub.deploy("production", "main", minutes(32), S.IN_PROGRESS, S.SUCCESS)
    hub.deploy("staging", "main", minutes(32), S.IN_PROGRESS, S.SUCCESS)
    run(repo, http, minutes(40))
    run(repo, http, minutes(50))
    assert len(hub.issues) == 1


def test_3814_an_incident_whose_answer_was_lost_is_found_not_opened_twice(rolling: Rolling) -> None:
    rolling.hub.issue_answer_lost = True
    assert rolling.passes().failed == ()
    assert rolling.recorded() == rolling.said("rolled-back")
    rolling.passes(10)
    assert len(rolling.hub.dispatched) == 1 and len(rolling.hub.issues) == 1


def test_3814_nothing_starts_when_no_record_of_it_can_be_left(rolling: Rolling) -> None:
    rolling.hub.issues_refused = rolling.hub.marks_refused = 1
    [failed] = rolling.passes().failed
    assert failed.startswith(f"{rolling.env}: stopped: ")
    assert rolling.hub.dispatched == [] and rolling.hub.issues == {}
    rolling.passes(10)  # the check counts again
    assert rolling.recorded() == rolling.said("rolled-back")
    assert len(rolling.hub.dispatched) == 1


@pytest.mark.parametrize("killed", ["before", "after"])
def test_3814_a_pass_that_dies_at_the_dispatch_starts_no_second_rollback(rolling: Rolling, killed: str) -> None:
    rolling.hub.killed = killed
    with pytest.raises(KeyboardInterrupt):
        rolling.passes()
    started = len(rolling.hub.dispatched)
    assert started == (1 if killed == "after" else 0)
    for after in (10, 20):
        rolling.passes(after)
    # whether it started can't be told for sure, so the incident waits for a person
    assert rolling.recorded() == rolling.said("proposed")
    assert len(rolling.hub.dispatched) == started and len(rolling.hub.issues) == 1
    if killed == "after":
        with pytest.raises(ShipmillError, match="deploy.yml is running"):
            approve_rollback(rolling.repo.policy, rolling.hub, rolling.env, dry_run=False)
        rolling.target_deploys(25, S.IN_PROGRESS)
        rolling.passes(30)
    else:
        approve_rollback(rolling.repo.policy, rolling.hub, rolling.env, dry_run=False)
    assert rolling.recorded() == rolling.said("rolled-back")
    assert len(rolling.hub.dispatched) == 1


def test_3814_a_result_that_cannot_be_recorded_is_told_and_recorded_later(rolling: Rolling) -> None:
    rolling.hub.updates_refused = (1,)
    [failed] = rolling.passes().failed
    assert "actions/runs/1" in failed and "gh issue edit failed: HTTP 502" in failed
    assert rolling.recorded() == rolling.said("proposed")
    rolling.target_deploys(5, S.IN_PROGRESS)
    rolling.passes(10)
    assert rolling.recorded() == rolling.said("rolled-back")
    rolling.passes(20)
    comments = rolling.hub.comments[incident(rolling.repo).number]
    assert len([c for c in comments if "started" in c]) == 1
    assert len(rolling.hub.dispatched) == 1


@pytest.mark.parametrize("refused", [(), (1,)])
def test_3814_an_incident_failing_again_is_on_record_before_its_rollback(
    rolling: Rolling, refused: tuple[int, ...]
) -> None:
    healthy = releases.incident(
        rolling.env,
        "healthy",
        tag=rolling.tag,
        to=rolling.to,
        commit=rolling.commit,
        to_commit=rolling.to_commit,
        text="Checks failed.",
    )
    number = rolling.hub.create_issue("Incident", healthy, ("incident",))
    rolling.hub.updates_refused = refused
    rolling.passes()
    [body] = rolling.hub.on_record
    found = said(body)
    assert found is not None
    assert found.state == ("healthy" if refused else "proposed")  # a refused record doesn't stop the rollback
    assert rolling.recorded() == rolling.said("rolled-back")
    [comment] = rolling.hub.comments[number]
    assert "actions/runs/1" in comment
    assert len(rolling.hub.dispatched) == 1 and len(rolling.hub.issues) == 1


def test_3814_a_dry_run_names_the_missing_incident_and_writes_nothing(rolling: Rolling) -> None:
    rolling.hub.issues_refused = 1
    rolling.passes()
    before = written(rolling.repo)
    done = whole_pass(rolling.repo, rolling.http, minutes(rolling.at + 10), dry_run=True)
    assert "would open an incident" in {r.environment: r for r in done.reports}[rolling.env].action
    assert written(rolling.repo) == before


@pytest.mark.parametrize("env", ["tag", "push"])
def test_3814_a_release_marked_as_rolled_back_is_no_rollback_target(request: pytest.FixtureRequest, env: str) -> None:
    """With rollback_after = 1 a pass that died after its mark left no failed check on the bad release"""
    repo, http = request.getfixturevalue("failing" if env == "tag" else "pushing")
    marked_id = repo.github.envs["production"][0].id
    target = "v1.0.0" if env == "tag" else GOOD
    text = f"shipmill rollback: to {target} after failed health checks, no incident yet"
    repo.github.create_deployment_status(marked_id, S.FAILURE, text)
    if env == "tag":
        tag(repo, "v1.2.0", minutes(1))
        repo.github.deploy("production", "v1.2.0", minutes(2), S.IN_PROGRESS, S.SUCCESS)
    else:
        push_deploy(repo, "c3" * 20, minutes(2), S.IN_PROGRESS, S.SUCCESS)
    for at in (5, 15, 25):
        run(repo, http, minutes(at))
    if env == "tag":
        assert repo.github.dispatched == [ROLLBACK]
    else:
        assert repo.github.branch_moves == [(BRANCH, GOOD)]


def test_3814_the_mark_is_no_failed_check_and_no_compare(rolling: Rolling) -> None:
    rolling.hub.issues_refused = 1
    rolling.hub.killed = "before"
    with pytest.raises(KeyboardInterrupt):
        rolling.passes()
    [marked_as] = [text for _, _, text in rolling.hub.status_writes if text.startswith("shipmill rollback:")]
    after = "answers that differ" if rolling.cause == "compare" else "failed health checks"
    assert marked_as == f"shipmill rollback: to {rolling.to or rolling.to_commit} after {after}, no incident yet"
    health = {r.environment: r for r in rolling.passes(10).reports}[rolling.env].health
    # the two checks before the mark still count
    assert health.startswith("healthy") if rolling.cause == "compare" else "3 of 3 failed checks" in health
    # the rollback may have started, so the late incident waits for a person
    assert rolling.recorded() == rolling.said("proposed")
    assert rolling.hub.dispatched == []


def test_3814_a_rollback_and_an_incident_both_refused_are_both_told(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing

    @dataclass
    class Refusing(Faulty):
        def dispatch(
            self, workflow: str, ref: str, tag: str | None, inputs: Mapping[str, str] | None = None
        ) -> str | None:
            raise ShipmillError(REFUSED)

    repo.github = Refusing(envs=repo.github.envs, statuses=repo.github.statuses, issues_refused=1)
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    done = whole_pass(repo, http, minutes(20))
    assert done.not_started == (f"production: rollback not started: {REFUSED}",)
    assert done.failed[0].startswith("production: incident not opened: gh issue create failed: HTTP 403")
    run(repo, http, minutes(30))
    assert said(incident(repo).body) == releases.mark("production", "proposed", tag="v1.1.0rc1", to="v1.0.0")


def test_3814_both_refusals_are_named_when_nothing_can_be_recorded(rolling: Rolling) -> None:
    rolling.hub.issues_refused = rolling.hub.marks_refused = 1
    [failed] = rolling.passes().failed
    assert "gh issue create failed: HTTP 403" in failed and "grant `issues: write`" in failed
    assert "rollback not started, since it can't be marked either: gh api -X POST failed: HTTP 502" in failed


def test_3814_the_marks_are_read_from_the_deployments_in_one_query(tmp_path: Path) -> None:
    def status(text: str | None, at: str) -> dict[str, object]:
        return {"description": text, "createdAt": at}

    text = "shipmill rollback: to v1.0.0 after failed health checks, no incident yet"
    nodes = [
        {"databaseId": 9, "statuses": {"nodes": [status(None, "2026-10-05T01:00:00Z")]}},
        {
            "databaseId": 8,
            "statuses": {
                "nodes": [
                    status("shipmill health: HTTP 503", "2026-10-05T00:21:00Z"),
                    status(text, "2026-10-05T00:20:00Z"),
                    status(f"{text}; or so", "2026-10-05T00:19:00Z"),
                ]
            },
        },
    ]
    gh = JobGh(json.dumps({"data": {"repository": {"deployments": {"nodes": nodes}}}}))
    hub = OperateGh(WorkflowWriter(tmp_path, "operate", environ=JOB, gh=gh), "CHANGELOG.md")
    [mark] = hub.rollback_marks("production")
    assert (mark.deployment, mark.to, mark.cause, mark.at) == (8, "v1.0.0", Cause.HEALTH, minutes(20))
    [(_, args)] = gh.calls
    assert args[:2] == ["api", "graphql"] and "environment=production" in args


@pytest.mark.parametrize("answer", ["{}", '{"data": {"repository": null}}', "[]"])
def test_3814_an_answer_without_deployments_is_refused_not_a_crash(tmp_path: Path, answer: str) -> None:
    hub = OperateGh(WorkflowWriter(tmp_path, "operate", environ=JOB, gh=JobGh(answer)), "CHANGELOG.md")
    with pytest.raises(ShipmillError, match="no readable deployments of production"):
        hub.rollback_marks("production")


# -- a rollback whose run or deployment failed (#3835) ---------------------------------------


def run_ends(rolling: Rolling, conclusion: str, status: str = "completed") -> str:
    """The newest dispatched run moves on; its URL"""
    workflow, ref, newest = rolling.hub.runs[-1]
    url = f"https://github.com/o/demo/actions/runs/{newest.id}"
    rolling.hub.runs[-1] = (workflow, ref, replace(newest, status=status, conclusion=conclusion, url=url))
    return url


def told_of_failure(rolling: Rolling) -> list[str]:
    return [c for c in rolling.hub.comments.get(incident(rolling.repo).number, []) if "failed:" in c]


@pytest.mark.parametrize("deployed", [False, True])
def test_3835_a_failed_rollback_is_said_once_and_a_person_starts_it_again(rolling: Rolling, deployed: bool) -> None:
    rolling.passes()
    if deployed:
        rolling.target_deploys(2, S.IN_PROGRESS, S.FAILURE)
    url = run_ends(rolling, "failure")
    action = rolling.action(10)
    assert "failed" in action and url in action
    assert rolling.recorded() == rolling.said("proposed")
    body = incident(rolling.repo).body
    assert url in body and "**Rollback**: rolled back" not in body
    assert f"-f approve-rollback={rolling.env} -f dry-run=false" in body
    for after in (20, 30, 40):  # shipmill starts none by itself, and says it once
        rolling.passes(after)
    [comment] = told_of_failure(rolling)
    assert url in comment and f"-f approve-rollback={rolling.env}" in comment
    assert len(rolling.hub.dispatched) == 1 and len(rolling.hub.issues) == 1

    rolling.hub.now = minutes(rolling.at + 45)
    approve_rollback(rolling.repo.policy, rolling.hub, rolling.env, dry_run=False)
    assert len(rolling.hub.dispatched) == 2
    assert rolling.recorded() == rolling.said("rolled-back")
    assert "failed" not in incident(rolling.repo).body.split("**Rollback**")[1]
    rolling.passes(50)  # the second run is queued, the first one's failure is old
    assert rolling.recorded() == rolling.said("rolled-back") and len(told_of_failure(rolling)) == 1
    again = run_ends(rolling, "failure")
    for after in (60, 70):
        rolling.passes(after)
    assert rolling.recorded() == rolling.said("proposed")
    assert again in told_of_failure(rolling)[1] and len(told_of_failure(rolling)) == 2
    assert len(rolling.hub.dispatched) == 2


def test_3835_a_deployment_that_failed_counts_though_no_run_of_it_shows(rolling: Rolling) -> None:
    rolling.passes()
    rolling.hub.runs.clear()
    failed = rolling.target_deploys(2, S.IN_PROGRESS, S.ERROR)
    rolling.passes(10)
    assert rolling.recorded() == rolling.said("proposed")
    [comment] = told_of_failure(rolling)
    assert f"deployment {failed} ended in error" in comment


@pytest.mark.parametrize("status", ["queued", "in_progress", "waiting"])
@pytest.mark.parametrize("deployed", [False, True])
def test_3835_a_rollback_still_going_reads_as_rolled_back(rolling: Rolling, status: str, deployed: bool) -> None:
    rolling.passes()
    if deployed:
        rolling.target_deploys(2, S.QUEUED, S.IN_PROGRESS)
    run_ends(rolling, "", status)
    for after in (10, 20):
        assert f"incident #{incident(rolling.repo).number}" in rolling.action(after) or rolling.cause == "compare"
    assert rolling.recorded() == rolling.said("rolled-back")
    assert told_of_failure(rolling) == [] and len(rolling.hub.dispatched) == 1
    with pytest.raises(ShipmillError, match="no open incident proposes a rollback"):
        approve_rollback(rolling.repo.policy, rolling.hub, rolling.env, dry_run=False)


@pytest.mark.parametrize("conclusion", ["cancelled", "timed_out", "startup_failure"])
def test_3835_a_run_that_ended_without_success_failed(rolling: Rolling, conclusion: str) -> None:
    rolling.passes()
    run_ends(rolling, conclusion)
    rolling.passes(10)
    assert rolling.recorded() == rolling.said("proposed")
    assert f"ended in {conclusion}" in told_of_failure(rolling)[0]


def test_3835_a_run_that_succeeded_and_deployed_nothing_here_rolled_nothing_back(rolling: Rolling) -> None:
    rolling.passes()
    run_ends(rolling, "success")
    rolling.passes(10)
    assert rolling.recorded() == rolling.said("proposed")
    assert f"deployed nothing to {rolling.env}" in told_of_failure(rolling)[0]


def test_3835_an_incident_an_older_shipmill_opened_is_read_the_same(rolling: Rolling) -> None:
    """Its body has the pair and none of the paragraphs shipmill rewrites"""
    rolling.passes()
    found = incident(rolling.repo)
    old = releases.incident(
        rolling.env,
        "rolled-back",
        tag=rolling.tag,
        to=rolling.to,
        commit=rolling.commit,
        to_commit=rolling.to_commit,
        cause=rolling.cause,
        text="Checks failed.",
    )
    rolling.hub.issues[found.number] = replace(found, body=old)
    url = run_ends(rolling, "failure")
    for after in (10, 20):
        rolling.passes(after)
    assert rolling.recorded() == rolling.said("proposed")
    assert "Checks failed." in incident(rolling.repo).body
    [comment] = told_of_failure(rolling)
    assert url in comment


@pytest.mark.parametrize("env", ["failing", "pushing"])
def test_3835_a_release_healthy_again_needs_no_second_rollback(request: pytest.FixtureRequest, env: str) -> None:
    repo, http = request.getfixturevalue(env)
    fail_three_times(repo, http)
    repo.github.deploy("production", "v1.0.0", minutes(22), S.IN_PROGRESS, S.FAILURE)
    http.answer(PRODUCTION, "ok")
    run(repo, http, minutes(30))
    found = said(incident(repo).body)
    assert found is not None and found.state == "healthy"
    [comment] = repo.github.comments[incident(repo).number]
    assert "healthy again" in comment


def test_3835_a_rollback_that_failed_before_its_incident_opened_is_proposed(rolling: Rolling) -> None:
    rolling.hub.issues_refused = 1
    rolling.passes()
    url = run_ends(rolling, "failure")
    rolling.passes(10)
    assert rolling.recorded() == rolling.said("proposed")
    assert url in incident(rolling.repo).body
    rolling.passes(20)
    assert len(rolling.hub.dispatched) == 1 and len(rolling.hub.issues) == 1


def test_3835_a_dry_run_says_what_it_would_mark_and_writes_nothing(rolling: Rolling) -> None:
    rolling.passes()
    run_ends(rolling, "failure")
    before = written(rolling.repo)
    done = whole_pass(rolling.repo, rolling.http, minutes(rolling.at + 10), dry_run=True)
    action = {r.environment: r for r in done.reports}[rolling.env].action
    assert "would mark incident" in action and "failed" in action
    assert written(rolling.repo) == before


def test_3835_a_rollback_that_failed_unrecorded_is_said_too(rolling: Rolling) -> None:
    """The pass died between starting it and writing so"""
    rolling.hub.killed = "after"
    with pytest.raises(KeyboardInterrupt):
        rolling.passes()
    assert rolling.recorded() == rolling.said("proposed")
    url = run_ends(rolling, "failure")
    for after in (10, 20, 30):
        rolling.passes(after)
    assert rolling.recorded() == rolling.said("proposed")
    [comment] = told_of_failure(rolling)
    assert url in comment and url in incident(rolling.repo).body
    assert len(rolling.hub.dispatched) == 1


def test_3835_another_environments_failed_run_is_not_a_proposed_rollbacks(failing: tuple[Repo, FakeHttp]) -> None:
    """A shared workflow's run on the target's tag tells nothing of a rollback nobody approved"""
    repo, http = failing
    configure(repo, 'rollback = "propose"\n')
    fail_three_times(repo, http)
    body = incident(repo).body
    failed = StartedRun(
        7, "completed", minutes(25), conclusion="failure", url="https://github.com/o/demo/actions/runs/7"
    )
    repo.github.runs.append(("deploy.yml", "v1.0.0", failed))
    run(repo, http, minutes(30))
    assert incident(repo).body == body and repo.github.comments.get(incident(repo).number, []) == []


@dataclass
class Finishing(Faulty):
    """The rollback's run ends, its deployment made, right after the pass read the deployments"""

    during: Rolling | None = None

    def workflow_runs(self, workflow: str, ref: str) -> list[StartedRun]:
        rolling, self.during = self.during, None
        if rolling is not None:
            rolling.target_deploys(10, S.IN_PROGRESS, S.SUCCESS)
            run_ends(rolling, "success")
        return super().workflow_runs(workflow, ref)


def test_3835_a_rollback_that_succeeds_while_the_pass_reads_did_not_fail(rolling: Rolling) -> None:
    rolling.passes()
    old = rolling.hub
    hub = Finishing(envs=old.envs, statuses=old.statuses, issues=old.issues, labels=old.labels, runs=old.runs)
    rolling.hub = rolling.repo.github = hub
    hub.during = rolling
    rolling.passes(10)
    assert rolling.recorded() == rolling.said("rolled-back") and told_of_failure(rolling) == []


def test_3835_a_late_incident_reads_a_target_that_worked_once_as_rolled_back(rolling: Rolling) -> None:
    rolling.hub.issues_refused = 1
    rolling.passes()
    rolling.target_deploys(2, S.IN_PROGRESS, S.SUCCESS)
    run_ends(rolling, "success")
    rolling.target_deploys(6, S.IN_PROGRESS, S.FAILURE)  # deployed once more, and that failed
    rolling.answers(200)
    rolling.passes(10)
    assert rolling.recorded() == rolling.said("rolled-back")


def test_3835_a_failure_known_when_checks_fail_again_is_said_in_that_comment_alone(rolling: Rolling) -> None:
    """Healthy again on the bad release, then failing again: the failed deployment is still the only rollback"""
    if rolling.cause == "compare":
        pytest.skip("its release passes the health check all along")
    rolling.passes()
    rolling.hub.runs.clear()
    rolling.target_deploys(2, S.IN_PROGRESS, S.FAILURE)
    rolling.answers(200)
    rolling.passes(10)
    assert rolling.recorded() == rolling.said("healthy")
    rolling.answers(503)
    for after in (20, 30, 40, 50, 60):
        rolling.passes(after)
    assert rolling.recorded() == rolling.said("proposed")
    [comment] = told_of_failure(rolling)
    assert "fails its health checks again" in comment and "approve-rollback" in comment
    assert "started already" in comment  # S-125-5's words, for one that failed too
    assert len(rolling.hub.dispatched) == 1


def test_3835_a_run_is_read_with_how_it_ended_and_its_page(tmp_path: Path) -> None:
    page = "https://github.com/o/demo/actions/runs/"
    runs = [
        {"id": 7, "status": "completed", "conclusion": "failure", "created_at": "2026-10-05T00:20:00Z"},
        {"id": 8, "status": "queued", "conclusion": None, "created_at": "2026-10-05T00:21:00Z"},
    ]
    gh = JobGh(json.dumps({"workflow_runs": [{**r, "html_url": f"{page}{r['id']}"} for r in runs]}))
    hub = OperateGh(WorkflowWriter(tmp_path, "operate", environ=JOB, gh=gh), "CHANGELOG.md")
    assert hub.workflow_runs("deploy.yml", "v1.0.0") == [
        StartedRun(8, "queued", minutes(21), url=f"{page}8"),
        StartedRun(7, "completed", minutes(20), conclusion="failure", url=f"{page}7"),
    ]


def test_3835_a_deployment_still_going_is_not_approved_a_second_time(rolling: Rolling) -> None:
    """The incident never learned of the rollback; its run isn't listed yet, its deployment is"""
    rolling.hub.killed = "after"
    with pytest.raises(KeyboardInterrupt):
        rolling.passes()
    rolling.hub.runs.clear()
    shown = rolling.target_deploys(2, S.IN_PROGRESS)
    with pytest.raises(ShipmillError, match=f"already .deployment {shown}."):
        approve_rollback(rolling.repo.policy, rolling.hub, rolling.env, dry_run=False)
    assert len(rolling.hub.dispatched) == 1


def test_3835_a_failure_from_before_the_health_checks_failed_is_said_too(rolling: Rolling) -> None:
    """A rollback for answers that differ starts while the health check passes, and that may fail after it"""
    rolling.passes()
    url = run_ends(rolling, "failure")
    rolling.answers(503)
    rolling.passes(10)
    [comment] = told_of_failure(rolling)
    assert url in comment and rolling.recorded() == rolling.said("proposed")


def test_3835_an_approved_rollback_that_succeeds_while_the_pass_reads_did_not_fail(rolling: Rolling) -> None:
    """The first rollback's deployment failed; the approved one ends, its deployment made, between the reads"""
    rolling.passes()
    rolling.target_deploys(2, S.IN_PROGRESS, S.FAILURE)
    run_ends(rolling, "failure")
    rolling.passes(5)
    assert rolling.recorded() == rolling.said("proposed") and len(told_of_failure(rolling)) == 1
    rolling.hub.now = minutes(rolling.at + 6)
    approve_rollback(rolling.repo.policy, rolling.hub, rolling.env, dry_run=False)
    old = rolling.hub
    hub = Finishing(
        envs=old.envs,
        statuses=old.statuses,
        issues=old.issues,
        labels=old.labels,
        runs=old.runs,
        comments=old.comments,
        dispatched=old.dispatched,
    )
    rolling.hub = rolling.repo.github = hub
    hub.during = rolling
    rolling.passes(10)
    assert rolling.recorded() == rolling.said("rolled-back") and len(told_of_failure(rolling)) == 1
