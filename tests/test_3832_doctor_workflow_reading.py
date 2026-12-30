"""#3832: `doctor` reads the release workflow's calls and grants from its jobs, not by searching its text: a
commented-out call is no call, and a grant is the job's own `permissions`, else the file's top-level one"""

import pytest

from shipmill.commands._doctor.texts import calls, job_grants
from shipmill.domain.release.caller import CALLER

from .conftest import Repo
from .doctoring import a_row, doctor

COMMENTED = """\
jobs:
  prepare:
    # uses: shipmill/shipmill/.github/workflows/prepare.yml@v0
    runs-on: ubuntu-latest
    steps:
      - run: echo off
  land:
    runs-on: ubuntu-latest
    steps:
      - run: echo off
#    uses: shipmill/shipmill/.github/workflows/land.yml@v0
"""

CALLING = """\
jobs:
  prepare:
    uses: shipmill/shipmill/.github/workflows/prepare.yml@v0 # the release commit
  land:
    uses: 'shipmill/shipmill/.github/workflows/land.yml@v0'
"""


def test_a_commented_out_call_reads_as_no_call() -> None:
    assert not calls(COMMENTED, "prepare.yml")
    assert not calls(COMMENTED, "land.yml")
    assert job_grants(COMMENTED, "land.yml", "issues") is None


def test_a_call_with_a_trailing_comment_or_quoted_is_a_call() -> None:
    assert calls(CALLING, "prepare.yml")
    assert calls(CALLING, "land.yml")


def test_a_uses_line_inside_a_multi_line_string_is_no_call() -> None:
    text = """\
jobs:
  prepare:
    runs-on: ubuntu-latest
    steps:
      - run: |
          uses: shipmill/shipmill/.github/workflows/prepare.yml@v0
"""
    assert not calls(text, "prepare.yml")


def test_an_operate_call_commented_out_reads_as_no_job() -> None:
    text = """\
jobs:
  operate:
    runs-on: ubuntu-latest
    # uses: shipmill/shipmill/.github/workflows/operate.yml@v0
    permissions:
      deployments: write
"""
    assert job_grants(text, "operate.yml", "deployments") is None


def test_the_workflow_row_fails_when_both_calls_are_commented_out(repo: Repo) -> None:
    repo.write(str(CALLER), COMMENTED)
    [workflow] = [c for c in doctor(repo.root, repo.github) if c.name == "workflow"]
    assert workflow == a_row("FAIL", "workflow", f"{CALLER} calls prepare.yml and land.yml")


def _land(indent: str, grant: str) -> str:
    """A caller whose land job sits at the indent, its permissions lines given at the job's key indent"""
    job = f"{indent}land:\n{indent}  uses: shipmill/shipmill/.github/workflows/land.yml@v0\n"
    return "jobs:\n" + job + "".join(f"{indent}  {line}\n" for line in grant.splitlines())


@pytest.mark.parametrize("indent", ["  ", "    "])
def test_a_grant_in_the_job_is_read_at_two_and_at_four_spaces(indent: str) -> None:
    assert job_grants(_land(indent, "permissions:\n  issues: write"), "land.yml", "issues") is True
    assert job_grants(_land(indent, "permissions:\n  issues: read"), "land.yml", "issues") is False
    assert job_grants(_land(indent, "permissions: write-all"), "land.yml", "issues") is True
    assert job_grants(_land(indent, "permissions: { issues: write }"), "land.yml", "issues") is True


@pytest.mark.parametrize("top", ["permissions:\n  issues: write\n", "permissions: write-all\n"])
def test_a_grant_at_the_top_is_read_when_the_job_has_none(top: str) -> None:
    assert job_grants(top + _land("  ", ""), "land.yml", "issues") is True
    assert job_grants(top + _land("    ", ""), "land.yml", "issues") is True


@pytest.mark.parametrize(
    "own",
    ["permissions: {}", "permissions: read-all", "permissions:\n  contents: write", "permissions: {contents: write}"],
)
def test_a_jobs_own_permissions_replace_the_files_entirely(own: str) -> None:
    top = "permissions:\n  issues: write\n"
    assert job_grants(top + _land("  ", own), "land.yml", "issues") is False
    assert job_grants("permissions: write-all\n" + _land("    ", own), "land.yml", "issues") is False


def test_no_permissions_anywhere_reads_as_not_granted() -> None:
    assert job_grants(_land("    ", ""), "land.yml", "issues") is False
