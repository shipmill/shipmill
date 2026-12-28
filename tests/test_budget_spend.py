"""`shipmill budget spend` (S-155-13, S-169-9) and docs/retry-policy.md's rules (S-155-15)"""

import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill import ops
from shipmill.commands import budget_spend, entry
from shipmill.commands.budget_spend import By, Spent, age, read
from shipmill.domain import ShipmillError
from shipmill.forge import budget, call_ledger, gh_call, gh_kind, marked
from shipmill.forge.budget import Bucket
from shipmill.forge.call_ledger import CallLedger, CallLine, CostFrom, Result, Wait, Why, host_ledger
from shipmill.forge.gh_run import budget_folder
from shipmill.views import View

from .moved_commands import Terminal

ROOT = Path(__file__).resolve().parent.parent
NOW = dt.datetime(2026, 12, 23, 0, 30, tzinfo=dt.UTC)
APP = "app-12-demo"


def line(
    minutes: float,
    resource: str = "graphql",
    cost: int | None = 1,
    *,
    bucket: str = "host",
    caller: str = "pr_gate.py",
    command: str = "gh api graphql",
    result: Result = Result.OK,
    runs: int = 1,
    waits: tuple[Wait, ...] = (),
) -> CallLine:
    """A call `minutes` before NOW"""
    priced = resource == "graphql" and cost is not None
    return CallLine(
        at=NOW - dt.timedelta(minutes=minutes),
        ms=5,
        bucket=bucket,
        priority="session",
        resource=resource,
        kind="read",
        command=command,
        caller=caller,
        result=result,
        exit=0,
        runs=runs,
        cost=cost,
        cost_from=CostFrom.RATE_LIMIT if priced else None,
        waits=waits,
    )


@pytest.fixture
def ledger(tmp_path: Path) -> CallLedger:
    """Calls of two callers on two buckets, across midnight, one older than an hour"""
    found = host_ledger({"XDG_STATE_HOME": str(tmp_path)}, Path("/nowhere"))
    for each in (
        line(5, cost=7),
        line(45, cost=None, bucket=APP, waits=(Wait(61.5, Why.PRIMARY), Wait(7, Why.PAST_RESET))),
        line(10, "core", 1, caller="shipmill claim", command="gh api repos/demo/app"),
        line(11, "core", None, caller="shipmill claim", runs=3, result=Result.FAILED, waits=(Wait(60, Why.SECONDARY),)),
        line(12, "core", None, caller="shipmill claim", runs=0, result=Result.REFUSED, waits=(Wait(2, Why.RESERVE),)),
        line(13, "both", None, caller="shipmill claim", command="gh pr edit 3", result=Result.SPENT),
        line(14, "both", None, caller="shipmill claim", runs=0, result=Result.REFUSED),
        line(61, cost=1000),
    ):
        found.append(each)
    return found


HOUR = NOW - dt.timedelta(hours=1)
GATE = Spent("pr_gate.py", calls=2, points=7, unpriced=1, requests=0, refusals=2, waited_s=68.5)
CLAIM = Spent("shipmill claim", calls=5, points=0, unpriced=1, requests=4, refusals=4, waited_s=62.0)


# proves: S-155-13, S-169-9
def test_s169_9_the_ledgers_calls_are_summed_per_caller(ledger: CallLedger) -> None:
    """Calls, GraphQL points, REST requests, refusals by a limit and time waited, since the moment
    asked for, a day's file before included; a call whose points its line doesn't know is counted
    as one, and one that never ran is not"""
    found = read(ledger, HOUR)
    assert found.rows == (GATE, CLAIM)
    assert (found.command, found.buckets, found.since) == ("budget spend", (APP, "host"), HOUR)
    assert read(ledger, HOUR - dt.timedelta(minutes=2)).rows[0].points == 1007


# proves: S-155-13
def test_s169_9_a_bucket_and_what_the_rows_are_of(ledger: CallLedger) -> None:
    """`--bucket` keeps one bucket's calls, `--by` picks caller, command or bucket"""
    alone = read(ledger, HOUR, bucket=Bucket(APP))
    assert alone.buckets == (APP,)
    assert alone.rows == (Spent("pr_gate.py", 1, 0, 1, 0, 2, 68.5),)
    assert [row.name for row in read(ledger, HOUR, By.BUCKET).rows] == ["host", APP]
    assert {row.name: row.calls for row in read(ledger, HOUR, By.COMMAND).rows} == {
        "gh api graphql": 5,
        "gh api repos/demo/app": 1,
        "gh pr edit 3": 1,
    }
    assert read(ledger, HOUR, bucket=Bucket("app-9-none")).rows == ()


def test_s169_9_the_command_reads_the_hosts_ledger(tmp_path: Path) -> None:
    """The budget writes the ledger where the command reads it"""
    for environ in ({"XDG_STATE_HOME": str(tmp_path / "state")}, {"XDG_STATE_HOME": ""}, {}):
        assert host_ledger(environ, tmp_path).folder == budget_folder(environ, tmp_path) / "calls"
    with pytest.raises(ShipmillError, match="must be an absolute path") as raised:
        host_ledger({"XDG_STATE_HOME": "state"}, tmp_path)
    assert raised.value.fix


def test_s169_9_its_json_and_its_text(ledger: CallLedger) -> None:
    """S-155-13, S-169-5, S-169-6: one JSON object with `buckets`, `since` and `rows` beside `ok` and
    `command`; the text is the two fields and a line per row"""
    found = read(ledger, HOUR)
    out = Terminal()
    assert entry.written("budget spend", found, ["--json"], out, View.of) == 0
    record = json.loads(out.getvalue())
    assert list(record) == ["ok", "command", "buckets", "since", "rows"]
    assert record["since"] == "2026-12-22T23:30:00+00:00"
    assert record["rows"][1] == {
        "name": "shipmill claim",
        "calls": 5,
        "points": 0,
        "unpriced": 1,
        "requests": 4,
        "refusals": 4,
        "waited_s": 62.0,
    }
    out = Terminal()
    entry.written("budget spend", found, [], out, View.of)
    assert out.getvalue().splitlines() == [
        "since: 2026-12-22T23:30:00+00:00",
        f"buckets: {APP}, host",
        "name: pr_gate.py  calls: 2  points: 7  unpriced: 1  requests: 0  refusals: 2  waited_s: 68.5",
        "name: shipmill claim  calls: 5  points: 0  unpriced: 1  requests: 4  refusals: 4  waited_s: 62.0",
    ]


@pytest.mark.parametrize(
    ("text", "minutes"), [("30m", 30), ("1h", 60), ("2d", 2880), ("7d", 10080), ("168h", 10080), ("10080m", 10080)]
)
def test_s169_9_since_is_minutes_hours_or_days(text: str, minutes: int) -> None:
    assert age(text) == dt.timedelta(minutes=minutes)


@pytest.mark.parametrize("text", ["", "h", "1", "0m", "-1h", "1w", "1.5h", "8d", "169h", "9" * 30 + "d", "²h", "1 h"])
def test_s169_9_another_age_is_refused(text: str) -> None:
    """A time past the days the ledger keeps would read as nothing spent, so it is refused too"""
    with pytest.raises(ops.Refused, match="--since is a time such as"):
        age(text)


@pytest.mark.parametrize(
    "argv", [["--by", "day"], ["--bucket", "../host"], ["--json", "--text"], ["--since", "1y"], ["x"]]
)
def test_s169_9_a_bad_argument_is_a_refusal(argv: list[str]) -> None:
    with pytest.raises(ops.Refused) as raised:
        budget_spend.run(argv)
    assert [r.code for r in raised.value.refusals] == [ops.Code.BAD_ARGUMENTS]


def test_s169_9_a_broken_ledger_line_is_named(ledger: CallLedger) -> None:
    """A line shipmill didn't write is a refusal naming its file, never a sum that leaves it out"""
    path = ledger.path("host", NOW.date())
    path.write_text(path.read_text(encoding="utf-8") + "{}\n", encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"2026-12-23\.jsonl:\d+: a call line holds") as raised:
        read(ledger, HOUR)
    assert raised.value.fix


# -- S-155-15: the page states the rules, and names each constant with its value

PAGE = (ROOT / "docs" / "retry-policy.md").read_text(encoding="utf-8")


# proves: S-155-15, S-169-9
@pytest.mark.parametrize(
    ("name", "value", "said"),
    [
        ("LIMIT_TRIES", budget.LIMIT_TRIES == 4, "at most 4 runs in all (`LIMIT_TRIES`)"),
        ("PAST_RESET_SPREAD", budget.PAST_RESET_SPREAD == (5.0, 15.0), "waits 5 to 15 s (`PAST_RESET_SPREAD`)"),
        ("READ_SPREAD", budget.READ_SPREAD == (5.0, 15.0), "5 to 15 s for a read (`READ_SPREAD`)"),
        ("WRITE_SPREAD", budget.WRITE_SPREAD == (0.0, 5.0), "0 to 5 s for a write (`WRITE_SPREAD`)"),
        ("AMBIGUOUS_WAITS", budget.AMBIGUOUS_WAITS == (5, 15), "after 5 s, then 15 s (`AMBIGUOUS_WAITS`)"),
        ("SECONDARY_WAITS", budget.SECONDARY_WAITS == (60, 120), "60 s, then 120 s (`forge.budget.SECONDARY_WAITS`)"),
        (
            "REPORT_SECONDARY_WAITS",
            budget.REPORT_SECONDARY_WAITS == (60, 120, 240),
            "60, 120, then 240 s (`REPORT_SECONDARY_WAITS`",
        ),
        ("SESSION_WAIT", dt.timedelta(seconds=90) == budget.SESSION_WAIT, "waits 90 s in all (`SESSION_WAIT`)"),
        ("WAIT_MAX", dt.timedelta(minutes=5) == budget.WAIT_MAX, "5 min (`WAIT_MAX`)"),
        ("GH_PAUSE", gh_call.GH_PAUSE == 5, "after 5 s (`GH_PAUSE`"),
        ("CALLS_DAYS", call_ledger.CALLS_DAYS == 7, "kept 7 days\n(`forge.call_ledger.CALLS_DAYS`)"),
        ("GH_SPENT", "is spent until" in budget.GH_SPENT, "is spent until <time>` (`GH_SPENT`)"),
        ("REFUSED_EXIT", budget.REFUSED_EXIT == 75, "exit 75 (`REFUSED_EXIT`)"),
        ("WRITE_UNSURE", bool(gh_kind.WRITE_UNSURE), "`forge.gh_kind.WRITE_UNSURE`"),
        ("BODY_LIMIT", marked.BODY_LIMIT == 65536, "65,536 characters (`forge.marked.BODY_LIMIT`)"),
        ("SHIPMILL_GH_BUCKET", True, "`SHIPMILL_GH_BUCKET` names, else `host`"),
        ("SHIPMILL_GH_CALLER", call_ledger.CALLER_ENV == "SHIPMILL_GH_CALLER", "caller (`SHIPMILL_GH_CALLER`"),
        ("SECONDARY_HOLD", True, "10 min hold (`SECONDARY_HOLD`)"),
        ("budget spend", True, "`shipmill budget spend` sums those lines"),
    ],
)
def test_s169_9_the_retry_page_states_each_rule_with_its_constant(name: str, value: bool, said: str) -> None:
    """S-155-15: the page names each constant beside the number the code holds"""
    assert value, f"{name} changed in the code: change the page with it (D-174)"
    assert said in PAGE, name


def test_s169_9_d_188_is_in_the_decisions_log() -> None:
    """S-155-15: D-188 is recorded, and the page is binding under it"""
    decisions = (ROOT / "docs" / "decisions.md").read_text(encoding="utf-8")
    assert "\n## D-188: Every gh call" in decisions
    assert "(spec 155, D-188)" in PAGE
