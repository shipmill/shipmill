"""`shipmill ruleset` (S-054-17): the create-ruleset body that protects the default branch and
lets the App land"""

import json
import re
from pathlib import Path

import pytest

from shipmill.commands.ruleset import read
from shipmill.domain.release.branch_ruleset import RELEASE_BRANCHES

from .conftest import POLICY, Repo
from .moved_commands import ran
from .settings_files import settings_at

ROOT = Path(__file__).resolve().parents[1]
APP = 42
WITH_APP = POLICY + f'\n[agents]\nprompt = "/t"\napp_id = {APP}\n'
CALLER = """\
jobs:
  prepare:
    uses: ./.github/workflows/prepare.yml
  ci:
    needs: prepare
    uses: ./.github/workflows/ci.yml # the release commit's CI
    with:
      ref: v1
  land:
    uses: ./.github/workflows/land.yml
"""
CI = """\
name: CI
on:
  pull_request:
  workflow_call:
    inputs:
      ref:
        type: string

jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - name: not a job name
        run: true
  lint:
    name: "Lint"  # a plain name
    runs-on: ubuntu-latest
    steps:
      - run: true
"""


def printed(repo: Repo, config: str = WITH_APP, ci: str = CI) -> dict[str, object]:
    repo.write(repo.policy_file, config)
    repo.write(".github/workflows/release.yml", CALLER)
    repo.write(".github/workflows/ci.yml", ci)
    done = ran("--repo", str(repo.root), "ruleset")
    assert (done.code, done.err) == (0, "")
    assert ran("ruleset", "--repo", str(repo.root), "--json").out == done.out  # one document in either form
    body = json.loads(done.out)
    assert isinstance(body, dict)
    return body


def refused(repo: Repo, needle: str) -> None:
    """Exit 2 with one line on stderr alone: gh reads stdout"""
    done = ran("--repo", str(repo.root), "ruleset")
    assert (done.code, done.out) == (2, "")
    assert re.fullmatch(f"shipmill: .*{needle}.*\n", done.err), done.err


def test_s054_17_the_body_protects_the_default_branch_and_lets_the_app_land(repo: Repo) -> None:
    assert printed(repo) == {
        "name": "shipmill: protected default branch",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH", "refs/heads/release/*"], "exclude": []}},
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 0,
                    "dismiss_stale_reviews_on_push": False,
                    "require_code_owner_review": False,
                    "require_last_push_approval": False,
                    "required_review_thread_resolution": False,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "required_status_checks": [{"context": "checks"}, {"context": "Lint"}],
                },
            },
        ],
        "bypass_actors": [{"actor_id": APP, "actor_type": "Integration", "bypass_mode": "always"}],
    }


def test_s054_17_without_a_hotfix_lane_only_the_default_branch(repo: Repo) -> None:
    config = WITH_APP.replace("[lanes.hotfix]\ngithub_release = true\n", "")
    body = printed(repo, config)
    assert body["conditions"] == {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}


def test_s054_17_without_app_id_it_exits_2_naming_the_key(repo: Repo) -> None:
    repo.write(".github/workflows/release.yml", CALLER)
    repo.write(".github/workflows/ci.yml", CI)
    refused(repo, r"\[agents\] app_id")


# proves: S-054-17
@pytest.mark.parametrize(
    ("ci", "needle"),
    [
        (
            CI.replace(
                "    runs-on: ubuntu-latest\n    steps:\n      - name",
                "    strategy:\n      matrix: {}\n    steps:\n      - name",
            ),
            "job checks",
        ),
        (CI.replace('name: "Lint"', "name: ${{ matrix.os }}"), "job lint"),
        ("name: CI\non: pull_request\n", "has no jobs"),
    ],
)
def test_a_ci_whose_check_names_its_text_doesnt_tell_is_refused(repo: Repo, ci: str, needle: str) -> None:
    repo.write(repo.policy_file, WITH_APP)
    repo.write(".github/workflows/release.yml", CALLER)
    repo.write(".github/workflows/ci.yml", ci)
    refused(repo, needle)


def test_a_quoted_name_keeps_its_hash(repo: Repo) -> None:
    body = printed(repo, ci=CI.replace('name: "Lint"  # a plain name', 'name: "Lint #1"  # a comment'))
    rules = body["rules"]
    assert isinstance(rules, list)
    assert rules[3]["parameters"]["required_status_checks"] == [{"context": "checks"}, {"context": "Lint #1"}]


def test_s054_20_this_repositorys_ruleset_requires_check_and_lets_only_the_app_past() -> None:
    """This repository's half of S-054-20, from its own files: the ruleset shipmill prints for
    it requires a pull request and the `check` context (ci.yml's job; the criterion says
    `checks`) with the jobs that run the suite's other groups (#2510), with the App releases
    land as ([release] app_id, spec 172) as its only bypass actor. That its release workflow opts
    in (`land-environment: shipmill-release`, `secrets: inherit`) and move-major-tag.yml's default
    follows it is pinned in test_land_environment.py and test_move_major_tag_app.py. The live
    half, a release with no person and a push the rules refuse, is in the spec's Verification
    (#1180, #1082)"""
    policy = settings_at(ROOT / ".github" / "shipmill.toml")
    assert policy.agents is not None and policy.release_app_id not in (None, policy.agents.app_id)
    body = read(ROOT).body
    assert body["conditions"] == {"ref_name": {"include": ["~DEFAULT_BRANCH", RELEASE_BRANCHES], "exclude": []}}
    rules = {rule["type"]: rule.get("parameters") for rule in body["rules"]}
    assert set(rules) == {"deletion", "non_fast_forward", "pull_request", "required_status_checks"}
    assert rules["required_status_checks"]["required_status_checks"] == [
        {"context": name} for name in ("check", "pytest-2", "pytest-3", "pytest-4")
    ]
    assert body["bypass_actors"] == [
        {"actor_id": policy.release_app_id, "actor_type": "Integration", "bypass_mode": "always"}
    ]


def test_a_release_workflow_without_one_ci_call_is_refused(repo: Repo) -> None:
    repo.write(repo.policy_file, WITH_APP)
    repo.write(
        ".github/workflows/release.yml", CALLER.replace("./.github/workflows/ci.yml", "o/r/.github/workflows/ci.yml@v1")
    )
    refused(repo, "must call one local CI workflow .*; it calls none")


def test_a_ci_indented_by_four_and_a_quoted_job_id_name_their_checks(repo: Repo) -> None:
    """The one reader takes the forms GitHub does: `jobs` once took two spaces alone"""
    ci = "on: pull_request\njobs:\n    checks:\n        steps: []\n    'lint':\n        name: Lint\n        steps: []\n"
    rules = printed(repo, ci=ci)["rules"]
    assert isinstance(rules, list)
    assert rules[3]["parameters"]["required_status_checks"] == [{"context": "checks"}, {"context": "Lint"}]
