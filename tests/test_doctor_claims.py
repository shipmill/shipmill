"""S-102-15: doctor warns when a claim's lease isn't more than the launchd gate's --every"""

import pytest

from shipmill.commands._doctor.agent_rows import CLAIMS
from shipmill.commands._doctor.row import Row
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.launchd_jobs import job_every

from .conftest import Repo
from .doctoring import doctor


def configure(repo: Repo, minutes: int | None) -> None:
    line = "" if minutes is None else f"claim_minutes = {minutes}\n"
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + f'\n[agents]\nprompt = "/t"\n{line}')


def rows(repo: Repo, every: int | None) -> list[Row]:
    return [c for c in doctor(repo.root, repo.github, launchd_every=every) if c.name == CLAIMS]


@pytest.mark.parametrize(("minutes", "every"), [(None, 60), (15, 15), (30, 45)])
def test_s102_15_doctor_warns_when_claim_minutes_isnt_more_than_the_jobs_every(
    repo: Repo, minutes: int | None, every: int
) -> None:
    configure(repo, minutes)
    (row,) = rows(repo, every)
    assert row.status == "WARN"
    assert row.detail.startswith(f"[agents] claim_minutes = {minutes or 60} isn't more than the launchd job's --every")
    assert f"above {every}" in row.detail


@pytest.mark.parametrize(("minutes", "every"), [(None, 15), (16, 15), (90, None)])
def test_s102_15_no_row_when_the_lease_outlasts_the_jobs_every_or_there_is_no_job(
    repo: Repo, minutes: int | None, every: int | None
) -> None:
    configure(repo, minutes)
    assert rows(repo, every) == []


def test_s102_15_the_jobs_every_is_its_start_interval() -> None:
    """Nothing reads the --every an older job passes its gate (D-179)"""
    gate = ["uvx", "shipmill@latest", "--repo", "/w", "gate", "acme/web"]
    assert job_every({"ProgramArguments": [*gate, "--every", "30"], "StartInterval": 300}) == 5
    assert job_every({"ProgramArguments": gate, "StartInterval": 900}) == 15
    assert job_every({"ProgramArguments": gate}) is None
