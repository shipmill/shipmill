"""Spec 125, #2318: doctor reads a push environment's workflow by its own contract (a job
with environment:, a push trigger, workflow_dispatch with an environment input; no tag input
or ref guard) and asks for contents: write on the operate caller only where a push
environment sets health (D-9); operate.yml mints the App's token with contents: write only
then; release-lanes.md documents the key, the workflow, and the rollback branch"""

from pathlib import Path

import pytest

from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.policy.callers import operate_caller_text

from .conftest import POLICY, Repo
from .connecting import init_operate
from .doctoring import doctor
from .test_compare_docs import folded, section
from .test_operate_app import PEM, _bash, _checkout

HEALTH = "https://example.com/health"
PUSH = f"""
[environments.production]
deploy = "push"
workflow = "deploy.yml"
health = "{HEALTH}"
"""
ON = """\
on:
  push:
    branches: [main]
  workflow_dispatch:
    inputs:
      environment:
        type: string
        required: true
"""
JOBS = """\
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: ${{ inputs.environment || 'production' }}
    steps:
      - uses: actions/checkout@v7
  operate:
    needs: deploy
    runs-on: ubuntu-latest
    permissions:
      actions: write
    steps:
      - run: gh workflow run operate.yml -f dry-run=false
"""
STARTS = "starts operate.yml after the deploy"
BRANCH = "for a rollback on shipmill/rollback/production"


def rows(repo: Repo) -> dict[str, tuple[str, str]]:
    return {c.name: (c.status, c.detail) for c in doctor(repo.root, repo.github)}


def environment(repo: Repo, workflow: str, config: str = PUSH) -> tuple[str, str]:
    repo.write(repo.policy_file, POLICY + config)
    repo.write(".github/workflows/deploy.yml", workflow)
    return rows(repo)["environment"]


def test_s125_13_a_push_workflow_passes_without_a_tag_input_or_a_ref_guard(repo: Repo) -> None:
    assert environment(repo, ON + JOBS) == (
        "PASS",
        f"deploy.yml (production) deploys on push; runs on workflow_dispatch with an 'environment' input {BRANCH};"
        f" {STARTS}",
    )


@pytest.mark.parametrize(
    "on",
    [
        "on: [push, workflow_dispatch]\n",
        "on:\n  - push\n  - workflow_dispatch\n",
        '"on":\n  push:\n  workflow_dispatch:\n',
        "on:\n- push\n- workflow_dispatch\n",  # a block list at the key's own indent
        "on:\n# deploys each push\n  push:\n  workflow_dispatch:\n",  # a comment at column 0 inside the block
    ],
)
def test_s125_13_the_push_trigger_reads_in_each_form(repo: Repo, on: str) -> None:
    status, detail = environment(repo, on + JOBS)
    assert detail.startswith("deploy.yml (production) deploys on push")
    assert "push trigger" not in detail
    assert status == "WARN" and "so a rollback can't start" in detail  # no environment input in these forms


def test_s125_13_without_a_job_setting_environment_it_fails(repo: Repo) -> None:
    jobs = JOBS.replace("    environment: ${{ inputs.environment || 'production' }}\n", "")
    assert environment(repo, ON + jobs) == (
        "FAIL",
        "deploy.yml (production) lacks a job with environment: (GitHub records a deployment only then)",
    )


def test_s125_13_without_a_push_trigger_it_warns(repo: Repo) -> None:
    status, detail = environment(repo, ON.replace("  push:\n    branches: [main]\n", "") + JOBS)
    assert status == "WARN"
    assert detail == (
        f"deploy.yml (production) has a job with environment:; runs on workflow_dispatch with an 'environment'"
        f" input {BRANCH}; {STARTS}, but it has no push trigger, so a push to the default branch doesn't deploy it"
        ' (deploy = "push")'
    )


@pytest.mark.parametrize(
    "on",
    [
        "on:\n  push:\n    branches: [main]\n",  # no workflow_dispatch
        "on:\n  push:\n  workflow_dispatch:\n",  # workflow_dispatch with no environment input
        "on:\n  push:\n  workflow_dispatch:\n    inputs:\n      tag:\n        type: string\n",
    ],
)
def test_s125_13_without_dispatch_taking_the_environment_it_warns_that_rollback_cant_start(repo: Repo, on: str) -> None:
    assert environment(repo, on + JOBS) == (
        "WARN",
        f"deploy.yml (production) deploys on push; {STARTS}, but it doesn't run on workflow_dispatch with an"
        " 'environment' input, so a rollback can't start: operate moves shipmill/rollback/production to the commit"
        " to redeploy and runs the workflow there with -f environment=production",
    )


def test_s125_13_a_tag_environment_still_asks_for_the_tag_input(repo: Repo) -> None:
    tagged = PUSH.replace('deploy = "push"', 'lane = "rc"')
    status, detail = environment(repo, ON + JOBS, tagged)
    assert (status, detail) == ("FAIL", "deploy.yml (production) lacks the 'tag' input")


def test_s125_13_the_operate_row_asks_for_contents_write_only_where_a_push_environment_sets_health(
    repo: Repo,
) -> None:
    repo.write(".github/workflows/deploy.yml", ON + JOBS)
    init_operate(repo.root, force=False)
    caller = operate_caller_text()
    assert "      contents: read" in caller
    lacks = ("WARN", f"the job in {OPERATE_CALLER} that calls operate.yml lacks contents: write")

    repo.write(repo.policy_file, POLICY + PUSH)
    assert rows(repo)["operate"] == lacks
    repo.write(str(OPERATE_CALLER), caller.replace("      contents: read", "      contents: write"))
    status, detail = rows(repo)["operate"]
    assert status == "PASS"
    assert detail.startswith(
        f"{OPERATE_CALLER} runs shipmill operate with deployments, actions, issues, contents: write"
    )

    # D-9: a push environment without health, or a tag environment with health, asks for no contents: write
    repo.write(str(OPERATE_CALLER), caller)
    repo.write(repo.policy_file, POLICY + PUSH.replace(f'health = "{HEALTH}"\n', ""))
    assert "operate" not in rows(repo)  # nothing operate watches there
    repo.write(repo.policy_file, POLICY + PUSH.replace('deploy = "push"', 'lane = "rc"'))
    status, detail = rows(repo)["operate"]
    assert status == "PASS" and "contents" not in detail


@pytest.mark.parametrize(
    ("environments", "contents"),
    [
        (PUSH, "write"),
        (PUSH.replace(f'health = "{HEALTH}"\n', ""), "read"),  # a push environment without health
        (PUSH.replace('deploy = "push"', 'lane = "rc"'), "read"),  # a tag environment with health
        ("", "read"),  # no [environments]
    ],
)
def test_init_operate_grants_contents_write_only_where_a_push_environment_sets_health(
    repo: Repo, environments: str, contents: str
) -> None:
    """#2323: init --operate writes the grant doctor's operate row asks for, so the row passes
    right after init; every other config keeps the caller byte for byte (D-9)"""
    repo.write(".github/workflows/deploy.yml", ON + JOBS)
    repo.write(repo.policy_file, POLICY + environments)
    init_operate(repo.root, force=False)
    written = (repo.root / OPERATE_CALLER).read_text(encoding="utf-8")
    row = rows(repo).get("operate")
    if contents == "read":
        assert written == operate_caller_text()
        assert row is None or row[0] == "PASS", row
    else:
        assert "      contents: write # moves shipmill/rollback/<env> for a push environment's rollback\n" in written
        assert "contents: read # the config" not in written
        assert row is not None and row[0] == "PASS", row
        assert row[1].startswith(f"{OPERATE_CALLER} runs shipmill operate with deployments, actions, issues, contents")


@pytest.mark.parametrize(
    ("environments", "contents"),
    [
        (PUSH, True),
        (PUSH.replace(f'health = "{HEALTH}"\n', ""), False),  # a push environment without health
        (PUSH.replace('deploy = "push"', 'lane = "rc"'), False),  # a tag environment with health
        ("", False),
    ],
)
def test_s125_13_operate_yml_mints_contents_write_only_where_a_push_environment_sets_health(
    tmp_path: Path, environments: str, contents: bool
) -> None:
    config = "[agents]\napp_id = 42\n" + environments
    proc = _bash(tmp_path, _checkout(tmp_path, config), {"KEY": PEM})
    assert proc.returncode == 0, proc.stderr
    argv = (tmp_path / "argv").read_text().splitlines()
    asked = [argv[i + 1] for i, a in enumerate(argv) if a == "--permission"]
    assert asked == ["issues=write", "actions=write", *(["contents=write"] if contents else [])]


def test_s125_13_a_failed_mint_names_contents_write_where_it_was_asked(tmp_path: Path) -> None:
    proc = _bash(tmp_path, _checkout(tmp_path, "[agents]\napp_id = 42\n" + PUSH), {"KEY": PEM}, exit_code=2)
    assert proc.returncode == 1
    assert (
        "Issues: write and Actions: write, and Contents: write for a push environment's rollback branch" in proc.stdout
    )


def test_s125_14_release_lanes_documents_a_push_environment() -> None:
    doc = folded("docs", "release-lanes.md")
    environments = section(doc, "### Environments")
    assert 'deploy = "push"' in environments
    assert "on: push: branches: [main] workflow_dispatch: inputs: environment:" in environments
    assert "`workflow_dispatch` with an `environment` input" in environments
    assert "It takes no `tag` input and needs no ref guard" in environments
    assert "`shipmill/rollback/<env>`" in environments
    assert "--ref shipmill/rollback/<env> -f environment=<env>" in environments
    assert "the deployment branch rule `shipmill/rollback/*`" in environments
    assert "-f name='shipmill/rollback/*' -f type=branch" in environments
    assert "An unfiltered `on: push` deploys the rollback branch's push as well" in environments
    operate = section(doc, "### Operate: health, bake, promotion, and rollback")
    assert "A push environment that sets `health` needs `contents: write`" in operate
    assert "contents: write # moves shipmill/rollback/<env>" in operate
    assert "with `contents: write` too where a [push environment](#environments) sets `health`" in operate
