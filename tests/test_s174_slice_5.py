"""Spec 174, slice 5: `operate` in v2's commands: its pass, its approvals, its report, and whose token makes
each of its writes"""

import importlib.util
import json
import re
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import commands
from shipmill.commands import operate
from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks.agent_marker import PAIR
from shipmill.forge.operate_gh import OperateGh
from shipmill.forge.workflow_writer import WorkflowWriter

from .conftest import FakeGitHub, Repo
from .moved_commands import Ran, command
from .test_downstream_start import JOB, TOKEN
from .test_operate import (
    BAD,
    BRANCH,
    GOOD,
    PRODUCTION,
    FakeHttp,
    RefusingBranch,
    configure,
    fail_three_times,
    failing,
    minutes,
    pushing,
    run,
    setup,
)

__all__ = ["failing", "pushing", "setup"]  # test_operate's fixtures, used here by name

APP_TOKEN = "ghs_the-apps-own"
PROPOSE = 'deploy.production = "propose"\n'
BOTH = {operate.PROPOSAL_TOKEN: APP_TOKEN, operate.DISPATCH_TOKEN: APP_TOKEN}


@dataclass
class HubGh:
    """gh answering operate's reads from a FakeGitHub, and keeping each write with the token that made it"""

    github: FakeGitHub
    writes: list[tuple[str, str, str]] = field(default_factory=list)  # the token, the write's words, its body

    def __call__(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        said = self._read(args)
        if said is None:
            self.writes.append((env["GH_TOKEN"], " ".join(args), stdin or ""))
            said = json.dumps({"number": 41})
        return subprocess.CompletedProcess(args, 0, said, "")

    def _read(self, args: list[str]) -> str | None:
        words = " ".join(args)
        if words.startswith("label list"):
            return json.dumps([{"name": "incident"}, {"name": "shipmill-proposal"}])
        if words.startswith("issue list"):
            named = args[args.index("--label") + 1] if "--label" in args else None
            found = self.github.issues.values() if named is None else self.github.labelled_issues(named)
            fields = [
                {
                    "number": i.number,
                    "title": i.title,
                    "body": i.body,
                    "author": {"login": "app/github-actions"},
                    "state": "CLOSED" if i.closed else "OPEN",
                    "closedAt": None if i.closed_at is None else i.closed_at.isoformat(),
                }
                for i in found
                if "all" in args or not i.closed
            ]
            return json.dumps(fields)
        if args[:2] == ["api", "graphql"]:  # the marks of rollbacks with no incident (#3814): none here
            return json.dumps({"data": {"repository": {"deployments": {"nodes": []}}}})
        if args[:3] != ["api", "-X", "GET"]:
            return None
        if statuses := re.search(r"/deployments/(\d+)/statuses", args[3]):
            return json.dumps(
                [
                    {
                        "id": s.id,
                        "state": s.state,
                        "created_at": s.created_at.isoformat(),
                        "description": s.description,
                        "environment_url": s.environment_url,
                    }
                    for s in self.github.deployment_statuses(int(statuses[1]))
                ]
            )
        if args[3].endswith("/deployments"):
            environment = args[5].removeprefix("environment=")
            return json.dumps(
                [
                    {"id": d.id, "ref": d.ref, "sha": d.sha, "created_at": d.created_at.isoformat()}
                    for d in self.github.deployments(environment)
                ]
            )
        assert args[3].endswith("/runs"), words
        return json.dumps({"workflow_runs": []})

    def by(self, token: str) -> list[str]:
        """The writes this token made: the API's method and route, else gh's words"""
        found = (words for made_by, words, _ in self.writes if made_by == token)
        return [re.sub(r" -[fF] .*| --input -", "", words) for words in found]


def passed(repo: Repo, gh: HubGh, http: FakeHttp | None, *argv: str, **more: str) -> Ran:
    """`shipmill operate <argv>` in operate.yml's job, GitHub answered by gh, with more variables set"""
    return command(operate, "--repo", str(repo.root), *argv, environ={**JOB, **more}, gh=gh, http=http)


def at(minute: int) -> tuple[str, str]:
    return "--now", minutes(minute).isoformat()


# -- S-174-12 ------------------------------------------------------------------------------------


def test_s174_12_operate_runs_from_v2_and_the_old_module_is_gone() -> None:
    assert ("operate",) in commands.MOVED
    assert importlib.util.find_spec("shipmill.operate") is None


@pytest.mark.parametrize("tty", [False, True])
def test_s174_12_the_report_is_printed_and_appended_to_the_step_summary(
    setup: tuple[Repo, FakeHttp], tmp_path: Path, tty: bool
) -> None:
    repo, http = setup
    summary = tmp_path / "summary.md"
    summary.write_text("before\n", encoding="utf-8")
    environ = {"GITHUB_STEP_SUMMARY": str(summary)}
    argv = ["--repo", str(repo.root), *at(5)]
    done = command(operate, *argv, tty=tty, environ=environ, hub=repo.github, http=http)
    assert (done.code, done.err) == (0, "")
    assert done.out.startswith("### shipmill operate\n\n| Environment | Tag | Health | Action |\n")
    assert done.out.endswith("|\n")
    assert summary.read_text(encoding="utf-8") == f"before\n{done.out}"


def test_s174_12_a_repository_without_environments_says_so(repo: Repo) -> None:
    done = command(operate, "--repo", str(repo.root), environ={}, hub=repo.github, http=FakeHttp())
    assert (done.code, done.out) == (0, "No [environments] in the config: nothing to operate.\n")


def test_s174_12_a_rollback_that_did_not_start_exits_2_after_the_report(
    pushing: tuple[Repo, FakeHttp], tmp_path: Path
) -> None:
    repo, http = pushing
    refusing = RefusingBranch(envs=repo.github.envs, statuses=repo.github.statuses)
    repo.github = refusing
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    refusing.now = minutes(20)
    summary = tmp_path / "summary.md"
    argv = ["--repo", str(repo.root), *at(20), "--step-summary", str(summary)]
    done = command(operate, *argv, environ={}, hub=refusing, http=http)
    assert (done.code, done.err) == (2, "")
    *report, refused = done.out.splitlines()
    assert refused.startswith("shipmill: production: rollback not started: gh api -X PATCH failed")
    assert summary.read_text(encoding="utf-8").splitlines() == report
    assert report[-1].startswith("| production |") and "rollback not started" in report[-1]


@pytest.mark.parametrize("option", ["--approve", "--approve-rollback"])
def test_s174_12_an_approval_refused_is_one_line_with_exit_2(setup: tuple[Repo, FakeHttp], option: str) -> None:
    repo, http = setup
    argv = ["--repo", str(repo.root), option, "qa"]
    done = command(operate, *argv, environ={}, hub=repo.github, http=http)
    assert (done.code, done.out) == (2, "")
    assert done.err.startswith("shipmill: no environment 'qa'") and done.err.count("\n") == 1


# -- S-174-13 ------------------------------------------------------------------------------------


def test_s174_13_a_proposal_is_opened_as_the_app_and_the_status_as_the_workflow(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    configure(repo, PROPOSE)
    http.answer(PRODUCTION, "down", status=503)  # a failed check writes a health status too
    gh = HubGh(repo.github)
    assert passed(repo, gh, http, *at(61), **BOTH).code == 0
    assert gh.by(APP_TOKEN) == ["api repos/{owner}/{repo}/issues"]
    [(_, words, body)] = [w for w in gh.writes if w[0] == APP_TOKEN]
    assert "labels[]=shipmill-proposal" in words and PAIR in body
    statuses = gh.by(TOKEN)
    assert statuses and all(re.fullmatch(r"api -X POST \S+/deployments/\d+/statuses", w) for w in statuses)


def test_s174_13_a_deploy_is_started_as_the_app(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    http.answer(PRODUCTION, "down", status=503)
    gh = HubGh(repo.github)
    assert passed(repo, gh, http, *at(61), **{operate.DISPATCH_TOKEN: APP_TOKEN}).code == 0
    assert gh.by(APP_TOKEN) == ["workflow run deploy.yml --ref v1.1.0rc1"]
    [status] = gh.by(TOKEN)
    assert status.endswith("/statuses")


def test_s174_13_a_rollbacks_branch_is_moved_as_the_app_and_its_incident_opened_as_the_workflow(
    pushing: tuple[Repo, FakeHttp],
) -> None:
    repo, http = pushing
    run(repo, http, minutes(0))
    run(repo, http, minutes(10))
    gh = HubGh(repo.github)
    done = passed(repo, gh, http, *at(20), **BOTH)
    assert done.code == 0, done
    moved, started = gh.by(APP_TOKEN)
    assert moved == f"api -X PATCH repos/{{owner}}/{{repo}}/git/refs/heads/{BRANCH}"
    assert started == f"workflow run deploy.yml --ref {BRANCH}"
    [body] = [body for _, words, body in gh.writes if "PATCH" in words]
    assert json.loads(body) == {"sha": GOOD, "force": True}
    assert "api repos/{owner}/{repo}/issues" in gh.by(TOKEN)
    assert BAD in next(body for _, words, body in gh.writes if words.startswith("api repos/{owner}/{repo}/issues"))


@pytest.mark.parametrize("empty", [{}, dict.fromkeys(BOTH, "")])
def test_s174_13_without_the_apps_token_the_workflows_makes_every_write(
    setup: tuple[Repo, FakeHttp], empty: dict[str, str]
) -> None:
    repo, http = setup
    gh = HubGh(repo.github)
    assert passed(repo, gh, http, *at(61), **empty).code == 0
    assert {token for token, _, _ in gh.writes} == {TOKEN}
    assert "workflow run deploy.yml --ref v1.1.0rc1" in gh.by(TOKEN)


def test_s174_13_each_token_does_its_own_writes_alone(setup: tuple[Repo, FakeHttp]) -> None:
    """An operate.yml that mints the proposal's token without `actions: write` starts deploys as before"""
    repo, http = setup
    gh = HubGh(repo.github)
    assert passed(repo, gh, http, *at(61), **{operate.PROPOSAL_TOKEN: APP_TOKEN}).code == 0
    assert gh.by(APP_TOKEN) == []
    assert "workflow run deploy.yml --ref v1.1.0rc1" in gh.by(TOKEN)


def test_s174_13_an_approved_rollback_starts_as_the_app_and_is_noted_as_the_workflow(
    failing: tuple[Repo, FakeHttp],
) -> None:
    repo, http = failing
    configure(repo, 'rollback = "propose"\n')
    fail_three_times(repo, http)
    gh = HubGh(repo.github)
    done = passed(repo, gh, None, "--approve-rollback", "production", **BOTH)
    assert done.code == 0, done
    assert gh.by(APP_TOKEN) == ["workflow run deploy.yml --ref v1.0.0"]
    assert gh.by(TOKEN) and not any(w.startswith("workflow run") for w in gh.by(TOKEN))


@pytest.mark.parametrize("environ", [{}, {"GH_TOKEN": "ghp_a-persons"}, {**JOB, "CLAUDECODE": "1"}])
def test_s174_13_outside_the_workflows_job_only_a_dry_run_works(
    setup: tuple[Repo, FakeHttp], environ: dict[str, str]
) -> None:
    repo, http = setup
    gh = HubGh(repo.github)
    argv = ["--repo", str(repo.root), *at(61)]
    done = command(operate, *argv, environ=environ, gh=gh, http=http)
    assert (done.code, done.out) == (2, "") and "a workflow's own token" in done.err
    assert gh.writes == [] and http.asked == []
    dry = command(operate, *argv, "--dry-run", environ={**environ, **BOTH}, gh=gh, http=http)
    assert dry.code == 0 and "would dispatch deploy.yml with v1.1.0rc1" in dry.out
    assert gh.writes == []


def test_s174_13_a_refused_app_never_falls_back_to_the_workflows_token(setup: tuple[Repo, FakeHttp]) -> None:
    repo, http = setup
    answers = HubGh(repo.github)

    def gh(args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        if env["GH_TOKEN"] == APP_TOKEN:
            return subprocess.CompletedProcess(args, 1, "", "HTTP 403: Resource not accessible by integration")
        return answers(args, env, stdin)

    environ = {**JOB, operate.DISPATCH_TOKEN: APP_TOKEN}
    done = command(operate, "--repo", str(repo.root), *at(61), environ=environ, gh=gh, http=http)
    assert done.code == 2 and "Actions: write on this repository" in done.out
    assert not any(w.startswith("workflow run") for w in answers.by(TOKEN))


def test_an_unreadable_answer_is_refused(repo: Repo) -> None:
    def gh(args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, "<html>", "")

    hub = OperateGh(WorkflowWriter(repo.root, "operate", environ=JOB, gh=gh), "CHANGELOG.md")
    with pytest.raises(ShipmillError, match="printed no JSON"):
        hub.deployments("staging")
