import re
from pathlib import Path

import pytest

from shipmill.domain.release.workflow_file import events, has_environment, jobs

PREPARE = Path(__file__).parent.parent / ".github" / "workflows" / "prepare.yml"


def _job_concurrency(text: str, job: str) -> tuple[str, str]:
    match = re.search(
        rf"^  {job}:\n(?:    \S.*\n)*?    concurrency:\n"
        r"      group: (?P<group>.+)\n"
        r"      cancel-in-progress: (?P<cancel>\S+)$",
        text,
        re.MULTILINE,
    )
    assert match is not None, f"no concurrency block in the {job} job"
    return match["group"], match["cancel"]


def test_only_a_push_cancels_the_settle_wait() -> None:
    # A schedule or workflow_dispatch run used to share the push run's settle group and
    # cancel its quiet-window wait, then plan skip (#6)
    group, cancel = _job_concurrency(PREPARE.read_text(), "settle")
    assert group == (
        "${{ github.event_name == 'push' && 'shipmill-settle' || format('shipmill-settle-{0}', github.run_id) }}"
    )
    assert cancel == "true"


def test_prepare_queues_and_never_cancels() -> None:
    group, cancel = _job_concurrency(PREPARE.read_text(), "prepare")
    assert (group, cancel) == ("shipmill", "false")


def test_prepare_takes_the_callers_grant() -> None:
    # A nested job asking for a permission its caller doesn't grant fails the whole run, so the
    # prepare job asks for none: `actions: read` stays optional for existing callers (#175)
    text = PREPARE.read_text()
    job = text[text.index("\n  prepare:\n") : text.index("\n  propose:\n")]
    assert not re.search(r"^    permissions:", job, re.MULTILINE)
    release = (PREPARE.parent / "release.yml").read_text()
    caller = release[release.index("\n  prepare:\n") : release.index("\n  ci:\n")]
    assert "      actions: read\n" in caller


@pytest.mark.parametrize(
    "on",
    [
        "on: [pull_request, push]",
        "on:\n  - pull_request\n  - push",
        "on:\n- pull_request\n- push",
        "on:\n- 'pull_request'  # reviews\n\n# and pushes\n- \"push\"",
        '"on":\n- pull_request\n- push',
        "on:\n  pull_request:\n    types: [opened]\n  push:",
    ],
)
def test_on_reads_the_same_events_in_every_form(on: str) -> None:
    # A block sequence at the parent key's column is YAML GitHub runs, and read as no events (#2471)
    assert events(f"{on}\njobs:\n  a:\n    steps: []\n") == {"pull_request", "push"}


def test_a_column_0_on_sequence_ends_at_the_next_top_level_key() -> None:
    text = "on:\n- pull_request\nenv:\n- not_an_event\njobs:\n  a:\n    steps: []\n"
    assert events(text) == {"pull_request"}


@pytest.mark.parametrize(
    ("first", "read"),
    [
        ("build: &build", ["build", "deploy"]),
        ("build: &build  # shared", ["build", "deploy"]),
        ("build: !!map", ["deploy"]),
        ("build:", ["build", "deploy"]),
    ],
)
@pytest.mark.parametrize("indent", ["  ", "    "])
def test_a_first_job_whose_line_holds_more_than_its_key(first: str, read: list[str], indent: str) -> None:
    # The jobs' indentation is the first line's under `jobs:`, whether or not that line is read as a job
    text = (
        f"jobs:\n\n      # the jobs\n{indent}{first}\n{indent * 2}steps:\n{indent * 3}- run: make\n"
        f"{indent}deploy:\n{indent * 2}environment: production\n{indent * 2}steps:\n{indent * 3}- run: ship\n"
    )
    assert [job.id for job in jobs(text)] == read
    assert has_environment(text)
