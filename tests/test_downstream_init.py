"""Spec 032: `shipmill init --downstream` writes the library's downstream caller"""

import shutil
import subprocess
import sys

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.caller import DOWNSTREAM_CALLER
from shipmill.policy.callers import downstream_caller_text, major_tag
from shipmill.policy.table import CONFIG_PATH

from .conftest import POLICY, Repo
from .connecting import init_downstream, main

SECTION = (
    "\n[downstream]\napp_id = 123456\n\n[downstream.consumer-app]\n"
    'repo = "example-org/consumer-app"\nworkflow = "library-tests.yml"\n'
)
CALLER_BODY = """on:
  pull_request_target:
    types: [opened, synchronize, reopened]
  workflow_dispatch:
    inputs:
      pr: {description: "pull request to test", required: true, type: number}
      sha: {description: "the head SHA you read; the run refuses any other", required: true, type: string}
      collect: {description: "set by shipmill: the head SHA to collect results for", type: string, default: ""}
permissions:
  actions: write          # start this workflow's collect run
  checks: write           # write one check per downstream on the pull request's head
  contents: read
  pull-requests: read
jobs:
  downstream:
    uses: shipmill/shipmill/.github/workflows/downstream.yml@MAJOR
    with:
      pr: ${{ github.event.pull_request.number || inputs.pr }}
      sha: ${{ inputs.sha }}
      collect: ${{ inputs.collect }}
    secrets:
      downstream-key: ${{ secrets.SHIPMILL_DOWNSTREAM_KEY }}
""".replace("@MAJOR", f"@{major_tag()}")


def _with_downstream(repo: Repo) -> None:
    repo.write(str(CONFIG_PATH), POLICY + SECTION)
    repo.git.run("commit", "-q", "-am", "Add [downstream]")


def _changed(repo: Repo) -> list[str]:
    return repo.git.run("status", "--porcelain", "--untracked-files=all").splitlines()


def test_s032_3_init_downstream_writes_only_the_caller_the_spec_names(repo: Repo) -> None:
    _with_downstream(repo)
    assert main(["--repo", str(repo.root), "init", "--downstream"]) == 0
    text = repo.read(str(DOWNSTREAM_CALLER))
    assert text == downstream_caller_text()
    assert text.startswith("name: Downstream tests\n")
    assert text.endswith(CALLER_BODY)
    assert _changed(repo) == [f"?? {DOWNSTREAM_CALLER}"]


def test_s032_21_the_caller_has_a_required_sha_on_dispatch_passed_to_the_reusable_workflow(repo: Repo) -> None:
    _with_downstream(repo)
    assert main(["--repo", str(repo.root), "init", "--downstream"]) == 0
    text = repo.read(str(DOWNSTREAM_CALLER))
    dispatch = text.split("  workflow_dispatch:\n", 1)[1].split("\npermissions:\n", 1)[0]
    sha = '      sha: {description: "the head SHA you read; the run refuses any other", required: true, type: string}'
    assert sha in dispatch
    assert "      sha: ${{ inputs.sha }}\n" in text.split("    with:\n", 1)[1]
    assert "gh workflow run downstream.yml -f pr=<N> -f sha=<head SHA>" in text


def test_s032_21_actionlint_accepts_the_written_caller(repo: Repo) -> None:
    """actionlint is CI's (uvx actionlint-py); the test runs it when the host has it on PATH"""
    actionlint = shutil.which("actionlint")
    if actionlint is None:
        pytest.skip("actionlint is not on PATH; CI's actionlint step and the spec's Verification run it")
    _with_downstream(repo)
    init_downstream(repo.root, force=False)
    out = subprocess.run([actionlint, str(repo.root / DOWNSTREAM_CALLER)], capture_output=True, text=True, check=False)
    assert out.returncode == 0, out.stdout + out.stderr


def test_s032_3_init_downstream_refuses_an_existing_caller_without_force(repo: Repo) -> None:
    _with_downstream(repo)
    repo.write(str(DOWNSTREAM_CALLER), "name: mine\n")
    with pytest.raises(ShipmillError, match="downstream.yml exists; pass --force to overwrite"):
        init_downstream(repo.root, force=False)
    assert repo.read(str(DOWNSTREAM_CALLER)) == "name: mine\n"
    init_downstream(repo.root, force=True)
    assert repo.read(str(DOWNSTREAM_CALLER)) == downstream_caller_text()


def test_s032_3_init_downstream_exits_2_when_the_policy_has_no_downstream(repo: Repo) -> None:
    argv = [sys.executable, "-m", "shipmill", "--repo", str(repo.root), "init", "--downstream"]
    out = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert out.returncode == 2
    assert "has no [downstream] section" in out.stdout
    assert _changed(repo) == []


@pytest.mark.parametrize("flags", [["--caller"], ["--operate"], ["--no-fragments"], ["--runs-on", "self-hosted"]])
def test_s032_3_init_downstream_refuses_the_flags_of_other_files(repo: Repo, flags: list[str]) -> None:
    _with_downstream(repo)
    with pytest.raises(ShipmillError, match=f"--downstream writes only .*; drop {flags[0]}"):
        main(["--repo", str(repo.root), "init", "--downstream", *flags])
    assert _changed(repo) == []
