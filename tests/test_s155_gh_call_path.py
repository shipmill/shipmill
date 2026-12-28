"""Spec 155: one path for every gh call shipmill makes, tracked, waited for the limit, retried by
kind. A scripted gh answers each run from a list (the last kept), with the status and headers a
`--include` run carries; the clock is test_github_budget's fake, whose sleeps move it"""

import datetime as dt
import json
import os
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import forge
from shipmill.domain.gate.bucket import HOST, Bucket
from shipmill.forge import gh_call
from shipmill.forge.budget import (
    GH_SPENT,
    REFUSED_EXIT,
    REPORT_SECONDARY_WAITS,
    STALE,
    TIMED_OUT,
    Budget,
    BudgetRecord,
    Priority,
    Ran,
    Record,
    call_ran,
    rate_budget,
    spawn,
)
from shipmill.forge.call_ledger import CALLS_DAYS, CallLedger, CallLine, CostFrom, Result, Why
from shipmill.forge.gh_kind import Kind, kind
from shipmill.forge.gh_run import budget_folder
from shipmill.forge.tick_read import AS_APP, TickReads
from shipmill.forge.writer import as_app

from .test_github_budget import APP, LIMIT, NOW, FakeClock, rate_text

READ = ["gh", "pr", "list"]
GRAPHQL_READ = ["gh", "api", "graphql", "-f", "query=query { viewer { login } }"]
AN_HOUR = NOW + dt.timedelta(hours=1)
PRIMARY = "gh: API rate limit already exceeded for installation ID 1 (HTTP 403)"
SECONDARY = "gh: You have exceeded a secondary rate limit (HTTP 403)"
BAD_GATEWAY = "HTTP 502: Bad Gateway (https://api.github.com/graphql)"


def stamp(at: dt.datetime) -> str:
    return str(int(at.timestamp()))


def spent_headers(reset: dt.datetime, resource: str = "graphql") -> dict[str, str]:
    return {
        "x-ratelimit-remaining": "0",
        "x-ratelimit-limit": str(LIMIT),
        "x-ratelimit-reset": stamp(reset),
        "x-ratelimit-resource": resource,
    }


@dataclass
class Gh:
    """gh's answers, one Ran a run (the last kept), every run's argv recorded, the REST probe's
    text, and GraphQL's own rateLimit as `graphql` gives it"""

    results: list[Ran]
    rest: str = rate_text(4000, 4000, AN_HOUR)
    graphql_budget: Budget | None = field(default_factory=lambda: Budget(4000, LIMIT, AN_HOUR, NOW))
    calls: list[list[str]] = field(default_factory=list)
    probes: int = 0
    graphql_probes: int = 0

    def run(self, argv: Sequence[str], env: Mapping[str, str]) -> Ran:
        self.calls.append(list(argv))
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]

    def probe(self) -> str | None:
        self.probes += 1
        return self.rest

    def graphql(self) -> Budget | None:
        self.graphql_probes += 1
        return self.graphql_budget


def seeded(tmp_path: Path, bucket: Bucket = APP, remaining: int = 4000, read_at: dt.datetime = NOW) -> BudgetRecord:
    """A ledger whose record of bucket was read at read_at, both resources at remaining"""
    found = BudgetRecord(tmp_path / "host" / "github")
    budget = Budget(remaining, LIMIT, AN_HOUR, read_at)
    found.save(Record(bucket, {"core": budget, "graphql": budget}))
    return found


def through(
    found: BudgetRecord,
    gh: Gh,
    argv: Sequence[str],
    fake: FakeClock,
    read: Priority = Priority.TICK,
    environ: Mapping[str, str] | None = None,
) -> Ran:
    return call_ran(
        found,
        APP,
        read,
        argv,
        {"PATH": "/usr/bin"} if environ is None else environ,
        gh.run,
        gh.probe,
        fake.clock(),
        graphql=gh.graphql,
        caller="test",
    )


def lines(found: BudgetRecord) -> list[CallLine]:
    return list(CallLedger(found.folder / "calls").lines(NOW - dt.timedelta(days=1)))


# -- S-155-1: forge.call is the one path


FAKE_GH = """#!/bin/sh
echo "$*" >> "$CALLS"
if [ "$1 $2" = "api rate_limit" ]; then cat "$RATE"; exit 0; fi
echo '[]'
"""


def fake_gh(folder: Path, second_line: str | None = None) -> Path:
    folder.mkdir(parents=True)
    gh = folder / "gh"
    head = "#!/bin/sh\n" if second_line is None else f"#!/bin/sh\n{second_line}\n"
    gh.write_text(head + FAKE_GH.removeprefix("#!/bin/sh\n"), encoding="utf-8")
    gh.chmod(0o700)
    return gh


def calls_env(tmp_path: Path, gh: Path, **more: str) -> dict[str, str]:
    rate = tmp_path / "rate.json"
    rate.write_text(rate_text(4000, 4000, dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)), encoding="utf-8")
    return {
        "PATH": f"{gh.parent}{os.pathsep}/usr/bin:/bin",
        "HOME": str(tmp_path),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "CALLS": str(tmp_path / "calls"),
        "RATE": str(rate),
        **more,
    }


def test_s155_1_forge_call_on_the_real_gh_goes_through_the_bucket_it_names(tmp_path: Path) -> None:
    gh = fake_gh(tmp_path / "bin")
    env = calls_env(tmp_path, gh, SHIPMILL_GH_BUCKET=APP.name, SHIPMILL_GH_PRIORITY="tick")
    found = BudgetRecord(tmp_path / "ledger")  # passed in: the host's folder is never the test's to write
    now = dt.datetime.now(dt.UTC)
    at_reserve = Budget(LIMIT // 20, LIMIT, now + dt.timedelta(hours=1), now)  # 5%: under the tick's 10%
    found.save(Record(APP, {"core": at_reserve, "graphql": at_reserve}))
    done = forge.call(["gh", "issue", "list"], env=env, folder=lambda _: found.folder)
    assert done.returncode == REFUSED_EXIT and "tick reserve" in done.stderr
    assert not (tmp_path / "calls").exists()  # gh never ran
    (line,) = CallLedger(found.folder / "calls").lines(now - dt.timedelta(minutes=1), APP.name)
    assert (line.result, line.priority, line.runs) == (Result.REFUSED, "tick", 0)


def test_2816_an_app_token_naming_no_bucket_is_not_charged_to_host(tmp_path: Path) -> None:
    """D-188: the place that puts an App token in gh's env names its bucket. Until each does
    (#2818), `writer.as_app`'s env names none, so its call runs outside the budget as before spec
    155 rather than on `host`: the host's spent record doesn't refuse it, and it writes neither a
    ledger line nor the host's record"""
    gh = fake_gh(tmp_path / "bin")
    env = as_app(calls_env(tmp_path, gh), "ghs_the-apps-token")
    found = BudgetRecord(tmp_path / "ledger")
    now = dt.datetime.now(dt.UTC)
    spent = Budget(0, LIMIT, now + dt.timedelta(hours=1), now)
    found.save(Record(HOST, {"core": spent, "graphql": spent}))
    before = found.path(HOST).read_text(encoding="utf-8")
    done = forge.call(["gh", "issue", "list"], env=env, caller="test", folder=lambda _: found.folder)
    assert done.returncode == 0 and done.stdout.strip() == "[]"
    assert (tmp_path / "calls").read_text(encoding="utf-8") == "issue list\n"  # gh ran once, no probe
    assert found.path(HOST).read_text(encoding="utf-8") == before
    assert not (found.folder / "calls").exists()


def test_s155_1_a_gh_shipmill_wrote_is_spawned_once_and_calls_no_budget(tmp_path: Path) -> None:
    gh = fake_gh(tmp_path / "bin", "# Written by shipmill: the session's gh helper")
    done = forge.call(["gh", "issue", "list"], env=calls_env(tmp_path, gh), caller="test", folder=budget_folder)
    assert done.returncode == 0
    assert (tmp_path / "calls").read_text(encoding="utf-8") == "issue list\n"  # no probe, one run
    assert not (tmp_path / "state").exists()  # no ledger line, no record: the helper's own call writes them


def test_s155_1_a_call_inside_another_runs_gh_as_given_once(tmp_path: Path) -> None:
    gh = fake_gh(tmp_path / "bin")
    done = forge.call(
        ["gh", "issue", "list"], env=calls_env(tmp_path, gh, SHIPMILL_GH_BUDGET=APP.name), folder=budget_folder
    )
    assert done.returncode == 0 and (tmp_path / "calls").read_text(encoding="utf-8") == "issue list\n"
    assert not (tmp_path / "state").exists()


# -- a skill script's call goes through the shared function


def test_s155_a_skill_scripts_gh_call_goes_through_the_packages_run(tmp_path: Path) -> None:
    """The script's gh_call.run hands a gh call to the package's when it is importable: one
    ledger line on the host bucket naming the script's caller"""
    gh = fake_gh(tmp_path / "bin")
    env = calls_env(tmp_path, gh, SHIPMILL_GH_CALLER="skill:metrics")
    done = gh_call.run(["gh", "api", "repos/o/r/issues"], env=env)
    assert done.returncode == 0 and done.stdout.strip() == "[]"
    found = BudgetRecord(tmp_path / "state" / "shipmill" / "host" / "github")
    (line,) = CallLedger(found.folder / "calls").lines(dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1))
    assert (line.bucket, line.caller, line.command, line.result) == (
        "host",
        "skill:metrics",
        "gh api repos/o/r/issues",
        Result.OK,
    )


@pytest.mark.parametrize(
    ("second_line", "more"),
    [(None, {}), ("# Written by shipmill: the session's gh helper", {}), (None, {"SHIPMILL_GH_BUDGET": APP.name})],
    ids=["in-process", "wrapped", "nested"],
)
def test_3136_a_gh_call_inside_working_runs_in_the_placed_folder(
    tmp_path: Path, second_line: str | None, more: dict[str, str]
) -> None:
    """#3136: a command started without a folder of its own inside gh_call.working(placed) runs
    in placed, as a child started there would; each of gh_call.run's budget spawns keeps it"""
    gh = fake_gh(tmp_path / "bin", second_line)
    printing_pwd = gh.read_text(encoding="utf-8").replace('echo "$*" >> "$CALLS"', 'pwd -P >> "$CALLS"')
    gh.write_text(printing_pwd, encoding="utf-8")
    placed = tmp_path / "checkout"
    placed.mkdir()
    with gh_call.working(placed):
        done = gh_call.run(["gh", "issue", "list"], env=calls_env(tmp_path, gh, **more))
    assert done.returncode == 0
    assert (tmp_path / "calls").read_text(encoding="utf-8") == f"{os.path.realpath(placed)}\n"


# -- S-155-4: the primary limit's reset, from the answer or GraphQL's own probe


def test_s155_4_a_graphql_read_refused_on_the_primary_limit_waits_its_reset_and_runs_again(tmp_path: Path) -> None:
    found, fake = seeded(tmp_path), FakeClock()
    refused = Ran(1, PRIMARY, "", 403, spent_headers(NOW + dt.timedelta(seconds=120)))
    gh = Gh([refused, Ran(0, "", '{"data": {}}', 200, {})])
    ran = through(found, gh, GRAPHQL_READ, fake)
    assert (ran.code, len(gh.calls)) == (0, 2)
    assert fake.slept == [125.0]  # the reset 120 s ahead, then READ_SPREAD's low end
    (line,) = lines(found)
    assert (line.result, line.runs, [(w.seconds, w.why) for w in line.waits]) == (
        Result.OK,
        2,
        [(125.0, Why.PRIMARY)],
    )


def test_s155_4_a_pr_list_refused_so_reads_its_reset_from_the_graphql_probe_never_rest(tmp_path: Path) -> None:
    found, fake = seeded(tmp_path), FakeClock()
    gh = Gh([Ran(1, PRIMARY, ""), Ran(0, "", "[]")])
    gh.graphql_budget = Budget(0, LIMIT, NOW + dt.timedelta(seconds=60), NOW)  # REST's graphql shows room
    assert through(found, gh, READ, fake).code == 0
    assert fake.slept == [65.0] and gh.graphql_probes >= 1


def test_s155_4_the_graphql_probe_reads_a_rate_limited_answers_headers_and_resetat() -> None:
    reset = NOW + dt.timedelta(minutes=20)
    limited = json.dumps({"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]})
    assert rate_budget(limited, spent_headers(reset), NOW) == Budget(0, LIMIT, reset, NOW)
    answered = {"limit": LIMIT, "remaining": 12, "used": LIMIT - 12, "resetAt": reset.isoformat()}
    assert rate_budget(json.dumps({"data": {"rateLimit": answered}}), {}, NOW) == Budget(12, LIMIT, reset, NOW)
    assert rate_budget(limited, spent_headers(reset, "core"), NOW) is None  # a REST resource's headers


# -- S-155-5: a reset already past


def test_s155_5_a_read_refused_on_a_reset_already_past_runs_again_after_5_to_15_s(tmp_path: Path) -> None:
    found, fake = seeded(tmp_path), FakeClock()
    past = Ran(1, PRIMARY, "", 403, spent_headers(NOW - dt.timedelta(seconds=10)))
    gh = Gh([past, Ran(0, "", "{}", 200, {})])
    assert through(found, gh, GRAPHQL_READ, fake).code == 0
    assert fake.slept == [5.0]


def test_s155_5_a_call_refused_four_times_stops_with_the_last_refusal(tmp_path: Path) -> None:
    found, fake = seeded(tmp_path), FakeClock()
    gh = Gh([Ran(1, PRIMARY, "", 403, spent_headers(NOW - dt.timedelta(seconds=10)))])
    ran = through(found, gh, GRAPHQL_READ, fake)
    assert (ran.code, len(gh.calls), fake.slept) == (1, 4, [5.0, 5.0, 5.0])
    assert lines(found)[0].result is Result.FAILED


# -- S-155-6: the bound


def test_s155_6_a_tick_read_refused_on_a_far_reset_exits_75_and_the_next_call_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    found, fake = seeded(tmp_path), FakeClock()
    reset = NOW + dt.timedelta(minutes=10)
    gh = Gh([Ran(1, PRIMARY, "", 403, spent_headers(reset))])
    ran = through(found, gh, GRAPHQL_READ, fake)
    said = GH_SPENT.format(resource="graphql", bucket=APP, until=reset.isoformat(timespec="seconds"))
    assert (ran.code, len(gh.calls), fake.slept) == (REFUSED_EXIT, 1, [])
    assert ran.stderr is not None and said in ran.stderr
    record = found.load(APP)
    assert record is not None and [b.reset for b in record.budgets.values() if b.remaining <= 0] == [reset]
    assert lines(found)[0].result is Result.SPENT
    gh.calls.clear()
    assert through(found, gh, GRAPHQL_READ, fake).code == REFUSED_EXIT and gh.calls == []  # admission refuses
    assert "graphql" in capsys.readouterr().err


@pytest.mark.parametrize(("seconds", "code", "runs"), [(80, 0, 2), (100, REFUSED_EXIT, 1)])
def test_s155_6_a_session_read_waits_a_reset_at_most_90_s_away(
    tmp_path: Path, seconds: int, code: int, runs: int
) -> None:
    found, fake = seeded(tmp_path), FakeClock()
    gh = Gh([Ran(1, PRIMARY, "", 403, spent_headers(NOW + dt.timedelta(seconds=seconds))), Ran(0, "", "{}", 200, {})])
    ran = through(found, gh, GRAPHQL_READ, fake, Priority.SESSION)
    assert (ran.code, len(gh.calls)) == (code, runs)
    assert sum(fake.slept) <= 90


def test_s155_6_a_session_read_refused_twice_on_the_secondary_limit_stops_after_60_s(tmp_path: Path) -> None:
    found, fake = seeded(tmp_path), FakeClock()
    gh = Gh([Ran(1, SECONDARY)])
    assert through(found, gh, READ, fake, Priority.SESSION).code == 1
    assert (len(gh.calls), fake.slept) == (2, [60.0])


# -- S-155-7: idempotent writes


@pytest.mark.parametrize(
    "args",
    [
        ["pr", "edit", "7", "--add-label", "x"],
        ["api", "-X", "PATCH", "repos/o/r/issues/7", "-f", "state=closed"],
        ["api", "-X", "POST", "repos/o/r/issues/7/labels", "-f", "labels[]=x"],
        ["pr", "merge", "7", "--squash", "--match-head-commit", "abc"],
    ],
)
def test_s155_7_an_idempotent_write_runs_again_after_a_limit_and_after_each_ambiguous_wait(
    tmp_path: Path, args: list[str]
) -> None:
    assert kind(args) is Kind.IDEMPOTENT
    found = seeded(tmp_path)
    gh = Gh([Ran(1, SECONDARY), Ran(0, "")])
    assert through(found, gh, ["gh", *args], FakeClock(), Priority.WRITE).code == 0
    gh_waits = [(w.seconds, w.why) for w in lines(found)[-1].waits]  # the write turn's WRITE_GAP aside
    assert (len(gh.calls), gh_waits) == (2, [(60.0, Why.SECONDARY)])
    gh = Gh([Ran(1, BAD_GATEWAY), Ran(1, "unexpected EOF"), Ran(0, "")])
    assert through(found, gh, ["gh", *args], FakeClock(), Priority.WRITE).code == 0
    gh_waits = [(w.seconds, w.why) for w in lines(found)[-1].waits]
    assert (len(gh.calls), gh_waits) == (3, [(5.0, Why.AMBIGUOUS), (15.0, Why.AMBIGUOUS)])


@pytest.mark.parametrize("command", [("issue", "close"), ("issue", "reopen"), ("pr", "close"), ("pr", "reopen")])
@pytest.mark.parametrize(
    ("flags", "found"),
    [
        (["-c", "text"], Kind.ONCE),
        (["-ctext"], Kind.ONCE),
        (["-c=text"], Kind.ONCE),
        (["--comment", "text"], Kind.ONCE),
        (["--comment=text"], Kind.ONCE),
        (["-R", "o/r", "-c", "text"], Kind.ONCE),
        ([], Kind.IDEMPOTENT),
        (["-R", "o/r"], Kind.IDEMPOTENT),
        (["-R", "acme/cli"], Kind.IDEMPOTENT),
        (["-Racme/cli"], Kind.IDEMPOTENT),
    ],
)
def test_3343_a_close_or_reopen_with_a_comment_in_any_form_is_a_once_write(
    command: tuple[str, str], flags: list[str], found: Kind
) -> None:
    assert kind([*command, "5", *flags]) is found
    assert kind([*command, *flags, "5"]) is found


def test_3343_a_comment_behind_another_short_flag_is_read_and_a_reason_is_not_one() -> None:
    assert kind(["pr", "close", "5", "-dc", "text"]) is Kind.ONCE
    assert kind(["pr", "close", "5", "-d"]) is Kind.IDEMPOTENT
    assert kind(["issue", "close", "5", "-r", "completed"]) is Kind.IDEMPOTENT
    assert kind(["issue", "close", "5", "-rcompleted"]) is Kind.IDEMPOTENT


def test_3343_an_edits_short_c_flag_or_value_is_no_comment() -> None:
    assert kind(["label", "edit", "bug", "-c", "ff0000"]) is Kind.IDEMPOTENT
    assert kind(["issue", "edit", "5", "--title", "-cool"]) is Kind.IDEMPOTENT


def test_3343_a_close_with_a_short_comment_flag_that_fails_ambiguously_runs_once(tmp_path: Path) -> None:
    gh = Gh([Ran(1, BAD_GATEWAY, "")])
    through(seeded(tmp_path), gh, ["gh", "issue", "close", "5", "-c", "text"], FakeClock(), Priority.WRITE)
    assert len(gh.calls) == 1


def test_s155_7_a_merge_rerun_answered_405_for_a_pull_merged_at_the_pinned_head_is_done(tmp_path: Path) -> None:
    found, fake = seeded(tmp_path), FakeClock()
    merge = ["gh", "api", "-X", "PUT", "repos/o/r/pulls/7/merge", "-f", "sha=abc"]
    pull = json.dumps({"merged": True, "head": {"sha": "abc"}})
    gh = Gh([Ran(1, BAD_GATEWAY, "", 502, {}), Ran(1, "HTTP 405", "", 405, {}), Ran(0, "", pull, 200, {})])
    ran = through(found, gh, merge, fake, Priority.WRITE)
    assert ran.code == 0 and gh.calls[2] == ["gh", "api", "repos/o/r/pulls/7"]
    gh = Gh([Ran(1, BAD_GATEWAY, "", 502, {}), Ran(1, "HTTP 405", "", 405, {}), Ran(0, "", pull.replace("abc", "zzz"))])
    assert through(found, gh, merge, FakeClock(), Priority.WRITE).code == 1  # merged at another head: not this write


def test_s155_7_a_merge_rerun_exiting_0_on_an_already_merged_pull_is_done(tmp_path: Path) -> None:
    found = seeded(tmp_path)
    merge = ["gh", "pr", "merge", "7", "--squash", "--match-head-commit", "abc", "--delete-branch"]
    gh = Gh([Ran(1, BAD_GATEWAY), Ran(0, "! Pull request #7 was already merged")])
    assert through(found, gh, merge, FakeClock(), Priority.WRITE).code == 0 and len(gh.calls) == 2


# -- S-155-9: once writes


@pytest.mark.parametrize(
    "argv",
    [["gh", "release", "create", "v1"], ["gh", "api", "graphql", "-f", "query=mutation { addStar }"]],
)
def test_s155_9_a_once_write_failing_ambiguously_runs_once_and_says_it_may_have_gone_through(
    tmp_path: Path, argv: list[str]
) -> None:
    assert kind(argv[1:]) is Kind.ONCE
    found = seeded(tmp_path)
    gh = Gh([Ran(1, BAD_GATEWAY, "")])
    ran = through(found, gh, argv, FakeClock(), Priority.WRITE)
    assert (ran.code, len(gh.calls)) == (1, 1)
    assert ran.stderr is not None and "may have gone through" in ran.stderr
    assert lines(found)[0].result is Result.UNSURE


@pytest.mark.parametrize(
    "argv",
    [["gh", "issue", "comment", "7", "--body-file", "-"], ["gh", "pr", "edit", "7", "--body-file", "-"]],
)
def test_s155_9_a_write_that_read_its_stdin_failing_ambiguously_runs_once_and_says_it_may_have_gone_through(
    tmp_path: Path, argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    found = seeded(tmp_path)
    gh = Gh([Ran(1, BAD_GATEWAY)])  # relayed: its stdin went to the run, its stderr out as it came
    assert through(found, gh, argv, FakeClock(), Priority.WRITE).code == 1 and len(gh.calls) == 1
    assert "may have gone through" in capsys.readouterr().err
    assert lines(found)[0].result is Result.UNSURE


def test_s155_9_a_once_write_refused_on_the_secondary_limit_reruns_only_as_one_gh_api_request(tmp_path: Path) -> None:
    found = seeded(tmp_path)
    mutation = ["gh", "api", "graphql", "-f", "query=mutation { addStar }"]
    gh = Gh([Ran(1, SECONDARY), Ran(0, "")])
    assert through(found, gh, mutation, FakeClock(), Priority.WRITE).code == 0 and len(gh.calls) == 2
    gh = Gh([Ran(1, SECONDARY), Ran(0, "")])
    assert through(found, gh, ["gh", "release", "create", "v1"], FakeClock(), Priority.WRITE).code == 1
    assert len(gh.calls) == 1


# -- S-155-10: the call ledger


def test_s155_10_every_call_writes_one_line_with_each_key_and_no_field_value(tmp_path: Path) -> None:
    found = seeded(tmp_path)
    answer = json.dumps({"data": {"rateLimit": {"cost": 3}}})
    headers = {"x-ratelimit-remaining": "3990", "x-ratelimit-reset": stamp(AN_HOUR), "x-ratelimit-resource": "graphql"}
    secret = ["gh", "api", "graphql", "-f", "query=query { secret { rateLimit { cost } } }", "-f", "owner=hidden"]
    through(found, Gh([Ran(0, "", answer, 200, headers)]), secret, FakeClock())
    path = CallLedger(found.folder / "calls").path(APP.name, NOW.date())
    (text,) = path.read_text(encoding="utf-8").splitlines()
    record = json.loads(text)
    assert list(record) == [
        "at",
        "ms",
        "bucket",
        "priority",
        "resource",
        "kind",
        "command",
        "caller",
        "cost",
        "cost_from",
        "remaining",
        "reset",
        "result",
        "exit",
        "waits",
        "runs",
    ]
    assert "secret" not in text and "hidden" not in text and record["command"] == "gh api graphql"
    assert (record["cost"], record["cost_from"]) == (3, CostFrom.RATE_LIMIT.value)


def test_s155_10_a_search_names_its_command_and_not_its_query(tmp_path: Path) -> None:
    found = seeded(tmp_path)
    search = ["gh", "search", "issues", "token hidden in:body", "--repo", "o/r"]
    through(found, Gh([Ran(0, "", "[]")]), search, FakeClock())
    path = CallLedger(found.folder / "calls").path(APP.name, NOW.date())
    (text,) = path.read_text(encoding="utf-8").splitlines()
    assert "hidden" not in text and json.loads(text)["command"] == "gh search issues"


def test_s155_10_a_graphql_cost_without_ratelimit_is_the_drop_in_remaining(tmp_path: Path) -> None:
    found = seeded(tmp_path)
    headers = {"x-ratelimit-remaining": "3995", "x-ratelimit-reset": stamp(AN_HOUR), "x-ratelimit-resource": "graphql"}
    through(found, Gh([Ran(0, "", "{}", 200, headers)]), GRAPHQL_READ, FakeClock())
    (line,) = lines(found)
    assert (line.cost, line.cost_from) == (5, CostFrom.REMAINING)


def graphql_headers(remaining: int) -> dict[str, str]:
    found = {"remaining": str(remaining), "limit": str(LIMIT), "reset": stamp(AN_HOUR), "resource": "graphql"}
    return {f"x-ratelimit-{name}": value for name, value in found.items()}


def test_3347_calls_that_overlap_are_never_charged_the_same_points(tmp_path: Path) -> None:
    """#3347: a call starts and ends while another's gh runs; the drop is the two calls' own, so
    the one whose record moved under it has no cost"""
    found, fake = seeded(tmp_path), FakeClock()
    inner = Gh([Ran(0, "", "{}", 200, graphql_headers(3997))])

    @dataclass
    class Outer(Gh):
        def run(self, argv: Sequence[str], env: Mapping[str, str]) -> Ran:
            through(found, inner, GRAPHQL_READ, fake)
            return super().run(argv, env)

    through(found, Outer([Ran(0, "", "{}", 200, graphql_headers(3990))]), GRAPHQL_READ, fake)
    first, second = lines(found)
    assert (first.remaining, first.cost, first.cost_from) == (3997, 3, CostFrom.REMAINING)
    assert (second.remaining, second.cost, second.cost_from) == (3990, None, None)


def test_3347_a_stale_record_read_again_is_the_one_the_drop_is_taken_from(tmp_path: Path) -> None:
    """#3347: what others spent before admission read the record again is not this call's"""
    found = seeded(tmp_path, read_at=NOW - 2 * STALE)
    gh = Gh([Ran(0, "", "{}", 200, graphql_headers(2998))])
    gh.graphql_budget = Budget(3000, LIMIT, AN_HOUR, NOW)
    through(found, gh, GRAPHQL_READ, FakeClock())
    (line,) = lines(found)
    assert (line.cost, line.cost_from) == (2, CostFrom.REMAINING)


def test_s155_10_two_threads_leave_whole_lines_and_a_days_first_line_prunes_old_days(tmp_path: Path) -> None:
    found = seeded(tmp_path)
    old = CallLedger(found.folder / "calls").path(APP.name, NOW.date() - dt.timedelta(days=CALLS_DAYS + 1))
    old.parent.mkdir(parents=True)
    old.write_text("", encoding="utf-8")

    def calls() -> None:
        for _ in range(20):
            through(found, Gh([Ran(0, "", "[]")]), READ, FakeClock())

    threads = [threading.Thread(target=calls) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(lines(found)) == 80 and not old.exists()


def test_s155_10_an_unwritable_ledger_prints_one_line_and_gh_still_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    found = seeded(tmp_path)
    (found.folder / "calls").write_text("a file where the folder goes", encoding="utf-8")
    gh = Gh([Ran(0, "", "[]")])
    assert through(found, gh, READ, FakeClock()).code == 0 and len(gh.calls) == 1
    assert capsys.readouterr().err.count("call ledger") == 1


# -- S-155-11: headers keep the record


def test_s155_11_a_missing_record_is_seeded_by_the_answers_headers_with_no_probe(tmp_path: Path) -> None:
    found = BudgetRecord(tmp_path / "host" / "github")
    headers = {"x-ratelimit-remaining": "321", "x-ratelimit-limit": "5000", "x-ratelimit-reset": stamp(AN_HOUR)}
    gh = Gh([Ran(0, "", "[]", 200, {**headers, "x-ratelimit-resource": "core"})])
    through(found, gh, ["gh", "api", "repos/o/r/issues"], FakeClock())
    record = found.load(APP)
    assert (gh.probes, gh.graphql_probes) == (0, 0)
    assert record is not None and record.budgets["core"] == Budget(321, LIMIT, AN_HOUR, NOW)
    assert "graphql" not in record.budgets


def test_s155_11_a_stale_records_graphql_comes_from_the_graphql_probe(tmp_path: Path) -> None:
    found = seeded(tmp_path, read_at=NOW - 2 * STALE)
    gh = Gh([Ran(0, "", "[]")])
    gh.rest = rate_text(4000, 4000, AN_HOUR)
    gh.graphql_budget = Budget(77, LIMIT, AN_HOUR, NOW)
    through(found, gh, READ, FakeClock())
    record = found.load(APP)
    assert record is not None and record.budgets["graphql"].remaining == 77 and gh.graphql_probes == 1


# -- S-155-14: one owner of the waits


def test_s155_14_a_report_read_waits_60_120_240_on_the_secondary_limit_and_no_more(tmp_path: Path) -> None:
    # proves: S-112-10 (its waits now the budget's)
    found, fake = seeded(tmp_path), FakeClock()
    gh = Gh([Ran(1, SECONDARY)])
    assert through(found, gh, GRAPHQL_READ, fake, Priority.REPORT).code == 1
    assert (fake.slept, len(gh.calls)) == ([float(s) for s in REPORT_SECONDARY_WAITS], 4)


def test_s155_14_a_ticks_reads_carry_the_tick_priority(tmp_path: Path) -> None:
    reads = TickReads(lambda: (AS_APP, "t"), {"PATH": "/usr/bin"})
    env = reads.env()
    assert env is not None and env["SHIPMILL_GH_PRIORITY"] == "tick"


def test_s155_14_a_calls_timeout_bounds_each_run_as_an_ambiguous_failure(tmp_path: Path) -> None:
    slow = tmp_path / "gh"
    slow.write_text("#!/bin/sh\nsleep 5\n", encoding="utf-8")
    slow.chmod(0o700)
    ran = spawn([str(slow), "issue", "list"], {"PATH": "/usr/bin:/bin"}, stdin=None, timeout=0.2)
    assert ran.code == TIMED_OUT and ran.stderr is not None and "timed out" in ran.stderr
