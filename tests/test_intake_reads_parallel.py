"""#1979: intake_state.py --plans --projects --no-goal-triggers, what `status --summary` and
`queue` read through watch_state.py --open-items, starts the reads that take no other read's
result at once, beside each other, and joins them in the order the rows are built: the output,
the exit code, and a failed read's message are the serial run's. Run with
a fake gh on PATH that records its calls"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from .conftest import inited_checkout
from .intake_out import intake_run, intake_text
from .test_intake_plans import plan
from .test_intake_projects import head
from .test_intake_state import issue, opportunity
from .test_product_kinds import direction as product_doc

BOT = "shipmill-app[bot]"
FLAGS = ("--plans", "--projects", "--no-goal-triggers")

FAKE_GH = """
import json, sys, time
from pathlib import Path

here = Path(__file__).parent
data = json.loads((here / "gh.json").read_text())
query = next(a[len("query="):] for a in sys.argv if a.startswith("query="))
label = next((a[len("label="):] for a in sys.argv if a.startswith("label=")), None)
page = lambda nodes: {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}
if "pullRequests(" in query:
    read, repo = "pulls", {"specs": None, "pullRequests": page([])}
elif 'labels: ["project"], states: OPEN' in query:
    read, repo = "open heads", {"issues": page(data["heads"])}
elif 'labels: ["project"], states: CLOSED' in query:
    read, repo = "closed heads", {"issues": page([])}
elif label == "opportunity":
    read, repo = "opportunities", {"issues": page(data["opportunities"])}
elif label == "goal-plan" and "states: OPEN" in query:
    read, repo = "open plans", {"issues": page([p for p in data["plans"] if p["state"] == "OPEN"])}
elif label == "goal-plan":
    read, repo = "plans", {"issues": page(data["plans"])}
elif label == "planned":
    read, repo = "accepted", {"issues": page(data["accepted"])}
elif "issues(states: OPEN" in query:
    read, repo = "open issues", {"hasDiscussionsEnabled": False, "issues": page(data["opened"])}
else:
    sys.exit(f"unexpected query: {query}")
log = here / "calls.log"
with log.open("a") as out:
    out.write(json.dumps([read, "start", time.time()]) + "\\n")
time.sleep(data["delay"])
with log.open("a") as out:
    out.write(json.dumps([read, "end", time.time()]) + "\\n")
if read in data["fail"]:
    sys.exit(data["fail"][read])
print(json.dumps({"data": {"repository": repo}}))
"""
# As intake_state.py printed them when it read one query after another, for the same data: plan
# #20's pair reads it (spec 160), overdue, so no held head starts (S-106-14)
SERIAL_TEXT = (
    "intake autonomy: propose\n"
    "#12    NO_REASON        Issue 12  [1 requests, +1 0; closed as not planned with no comment]\n"
    "#11    ACCEPTED         Issue 11  [1 requests, +1 0; hand it to triage's spec gate]\n"
    "#10    OPPORTUNITY_OPEN Issue 10  [1 requests, +1 0]\n"
    "#20    PLAN_OVERDUE     Issue 20  [G-1; answer by 2026-10-08]\n"
    "PROJECT_HELD      #7      no check issue  Head 7\n"
)
SERIAL_JSON = (
    '{"autonomy": "propose", "overdue": ["o/r#20"]}\n'
    '{"kind": "opportunity", "members": [3], "note": "closed as not planned with no comment", "number": 12, '
    '"state": "NO_REASON", "thumbs": 0, "title": "Issue 12"}\n'
    '{"association": null, "author": null, "handed": null, "kind": "opportunity", "members": [2], '
    '"note": "hand it to triage\'s spec gate", "number": 11, "state": "ACCEPTED", "thumbs": 0, "title": "Issue 11"}\n'
    '{"kind": "opportunity", "members": [1], "note": "", "number": 10, "state": "OPPORTUNITY_OPEN", "thumbs": 0, '
    '"title": "Issue 10"}\n'
    '{"answer_by": "2026-10-08", "association": "NONE", "author": "shipmill-app[bot]", "goal": "G-1", '
    '"kind": "plan", "note": "answer by 2026-10-08", "number": 20, "state": "PLAN_OVERDUE", "title": "Issue 20"}\n'
    '{"check": null, "holder": "start", "kind": "project", "note": "no check issue", "number": 7, '
    '"parts": {"closed": 0, "open": 0}, "state": "PROJECT_HELD", "title": "Head 7"}\n'
)
# The reads the serial run made: each once, and the plans' three only with a goal to plan
EVERY_READ = [
    "accepted",
    "closed heads",
    "open heads",
    "open issues",
    "open plans",
    "opportunities",
    "plans",
    "pulls",
]


def direction(*goals: str) -> str:
    """A `docs/product.md` with these goals"""
    return product_doc("".join(f"- {g}: goal {g}. Check: it holds. By: 2099-12-31\n" for g in goals))


def run_intake(
    tmp_path: Path,
    *flags: str,
    goals: tuple[str, ...] = ("G-1",),
    fail: dict[str, str] | None = None,
    delay: float = 0.0,
    text: str | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[list[Any]]]:
    checkout = tmp_path / "checkout"
    inited_checkout(checkout)
    (checkout / "docs").mkdir(parents=True)
    (checkout / "docs" / "product.md").write_text(text or direction(*goals), encoding="utf-8")
    fakes = tmp_path / "bin"
    fakes.mkdir()
    gh = {
        "opened": [issue(1), issue(2), issue(3)],
        "opportunities": [
            opportunity(10, "- #1"),
            opportunity(11, "- #2", labels=("planned",)),
            opportunity(12, "- #3", "Not now.", state="CLOSED", reason="NOT_PLANNED", closed_at="2026-11-20T10:00:00Z"),
        ],
        "accepted": [{"number": 11, "timelineItems": {"nodes": []}, "parent": None}],
        "plans": [plan(20, "G-1")],
        "heads": [head(7)],
        "fail": fail or {},
        "delay": delay,
    }
    (fakes / "gh.json").write_text(json.dumps(gh), encoding="utf-8")
    (fakes / "gh").write_text(f"#!{sys.executable}\n{FAKE_GH}", encoding="utf-8")
    (fakes / "gh").chmod(0o755)
    env = {"XDG_STATE_HOME": str(tmp_path / "host-state"), "PATH": f"{fakes}:/usr/bin:/bin"}
    read = intake_run if "--json" in flags else intake_text
    proc = read(checkout, env, "o/r", "--bot-login", BOT, *flags)
    log = fakes / "calls.log"
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return proc, calls


def started(calls: list[list[Any]]) -> list[str]:
    return sorted(read for read, edge, _ in calls if edge == "start")


def overlapped(calls: list[list[Any]]) -> bool:
    """Whether a read started before another one ended"""
    spans: dict[str, list[float]] = {}
    for read, _, at in calls:
        spans.setdefault(read, []).append(at)
    pairs = [(a, b) for a in spans.values() for b in spans.values() if a is not b]
    return any(a[0] < b[1] and b[0] < a[1] for a, b in pairs)


def test_1979_the_rows_and_the_exit_are_the_serial_reads(tmp_path: Path) -> None:
    proc, calls = run_intake(tmp_path, *FLAGS)
    assert (proc.returncode, proc.stdout, proc.stderr) == (1, SERIAL_TEXT, "")
    assert started(calls) == EVERY_READ  # each read once, none the serial run didn't make
    lines, _ = run_intake(tmp_path / "json", *FLAGS, "--json")
    assert (lines.returncode, lines.stdout, lines.stderr) == (1, SERIAL_JSON, "")


def test_1979_the_reads_run_beside_each_other(tmp_path: Path) -> None:
    proc, calls = run_intake(tmp_path, *FLAGS, delay=1.0)
    assert (proc.returncode, proc.stdout) == (1, SERIAL_TEXT), proc.stderr
    assert started(calls) == EVERY_READ
    assert overlapped(calls)
    first = min(at for _, edge, at in calls if edge == "start")
    # one after another, the second read would start a whole delay after the first
    early = {read for read, edge, at in calls if edge == "start" and at - first < 0.8}
    # every read that takes no other's result starts at once
    assert {"open issues", "opportunities", "open heads", "closed heads", "open plans"} <= early


@pytest.mark.parametrize(
    ("fail", "message"),
    [
        ({"open issues": "boom: open issues", "opportunities": "boom: opportunities"}, "boom: open issues\n"),
        ({"opportunities": "boom: opportunities", "open heads": "boom: heads"}, "boom: opportunities\n"),
        ({"open plans": "boom: open plans", "closed heads": "boom: closed heads"}, "boom: closed heads\n"),
        ({"accepted": "boom: accepted", "pulls": "boom: pulls", "plans": "boom: plans"}, "boom: accepted\n"),
        ({"pulls": "boom: pulls", "open heads": "boom: heads"}, "boom: pulls\n"),
    ],
    ids=["first two", "opportunities", "closed heads", "accepted", "pulls"],
)
def test_1979_a_failed_read_stops_the_run_with_the_serial_runs_message(
    tmp_path: Path, fail: dict[str, str], message: str
) -> None:
    proc, _ = run_intake(tmp_path, *FLAGS, fail=fail)
    assert (proc.returncode, proc.stdout, proc.stderr) == (2, "", message)


def test_s169_26_a_direction_it_cant_read_refuses_the_run_before_any_call(tmp_path: Path) -> None:
    """Strictly, naming the file, where the script once made its first reads beside `product show`'s"""
    proc, calls = run_intake(tmp_path, *FLAGS, text="# Acme\n\n## Goals\n\n- G-1\n")
    assert (proc.returncode, proc.stdout, calls) == (2, "", [])
    assert "docs/product.md is not well formed" in proc.stderr
