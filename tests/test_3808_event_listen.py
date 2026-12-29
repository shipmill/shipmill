"""#3808: `gh event listen` waits for events for minutes, so it takes no write turn, and each of its group's other
commands is what it does"""

import datetime as dt
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from shipmill.domain.gate.bucket import Bucket
from shipmill.forge.budget import Budget, BudgetRecord, Priority, Ran, Record, call_ran
from shipmill.forge.gh_kind import Kind, is_read, kind

from .test_github_budget import NOW, FakeClock

APP = Bucket.app(5209412, "Shipmill")
PULL = "https://github.com/o/r/pull/7"
LISTEN = ["event", "listen", "--resource", PULL, "--event", "com.github.pull_request.state.changed.v1"]
MERGE = ["gh", "pr", "merge", "7", "--squash", "--match-head-commit", "a" * 40]


# proves: S-037-4
@pytest.mark.parametrize("args", [LISTEN, ["event", "subscription", "list"], ["event", "subscription", "view", "s1"]])
def test_3808_a_command_that_reads_events_or_subscriptions_is_a_read(args: list[str]) -> None:
    assert is_read(args) and kind(args) is Kind.READ


# proves: S-037-4
@pytest.mark.parametrize(
    "args",
    [
        ["event"],
        ["event", "subscription"],
        ["event", "subscription", "create", "--resource", PULL],
        ["event", "subscription", "delete", "s1"],
        ["event", "subscription", "renew", "s1"],  # a command gh has not
        ["event", "subscription", "--json", "id", "list"],  # a flag before the subcommand: gh might read another
        ["event", "--", "listen"],
        ["event", "replay"],
        ["events", "listen"],
        ["issue", "subscription", "list"],
    ],
)
def test_3808_any_other_command_of_the_group_stays_a_write_run_once(args: list[str]) -> None:
    assert not is_read(args) and kind(args) is Kind.ONCE


# proves: S-114-7
def test_3808_a_write_started_beside_a_listen_runs_at_once(tmp_path: Path) -> None:
    found, fake, ran = BudgetRecord(tmp_path), FakeClock(), list[str]()
    budget = Budget(4000, 5000, NOW + dt.timedelta(hours=1), NOW)
    found.save(Record(APP, {"core": budget, "graphql": budget}))

    def through(argv: Sequence[str]) -> int:
        return call_ran(found, APP, Priority.SESSION, argv, {}, run, lambda: None, fake.clock()).code

    def run(argv: Sequence[str], env: Mapping[str, str]) -> Ran:
        ran.append(argv[1])
        if argv[1] == "event":  # while it still listens
            assert through(MERGE) == 0
        return Ran(0, "")

    assert through(["gh", *LISTEN]) == 0
    assert ran == ["event", "pr"] and fake.slept == []
