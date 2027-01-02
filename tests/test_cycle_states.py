"""Spec 041, #716: triage_state.py reads CYCLE, ship-watch reports CHAIN_CYCLE, and status
and the fleet count both"""

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.gate.item_status import parse_issues
from shipmill.domain.gate.status_report import StatusVerdict, TakenBy, Work, WorkKind
from shipmill.domain.items import triage_rows
from shipmill.domain.reference import ItemRef
from shipmill.ops.status_report import Row, report

from . import chains_out, fleet_out, questions, threads, triage_rules, verdicts, watch_out
from .status_said import steps
from .test_chains_show import GATED, triage_lines, trusted_only
from .test_chains_show import Forge as ShowForge
from .test_status_picture import REPO as STATUS_REPO
from .test_status_picture import facts
from .test_triage_human import BOT, node, person, run_script, said
from .test_triage_state import first_page, forward, open_issue

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

ROOT = Path(__file__).resolve().parents[1]
TRIAGE = ROOT / "skills" / "github-issue-triage"
WATCH = ROOT / "skills" / "github-ship-watch"
REPO = ("o", "r")
TRIAGED = said(verdicts.verdict("implement"), "2026-09-01T10:00:00Z")  # D-62: by the App, the --bot-login
QUESTION = questions.question("which link is wrong?", to="amy")


def load(name: str, path: Path) -> ModuleType:
    sys.path.insert(0, str(path.parent))  # chains imports triage_state, as when run from its folder
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module  # dataclasses look their module up by name
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
    return module


@pytest.fixture(scope="module")
def ch() -> ModuleType:
    return chains_out


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


@pytest.fixture(scope="module")
def fl() -> ModuleType:
    return fleet_out


def issue(
    number: int,
    body: str = "",
    labels: tuple[str, ...] = (),
    comments: tuple[dict[str, Any], ...] = (),
    association: str = "OWNER",
    triaged: bool = True,
    blocked_by: tuple[str, ...] = (),
    children: tuple[str, ...] = (),
) -> dict[str, Any]:
    """An open issue of o/r an OWNER opened, triaged unless said otherwise, each person's typed
    comment read by the App as a session reads it (threads.read_typed, spec 160 section 3)"""
    item = open_issue(number, [*([TRIAGED] if triaged else []), *comments], labels=labels)
    item["body"] = body
    item["author"] = {"__typename": "User", "login": "amy" if association == "OWNER" else "mallory"}
    item["authorAssociation"] = association
    item["blockedBy"] = forward([node(r) for r in blocked_by])
    item["subIssues"] = forward([node(r) for r in children])
    return threads.read_typed(item, BOT, repo="o/r")


def states(
    tmp_path: Path, *items: dict[str, Any], flags: tuple[str, ...] = ()
) -> tuple[int, dict[int, tuple[str, str]]]:
    where = tmp_path / f"run{len(list(tmp_path.iterdir()))}"
    where.mkdir()
    done = run_script(where, first_page(list(items)), *flags)
    assert done.returncode in (0, 1), done.stderr
    rows = [json.loads(line) for line in done.stdout.splitlines()]
    return done.returncode, {r["number"]: (r["state"], r["note"]) for r in rows}


def test_s041_12_an_issue_on_a_cycle_of_the_repos_open_issues_reads_cycle(tmp_path: Path) -> None:
    # #3 and #5 hold each other; #9 waits on the cycle without being on it; #11 names #3
    # but is untriaged, so its holds aren't read and the loop through it is none
    code, found = states(
        tmp_path,
        issue(3, blocked_by=("o/r#5",)),
        issue(5, "Build it.\n", blocked_by=("o/r#3",)),
        issue(9, blocked_by=("o/r#3",)),
        issue(11, blocked_by=("o/r#3",), triaged=False),
    )
    assert found[3] == ("CYCLE", "cycle o/r#3 -> o/r#5 -> o/r#3 | o/r#5:open(native)")
    assert found[5] == ("CYCLE", "cycle o/r#3 -> o/r#5 -> o/r#3 | o/r#3:open(native)")
    assert found[9][0] == "BLOCKED" and found[11][0] == "NEW"
    assert code == 1
    # A loop through the forge's own relations, cased as GitHub spells them, is a cycle too
    _, native = states(tmp_path, issue(3, blocked_by=("O/R#5",)), issue(5, children=("o/r#3",)))
    assert native[3][1].startswith("cycle o/r#3 -> o/r#5 -> o/r#3 | ")
    assert native[5][0] == "CYCLE"


def test_s041_12_cycles_reads_only_open_issues_whose_holds_triage_reads() -> None:
    assert "CYCLE" in triage_rows.ACTION
    loop = [("o", "r", 3), ("o", "r", 5), ("o", "r", 3)]
    two = [issue(3, blocked_by=("o/r#5",)), issue(5, blocked_by=("o/r#3",))]
    assert triage_rules.cycles(two, REPO, set(), BOT) == {3: loop, 5: loop}
    # A person's item counts as triaged from the start
    held = person()
    held["blockedBy"] = forward([node("o/r#5")])
    held["number"] = 3
    assert triage_rules.cycles([held, two[1]], REPO, set(), BOT) == {3: loop, 5: loop}
    # A closed hold isn't among the open issues; an UNTRUSTED one has no links; another
    # repo's issue of the same number is no link; an issue naming itself is no loop
    assert triage_rules.cycles(two[:1], REPO, set(), BOT) == {}
    assert triage_rules.cycles(two, REPO, {5}, BOT) == {}
    assert triage_rules.cycles([issue(3, blocked_by=("x/y#5",)), two[1]], REPO, set(), BOT) == {}
    assert triage_rules.cycles([issue(3, blocked_by=("o/r#3",))], REPO, set(), BOT) == {}


def test_s041_12_with_trusted_only_no_loop_runs_through_an_untrusted_issue(tmp_path: Path) -> None:
    outsider = issue(5, blocked_by=("o/r#3",), association="NONE")
    _, found = states(tmp_path, issue(3, blocked_by=("o/r#5",)), outsider, flags=("--trusted-only",))
    assert found[5][0] == "UNTRUSTED" and found[3][0] == "BLOCKED"
    _, everyone = states(tmp_path, issue(3, blocked_by=("o/r#5",)), outsider)
    assert everyone[3][0] == "CYCLE" and everyone[5][0] == "CYCLE"


def test_s041_13_a_loop_waits_on_its_malformed_or_needs_decision_issue(tmp_path: Path) -> None:
    loop = "cycle o/r#3 -> o/r#5 -> o/r#9 -> o/r#3"
    # #9 labelled needs-decision: it waits on the question, and so do the others
    asked = issue(9, blocked_by=("o/r#3",), labels=("needs-decision",))
    code, found = states(tmp_path, issue(3, blocked_by=("o/r#5",)), issue(5, blocked_by=("o/r#9",)), asked)
    assert found[9] == ("NEEDS_DECISION", "labelled, no question")
    assert found[3] == ("BLOCKED", f"{loop} waits on o/r#9 | o/r#5:open(native)")
    assert found[5] == ("BLOCKED", f"{loop} waits on o/r#9 | o/r#9:open(native)")
    assert code == 0  # the question waits on the maintainer: no session starts
    # Answered, it reads DECIDED and the others still wait until the label comes off
    reply = said("1", "2026-09-03T10:00:00Z", by="amy", association="OWNER", bot=False)
    answered = issue(
        9, labels=("needs-decision",), comments=(said(QUESTION, "2026-09-02T10:00:00Z"), reply), blocked_by=("o/r#3",)
    )
    _, found = states(tmp_path, issue(3, blocked_by=("o/r#5",)), issue(5, blocked_by=("o/r#9",)), answered)
    assert found[9][0] == "DECIDED" and found[3][1].startswith(f"{loop} waits on o/r#9")


@pytest.mark.parametrize(
    ("other", "flags", "state"),
    [
        ({"association": "NONE"}, ("--trusted-only",), "UNTRUSTED"),
        # with a coordinator: without one, a report nobody linked or took reads UPSTREAM_UNOWNED (#1487)
        ({"labels": ("upstream",)}, ("--home", "acme/product"), "UPSTREAM"),
        ({"labels": ("needs-decision",)}, (), "NEEDS_DECISION"),
        (
            {
                "labels": ("needs-decision",),
                "comments": (
                    said(QUESTION, "2026-09-02T10:00:00Z"),
                    said("2", "2026-09-03T10:00:00Z", by="amy", association="OWNER", bot=False),
                ),
            },
            (),
            "DECIDED",
        ),
        (
            {
                "labels": ("decided",),
                "comments": (
                    said(
                        questions.decided("interpretation", dt.datetime(2026, 9, 9, tzinfo=dt.UTC), "kept the link"),
                        "2026-09-02T10:00:00Z",
                    ),
                    said("veto: keep it", "2026-09-03T10:00:00Z", by="amy", association="OWNER", bot=False),
                ),
            },
            (),
            "VETOED",
        ),
    ],
)
def test_s041_13_an_issue_on_a_cycle_reads_its_gated_state(
    tmp_path: Path, other: dict[str, Any], flags: tuple[str, ...], state: str
) -> None:
    _, found = states(tmp_path, issue(3, blocked_by=("o/r#5",)), issue(5, blocked_by=("o/r#3",), **other), flags=flags)
    assert found[5][0] == state


def test_s041_13_off_milestone_and_the_earlier_states_win_over_cycle() -> None:
    loop = [("o", "r", 3), ("o", "r", 5), ("o", "r", 3)]
    item = issue(3, blocked_by=("o/r#5",))
    verdict = triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT, cycle=(loop, None))
    assert verdict == ("CYCLE", "cycle o/r#3 -> o/r#5 -> o/r#3 | o/r#5:open(native)")
    item["parent"] = {"number": 1, "repository": {"nameWithOwner": "o/r"}, "milestone": {"title": "v1"}}
    verdict = triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT, cycle=(loop, None))
    assert verdict == ("OFF_MILESTONE", "parent #1 is in milestone v1, this is in no milestone")
    # CYCLE before BLOCKED and a person's HANDOFF_DUE
    held = person()
    held["blockedBy"] = forward([node("o/r#5")])
    found = triage_rules.classify_open(held, "Triage:", "postponed", {}, None, REPO, BOT, {}, cycle=(loop, None))
    assert found[0] == "CYCLE"


def test_s041_14_cycle_and_malformed_depends_are_triage_actions_in_the_watch_status_and_fleet(
    ws: ModuleType, fl: ModuleType
) -> None:
    # narrowed by S-160-23 (#2960): MALFORMED_DEPENDS is retired, so CYCLE beside another action
    assert "CYCLE" in ws.TRIAGE_ACTION and "MALFORMED_DEPENDS" not in ws.TRIAGE_ACTION
    rows_of = ((3, "CYCLE"), (4, "HOLD_UNLINKED"))
    triage = "\n".join(
        json.dumps({"number": n, "state": s, "title": "t", "note": ""}) for n, s in (*rows_of, (5, "BLOCKED"))
    )
    rows = ws.intake("o/r", 1, triage, [], lambda n: [])
    assert [(r.state, r.detail) for r in rows] == [
        ("ISSUES", "CYCLE #3; HOLD_UNLINKED #4"),
        ("ISSUES_OPEN", "BLOCKED #5"),
    ]
    # The fleet counts the watch's ISSUES row as an action
    [issues] = fl.watch_rows("o/r", json.dumps(rows[0].json()))
    assert issues.action
    # Status lists both as an agent's to triage, never as waiting on something
    listed = "".join(f"{json.dumps({'number': n, 'state': s, 'title': 't', 'note': ''})}\n" for n, s in rows_of)
    found = report(facts(issues=parse_issues(listed)))
    to_triage = [Work(ItemRef(STATUS_REPO, n), "t", WorkKind.TRIAGE, TakenBy.GATE) for n in (3, 4)]
    assert list(found.next.items) == to_triage
    assert (found.waits_on_others.total, found.unplaced.total) == (0, 0)


def test_s041_15_ship_watch_reports_one_chain_cycle_per_loop_through_another_repo(
    ch: ModuleType, ws: ModuleType
) -> None:
    forge = ShowForge(ch)
    forge.issue("o/r#3", depends=["x/b#2"])
    forge.issue("x/b#2", depends=["o/r#3"])
    forge.issue("o/r#5", depends=["#6"])  # a loop wholly in o/r: its triage reads CYCLE
    forge.issue("o/r#6", depends=["#5"])
    forge.configs = {"o/r": GATED, "x/b": GATED}
    forge.collaborators = {("o/r", "alice")}  # x/b#2's author, trusted by o/r
    starts = triage_lines((3, "BLOCKED"), (5, "CYCLE"), (6, "CYCLE"))
    rows = ws.chain_rows("o/r", starts, None, trusted_only(ch, forge))
    assert [(r.state, r.subject, r.detail) for r in rows] == [("CHAIN_CYCLE", "o/r#3", "o/r#3 -> x/b#2 -> o/r#3")]
    assert rows[0].fix == f"answer which link is wrong and remove it: {ws.fix_cli()} script chains show o/r#3"
    assert rows[0].json()["agent"] is False
    assert "CHAIN_CYCLE" in ws.ACTION and "CHAIN_CYCLE" not in ws.AGENT


def test_s041_15_status_and_the_fleet_count_chain_cycle_with_the_chain_rows(fl: ModuleType) -> None:
    fix = "answer which link is wrong and remove it: uv run --no-project python chains.py show o/r#3"
    found = report(facts(Row("CHAIN_CYCLE", "o/x#3", "o/x#3 -> a/b#2 -> o/x#3", False, fix=fix)))
    assert found.verdict is StatusVerdict.WAITS_ON_YOU
    ((action, about, step),) = steps(found)
    assert (action, step) == ("do", fix)
    assert about.startswith("items of several repositories wait on each other: ")
    assert about.endswith("o/x#3 -> a/b#2 -> o/x#3")
    cycle = {"state": "CHAIN_CYCLE", "subject": "o/x#3", "detail": "o/x#3 -> a/b#2 -> o/x#3", "agent": False}
    [counted] = fl.watch_rows("o/x", json.dumps(cycle))
    assert counted.action


def test_s041_16_the_docs_say_the_strict_shape_cycle_and_chain_cycle() -> None:
    rubric = (TRIAGE / "references" / "triage-rubric.md").read_text(encoding="utf-8")
    links = rubric.split("## Links between issues", 1)[1].split("\n## ", 1)[0]
    assert "**Text holds nothing:**" in links  # spec 160: no strict shape, a reading records a line
    assert "closes a cycle:" in links
    flags = rubric.split("## Flags from `triage_state.py`", 1)[1]
    assert "MALFORMED_DEPENDS" not in flags and "UNFILLED" not in flags and "\n| CYCLE | " in flags
    assert "`cycle <loop> waits on owner/repo#N`" in flags
    comments = (TRIAGE / "references" / "comments.md").read_text(encoding="utf-8")
    cycle = comments.split("## A cycle", 1)[1].split("\n## ", 1)[0]
    assert "one option per link of the loop" in cycle
    assert "<!-- shipmill:needs-decision zone=implementation to={maintainer} -->" in cycle
    skill = (TRIAGE / "references" / "flags.md").read_text(encoding="utf-8")
    assert "- **CYCLE:**" in skill and "MALFORMED_DEPENDS" not in skill and "UNFILLED" not in skill
    chains = (TRIAGE / "references" / "chains.md").read_text(encoding="utf-8")
    assert "`CYCLE (<loop>)`" in chains and "MALFORMED_DEPENDS" not in chains  # show reads no line (S-160-23)
    assert "closes a cycle:" in chains
    watch = (WATCH / "SKILL.md").read_text(encoding="utf-8")
    assert "\n| CHAIN_CYCLE | " in watch and "| `false` | CHAIN_CYCLE |" in watch
