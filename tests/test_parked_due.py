"""Spec 092 (#1658): triage_state.py --parked-days reads a TRIAGED issue with nothing new on it
for that long as PARKED_DUE, a tier 6 action, and watch_state.py passes [agents] parked_days"""

import datetime as dt
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import item_rules
from shipmill.commands import state_triage
from shipmill.state import triage as triage_state
from shipmill.triage_states import issue_bucket

from . import items, verdicts, watch_out
from .conftest import at_origin_head
from .moved_commands import help_of
from .moved_commands import refusal as refused
from .test_spec_unsplit import native, origin
from .test_triage_state import comment, first_page, open_issue, read_rows, run_script

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

WATCH = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
NOW = dt.datetime(2026, 11, 20, 12, 0, tzinfo=dt.UTC)
TRIAGED_ON = "2026-11-02T09:00:00Z"
NOTE = "triaged 2026-11-02, nothing since ({n} d): plan, postpone, or close"
LONG_AGO = "2001-01-01T00:00:00Z"  # 7 days or more before any run of these tests


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def triaged(updated: str, labels: tuple[str, ...] = (), number: int = 7) -> dict[str, Any]:
    """An open issue triaged as clarify on TRIAGED_ON, last updated at ``updated``"""
    item = open_issue(number, [comment(verdicts.verdict("clarify", ": which flag?"), TRIAGED_ON)], labels)
    item["updatedAt"] = updated
    return item


def ago(days: float) -> str:
    return (NOW - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def read(ts: ModuleType, item: dict[str, Any], days: int) -> tuple[str, str]:
    found: tuple[str, str] = item_rules.parked_due(item, ("TRIAGED", ""), "Triage:", days, NOW)
    return found


def test_s092_11_triaged_7_days_ago_or_more_reads_parked_due_and_6_days_triaged(ts: ModuleType) -> None:
    assert read(ts, triaged(ago(7)), 7) == ("PARKED_DUE", NOTE.format(n=7))
    assert read(ts, triaged(ago(18.5)), 7) == ("PARKED_DUE", NOTE.format(n=18))
    assert read(ts, triaged(ago(6)), 7) == ("TRIAGED", "")
    assert read(ts, triaged(ago(7 - 1 / 86400)), 7) == ("TRIAGED", "")  # a second short
    assert read(ts, triaged(ago(400)), 0) == ("TRIAGED", "")  # 0: never


def test_s092_11_only_a_triaged_reading_turns_parked_due(ts: ModuleType) -> None:
    item = triaged(ago(30))
    for other in (("NEEDS_PR", ""), ("BLOCKED", "o/r#3:open"), ("POSTPONED", ""), ("NEW", "")):
        assert item_rules.parked_due(item, other, "Triage:", 7, NOW) == other
    assert item_rules.parked_due(item, ("TRIAGED", "#5:closed"), "Triage:", 7, NOW) == ("PARKED_DUE", NOTE.format(n=30))


@pytest.mark.parametrize("label", ["goal-plan", "opportunity"])
def test_s092_12_a_goal_plan_or_an_opportunity_keeps_reading_triaged(ts: ModuleType, label: str) -> None:
    for days in (6, 7, 30, 400):
        assert read(ts, triaged(ago(days), (label, "bug")), 7) == ("TRIAGED", "")


def test_s092_11_the_script_reads_parked_due_and_exits_1_with_the_flag(tmp_path: Path) -> None:
    proc = run_script(tmp_path, [triaged(LONG_AGO)], "--parked-days", "7")
    assert proc.returncode == 1, proc.stderr  # an action
    (row,) = read_rows(proc)
    assert row[:2] == (7, "PARKED_DUE") and row[2].startswith("triaged 2026-11-02, nothing since (")
    assert row[2].endswith(" d): plan, postpone, or close")


@pytest.mark.parametrize("flag", [(), ("--parked-days", "0")])
def test_s092_11_without_the_flag_or_with_0_it_reads_triaged_as_before(tmp_path: Path, flag: tuple[str, ...]) -> None:
    proc = run_script(tmp_path, [triaged(LONG_AGO)], *flag)
    assert proc.returncode == 0, proc.stderr  # TRIAGED is no action
    assert read_rows(proc) == [(7, "TRIAGED", "")]


@pytest.mark.parametrize("label", ["goal-plan", "opportunity"])
def test_s092_12_the_script_keeps_a_proposal_triaged(tmp_path: Path, label: str) -> None:
    proc = run_script(tmp_path, [triaged(LONG_AGO, (label,))], "--parked-days", "7")
    assert proc.returncode == 0, proc.stderr
    assert [r[:2] for r in read_rows(proc)] == [(7, "TRIAGED")]


def handed(updated: str, by: str = "OWNER") -> dict[str, Any]:
    """A user's request #7 triage handed to product intake (newest triage comment
    `Triage: **opportunity**` by an author of association ``by``), last updated at ``updated``"""
    item = triaged(updated)
    item["comments"]["nodes"].append(
        {
            "body": verdicts.verdict("opportunity", ": handed to product intake"),
            "createdAt": "2026-11-03T09:00:00Z",
            "author": {"login": "maintainer", "__typename": "User"},
            "authorAssociation": by,
        }
    )
    return item


def test_s092_12_a_request_handed_to_intake_keeps_reading_triaged(ts: ModuleType) -> None:
    for days in (7, 8, 30, 400):
        assert read(ts, handed(ago(days)), 7) == ("TRIAGED", "")
    # an outsider's verdict (D-16) neither spares a request nor makes one
    note = "triaged 2026-11-02, nothing since (8 d): plan, postpone, or close"
    assert read(ts, handed(ago(8), by="NONE"), 7) == ("PARKED_DUE", note)


def test_s092_12_the_script_keeps_a_grouped_request_triaged(tmp_path: Path) -> None:
    opportunity = triaged(LONG_AGO, ("opportunity",), number=8)
    opportunity["body"] = items.opportunity(["#7"], rest="## Outcome\n\nFaster")
    opportunity["createdAt"] = "2026-09-01T09:00:00Z"  # as the read asks: the body's facts hold its item pair
    proc = run_script(tmp_path, [handed(LONG_AGO), opportunity], "--parked-days", "7")
    assert proc.returncode == 0, proc.stderr  # nothing for an agent: both wait on the maintainer
    rows = {r["number"]: r for r in map(json.loads, proc.stdout.splitlines())}
    assert {n: r["state"] for n, r in rows.items()} == {7: "TRIAGED", 8: "TRIAGED"}
    assert rows[7]["grouped"] == [8]  # S-094-6's link to its opportunity stays


@pytest.mark.parametrize("value", ["-1", "x", "7.5", "91", "", " 7"])
def test_s092_11_a_bad_parked_days_exits_2_with_argparses_error(value: str) -> None:
    said = refused("state", "triage", "o/r", "--parked-days", value)
    assert "argument --parked-days: must be a whole number of days from 0 to 90" in said


def test_s092_11_the_help_and_docstring_name_the_state(ts: ModuleType) -> None:
    assert "PARKED_DUE" in str(state_triage.__doc__)
    shown = help_of("state", "triage")
    assert "PARKED_DUE" in shown and "--parked-days" in shown


def test_s092_13_parked_due_is_an_action_of_triage_the_watch_and_the_status_picture(
    ts: ModuleType, ws: ModuleType
) -> None:
    assert "PARKED_DUE" in ts.ACTION and "PARKED_DUE" in ws.TRIAGE_ACTION
    assert issue_bucket("PARKED_DUE") == "to triage"


@pytest.mark.parametrize(
    ("config", "days"),
    [
        ("", 0),  # no [agents]: no gate, nothing parked is due
        ("[agents]\n", 7),
        ("[agents]\nparked_days = 0\n", 0),
        ("[agents]\nparked_days = 12\n", 12),
        ("[agents]\nparked_days = 90\n", 90),
    ],
)
def test_s092_13_the_watch_reads_agents_parked_days(ws: ModuleType, tmp_path: Path, config: str, days: int) -> None:
    w = ws.configured(ws.whole(config), tmp_path)
    assert ws.triage_asked(w).setup.parked_days == days


@pytest.mark.parametrize("value", ["-1", "91", "7.5", "true", '"7"'])
def test_s092_13_the_watch_refuses_a_bad_parked_days_naming_the_key(ws: ModuleType, tmp_path: Path, value: str) -> None:
    with pytest.raises(ws.Refused, match=r"\[agents\]:? parked_days must be"):
        ws.configured(ws.whole(f"[agents]\nparked_days = {value}\n"), tmp_path)


# The stand-in gh for a configured --tier 6 run: GraphQL answers triage_state.py's first page
# from a file, an issue list (the upgrade issues) none; any other call fails the run
FAKE_GH = """#!{python}
import json, os, sys
args = sys.argv[1:]
if args[:2] == ["api", "graphql"]:
    print(json.dumps({{"data": {{"repository": json.loads(open(os.environ["FAKE_FIRST"]).read())}}}}))
elif args[:2] == ["issue", "list"]:
    print("[]")
else:
    sys.stderr.write("unexpected gh call: " + " ".join(args) + "\\n")
    sys.exit(1)
"""


def tier_6(tmp_path: Path, agents: str, nodes: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]]]:
    """watch_state.py --json --tier 6 as the gate runs it, in a checkout whose config's [agents]
    table is ``agents`` and whose origin/main holds no spec: its exit code and rows"""
    work, _ = origin(tmp_path, {"docs/specs/README.md": "status: approved\n"})
    (work / ".github").mkdir()
    (work / ".github" / "shipmill.toml").write_text(
        f'name = "demo"\nmode = "off"\n[agents]\nprompt = "/t"\n{agents}', encoding="utf-8"
    )
    at_origin_head(work)
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    (fakes / "gh").write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
    (fakes / "gh").chmod(0o700)
    (tmp_path / "first.json").write_text(json.dumps(first_page(nodes)), encoding="utf-8")
    known = tmp_path / "known.json"
    known.write_text(
        json.dumps({"default_branch": "main", "held": False, "prs": [], "incidents": [], "runs": []}), encoding="utf-8"
    )
    git_path = shutil.which("git")
    assert git_path is not None
    env = {
        "XDG_STATE_HOME": str(tmp_path / "host-state"),
        "PATH": os.pathsep.join([str(fakes), str(Path(git_path).parent), "/usr/bin", "/bin"]),
        "HOME": str(tmp_path),
        "FAKE_FIRST": str(tmp_path / "first.json"),
    }
    cmd = [sys.executable, str(WATCH), "o/r", "--repo-dir", str(work), "--json", "--tier", "6", "--known", str(known)]
    # a current directory without docs/product.md: triage_state.py's spec 111 reads stay off
    done = watch_out.watched(subprocess.run(cmd, capture_output=True, text=True, env=env, check=False, cwd=tmp_path))
    assert done.returncode in (0, 1), done.stderr
    # the ISSUES rows: spec 086's chain walk, which the stand-in doesn't answer, adds its CHAIN_UNREADABLE
    rows = [json.loads(r) for r in done.stdout.splitlines()]
    return done.returncode, [r for r in rows if r["state"] == "ISSUES"]


def test_s092_13_a_tier_6_read_passes_parked_days_and_hands_parked_due_as_an_agents_row(tmp_path: Path) -> None:
    nodes = [native(triaged(LONG_AGO)), native(triaged(LONG_AGO, ("opportunity",), number=8))]
    code, rows = tier_6(tmp_path, "parked_days = 7\n", nodes)
    assert code == 1
    assert [(r["state"], r["detail"], r["agent"]) for r in rows] == [("ISSUES", "PARKED_DUE #7", True)]


def test_s092_13_a_tier_6_read_without_the_key_passes_the_default_7(tmp_path: Path) -> None:
    code, rows = tier_6(tmp_path, 'mode = "headless"\n', [native(triaged(LONG_AGO))])
    assert code == 1 and [r["detail"] for r in rows] == ["PARKED_DUE #7"]  # D-117


def test_s092_13_a_tier_6_read_with_parked_days_0_hands_nothing(tmp_path: Path) -> None:
    code, rows = tier_6(tmp_path, "parked_days = 0\n", [native(triaged(LONG_AGO))])
    assert (code, rows) == (0, [])
