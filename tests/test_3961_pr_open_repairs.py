"""#3961: `pr open --repairs` refuses, before any write, a failed run an open pull request already repairs
by its `item repairs=` pair, naming that pull request with ALREADY_REPAIRED, as `revert open` does (S-079-8).
Each test runs the command in a scratch checkout, GitHub answered by `write_world`, whose open pull requests
are those an earlier `pr open` made"""

from collections.abc import Sequence
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.red_base import OpenItem
from shipmill.forge.writer import Writer

from .test_pr_open import RUN, URL, directed, opened
from .write_world import NUMBER, REPO, World

FIRST = NUMBER + 1  # the pull request the first `pr open` makes
JOB = f"{RUN}/job/5"
CHECK_RUN = f"https://github.com/{REPO}/runs/5"


@pytest.fixture
def world(tmp_path: Path) -> World:
    return directed(tmp_path)


def second(world: World, first: str, then: str, *flags: str) -> list[dict[str, object]]:
    """The refusals of a `pr open` from another branch repairing then, after one that repairs first opened"""
    assert opened(world, repairs=first).code == 0
    done = opened(world, *flags, repairs=then, head="feat/y", title="Repair it again")
    assert (done.code, done.err, world.steps) == (2, "", ["CREATE pulls"])
    found = done.json["refusals"]
    assert isinstance(found, list)
    return found


@pytest.mark.parametrize(
    ("first", "then"),
    [(RUN, RUN), (JOB, RUN), (RUN, JOB), (CHECK_RUN, JOB), (JOB, f"{RUN}/job/6"), (f"{RUN}/", RUN)],
    ids=["the run", "a job, then its run", "the run, then a job", "a check run, then its job", "two jobs", "slash"],
)
def test_3961_a_run_an_open_pull_request_repairs_is_refused_naming_it(world: World, first: str, then: str) -> None:
    [refusal] = second(world, first, then)
    assert refusal["code"] == "ALREADY_REPAIRED"
    assert f"#{FIRST} already repairs" in str(refusal["message"]) and then in str(refusal["message"])


def test_3961_a_commit_status_is_the_same_run_by_its_exact_url(world: World) -> None:
    [refusal] = second(world, "https://ci.test/build/1", "https://ci.test/build/1")
    assert refusal["code"] == "ALREADY_REPAIRED"


def test_3961_a_dry_run_is_refused_the_same(world: World) -> None:
    [refusal] = second(world, RUN, RUN, "--dry-run")
    assert refusal["code"] == "ALREADY_REPAIRED"


@pytest.mark.parametrize(
    "then",
    [f"https://github.com/{REPO}/actions/runs/78", "https://github.com/other/app/actions/runs/77", "https://ci.test/1"],
    ids=["another run", "another repo's run", "another site"],
)
def test_3961_another_run_opens(world: World, then: str) -> None:
    assert opened(world, repairs=RUN).code == 0
    assert opened(world, repairs=then, head="feat/y", title="Repair another").code == 0
    assert world.steps == ["CREATE pulls", "CREATE pulls"]


def test_3961_a_closed_pull_request_repairing_the_run_counts_for_nothing(world: World) -> None:
    assert opened(world, repairs=RUN).code == 0
    world.replay.state["items"][str(FIRST)]["issue"]["state"] = "closed"
    assert opened(world, repairs=RUN, head="feat/y", title="Repair it again").code == 0


def test_3961_its_own_pull_request_is_found_again_by_a_rerun(world: World) -> None:
    opened(world, repairs=RUN)
    again = opened(world, repairs=RUN)
    assert (again.code, again.json["already"], again.json["comment"]) == (0, True, URL)
    assert world.steps == ["CREATE pulls"]


def unread(writer: Writer) -> Sequence[OpenItem]:
    raise AssertionError("the open pull requests were read")


def test_3961_without_repairs_no_open_pull_request_is_read(world: World) -> None:
    world.given["pr_open"] = {"open_items": unread}
    assert opened(world).code == 0


def test_3961_a_read_that_fails_is_refused_before_any_write(world: World) -> None:
    def failing(writer: Writer) -> Sequence[OpenItem]:
        raise ShipmillError("gh: HTTP 502")

    world.given["pr_open"] = {"open_items": failing}
    done = opened(world, repairs=RUN)
    assert (done.code, done.codes, world.steps) == (2, ["FAILED"], [])
    assert "gh: HTTP 502" in done.json["refusals"][0]["message"]
