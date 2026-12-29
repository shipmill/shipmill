"""shipmill operate on a push environment (spec 125, #2316): its deploy workflow runs on a
push, so its deployment is a commit; health is checked and recorded as for a tagged one, and
nothing is promoted to it or caught up"""

import dataclasses
import datetime as dt

import pytest

from shipmill.commands import operate as operate_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.deployment import STATUS_PREFIX, DeploymentState
from shipmill.ops.operate_approve import PUSH_RELEASE, approve
from shipmill.reconcile.operate_pass import summary

from .conftest import POLICY, T0, Repo
from .moved_commands import command
from .test_operate import FakeHttp, minutes, run, tag

S = DeploymentState
HEALTH = "https://example.com/health"
SHA = "1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b"
PUSH = f"""
[environments.production]
deploy = "push"
workflow = "deploy.yml"
health = "{HEALTH}"
"""


@pytest.fixture
def pushed(repo: Repo) -> tuple[Repo, FakeHttp]:
    """production deploys each push to main; its current deployment is SHA, healthy"""
    repo.write(repo.policy_file, POLICY + PUSH)
    tag(repo, "v1.1.0", minutes(-60))  # a release exists: a push environment takes none of it
    number = repo.github.deploy("production", "main", minutes(-1), S.IN_PROGRESS, S.SUCCESS)
    [deployment] = repo.github.envs["production"]
    assert deployment.id == number
    repo.github.envs["production"] = [dataclasses.replace(deployment, sha=SHA)]
    http = FakeHttp()
    http.answer(HEALTH, '{"status": "ok"}')
    return repo, http


def writes(repo: Repo) -> list[tuple[DeploymentState, str]]:
    return [(state, description) for _, state, description in repo.github.status_writes]


def test_s125_2_a_push_environment_is_checked_and_named_by_its_ref_and_sha(pushed: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushed
    found = run(repo, http, minutes(5))["production"]
    assert (found.tag, found.health) == ("main@1a2b3c4", "healthy (HTTP 200)")
    assert "names no release tag" not in found.action
    assert (HEALTH, 10.0) in http.asked
    assert writes(repo) == []  # its latest status is success already, as for a tagged environment
    table = summary(list(run(repo, http, minutes(10)).values()), dry_run=False)
    assert "| production | main@1a2b3c4 | healthy (HTTP 200) |" in table


def test_s125_2_a_health_body_naming_another_version_still_reads_healthy(pushed: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushed
    http.answer(HEALTH, '{"version": "0.0.1"}')  # a push deploy has no release version to name
    assert run(repo, http, minutes(5))["production"].health == "healthy (HTTP 200)"


def test_s125_3_failed_checks_write_one_failure_per_run_until_rollback_after(pushed: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushed
    http.answer(HEALTH, "down", status=503)
    reports = [run(repo, http, minutes(at))["production"] for at in (0, 10, 20, 30)]
    failure = (S.FAILURE, f"{STATUS_PREFIX}: HTTP 503")
    assert writes(repo) == [failure, failure, failure]  # rollback_after = 3, then no more
    assert reports[1].health.startswith("unhealthy: HTTP 503, failing for 10 min, 2 of 3 failed checks")
    assert "incident" not in reports[1].action
    # at rollback_after one incident opens (#2317); with no earlier commit, nothing is started
    assert "opened incident" in reports[2].action and "open (failing)" in reports[3].action
    assert len(repo.github.issues) == 1 and repo.github.dispatched == []
    http.answer(HEALTH, "ok")
    assert run(repo, http, minutes(40))["production"].health == "healthy (HTTP 200)"
    assert writes(repo)[-1] == (S.SUCCESS, f"{STATUS_PREFIX}: healthy")


def test_s125_10_nothing_is_promoted_to_a_push_environment_or_caught_up(pushed: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushed
    repo.write(repo.policy_file, POLICY + PUSH + '\n[autonomy]\ndeploy.production = "propose"\n')
    found = run(repo, http, minutes(120))["production"]
    assert PUSH_RELEASE in found.action
    assert repo.github.dispatched == [] and repo.github.issues == {}
    with pytest.raises(ShipmillError, match=f"production {PUSH_RELEASE}"):
        approve(repo.policy, repo.github, "production", dry_run=False)


def test_s125_10_cli_approve_on_a_push_environment_exits_2(pushed: tuple[Repo, FakeHttp]) -> None:
    repo, http = pushed
    argv = ["--repo", str(repo.root), "--approve", "production"]
    done = command(operate_command, *argv, environ={}, hub=repo.github, http=http)
    assert (done.code, done.out) == (2, "")
    assert done.err.startswith(f"shipmill: production {PUSH_RELEASE}")
    assert repo.github.dispatched == [] and repo.github.issues == {}


STAGING = "https://staging.example.com/health"
TAGGED = f"""
[environments.staging]
lane = "rc"
workflow = "deploy.yml"
health = "{STAGING}"
"""


def test_s125_11_a_tag_environment_on_a_branch_ref_says_to_set_deploy_push(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + TAGGED)
    tag(repo, "v1.1.0rc1", minutes(-60))
    repo.github.deploy("staging", "main", minutes(-1), S.IN_PROGRESS, S.SUCCESS)
    http = FakeHttp()
    found = run(repo, http, minutes(5))["staging"]
    assert found.action == (
        "deployment ref 'main' names no release tag; set deploy = \"push\" in [environments.staging] if its"
        " workflow deploys on push"
    )
    assert (found.tag, found.health) == ("main", "not checked")
    assert http.asked == [] and repo.github.status_writes == []


def test_s125_11_a_sha_ref_with_no_release_tag_keeps_its_report(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + TAGGED)
    tag(repo, "v1.1.0rc1", minutes(-60))
    repo.github.deploy("staging", SHA, T0 - dt.timedelta(minutes=1), S.IN_PROGRESS, S.SUCCESS)
    found = run(repo, FakeHttp(), minutes(5))["staging"]
    assert found.action == f"deployment ref {SHA!r} names no release tag"
