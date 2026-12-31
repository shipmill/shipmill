"""Spec 169, slice 15 (S-169-26): `shipmill state intake` and `shipmill product plans` run from
`commands/` on one `read` (S-112-23): what the object holds, how a run refuses, and what the old
readers take from it"""

import datetime as dt
import json
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import product_plans, product_show, state_intake
from shipmill.commands.state_intake import Asked, Sources
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.plan_rows import GoalReport
from shipmill.forge import gh_call
from shipmill.forge.person_reads import PersonReads
from shipmill.host import checkout as checkouts
from shipmill.host.git import Git

from .conftest import at_origin_head, inited_checkout
from .in_process import GhFailed, gh_answering
from .intake_out import NOW, answered, in_process, intake_with
from .moved_commands import Ran, command, ran, refused_by
from .test_goals_report import Seen
from .test_intake_plans import plan
from .test_intake_reads_parallel import BOT, direction
from .test_intake_state import issue, opportunity
from .test_retro_gather import FakeGit, product
from .test_retro_gather import sources as gather_sources
from .test_triage_state import first_page

Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]
GOAL = GoalReport(status="no measure", stalled=False, value_text=None, met_weeks=0, weeks_unserved=0)
CONFIG = 'name = "demo"\nmode = "off"\n'


def page(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    return {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}


def gh(asked: list[list[str]] | None = None, **held: list[dict[str, Any]]) -> Execute:
    """GitHub answering intake's queries: `opened`, `opportunities` and `plans` as given, nothing else"""

    def answer(args: list[str]) -> str:
        if asked is not None:
            asked.append(args)
        query = next(arg for arg in args if arg.startswith("query="))
        label = next((arg.removeprefix("label=") for arg in args if arg.startswith("label=")), None)
        repo: dict[str, Any]
        if "pullRequests(" in query:
            repo = {"specs": None, "pullRequests": page([])}
        elif label is None and 'labels: ["project"]' not in query:
            repo = {"hasDiscussionsEnabled": False, "issues": page(held.get("opened", []))}
        else:
            repo = {
                "issues": page(
                    held.get({"opportunity": "opportunities", "goal-plan": "plans"}.get(label or "", ""), [])
                )
            }
        return json.dumps({"data": {"repository": repo}})

    return gh_answering(answer)


def never(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    raise AssertionError(cmd)


def checkout(tmp_path: Path, text: str | None = None, config: str | None = None) -> Path:
    root = tmp_path / "checkout"
    inited_checkout(root)
    if text is not None:
        (root / "docs").mkdir()
        (root / "docs" / "product.md").write_text(text, encoding="utf-8")
    if config is not None:
        (root / ".github").mkdir()
        (root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
        at_origin_head(root)
    return root


def run(root: Path, execute: Execute, *words: str, sources: Sources | None = None) -> Ran:
    return intake_with(root, execute, "o/r", *words, now=NOW, sources=sources)


def test_s169_26_the_answer_is_one_object(tmp_path: Path) -> None:
    done = run(checkout(tmp_path), gh(opened=[issue(1), issue(2)], opportunities=[opportunity(10, "- #1")]))
    answer = json.loads(done.out)
    assert (done.code, done.err) == (1, "")  # #2 is new feedback
    assert {k: v for k, v in answer.items() if k != "rows"} == {
        "ok": True,
        "command": "state intake",
        "repo": "o/r",
        "action": True,
        "autonomy": "propose",
        "outcomes": None,
        "projects": None,
        "overdue": [],
        "plans": None,
        "heads": None,
        "goals": None,
        "reports": None,
        "notes": [],
    }
    assert {row["number"]: row["state"] for row in answer["rows"]} == {2: "NEW_FEEDBACK", 10: "OPPORTUNITY_OPEN"}
    names = {"number", "kind", "state", "title", "thumbs", "members", "note"}
    optional = {"author", "association", "handed", "decided"}
    assert all(set(row) == names | optional for row in answer["rows"])


def test_s169_26_each_part_asked_for_is_a_list_and_nothing_to_do_exits_0(tmp_path: Path) -> None:
    root = checkout(tmp_path, direction("G-1"))
    done = run(root, gh(), "--plans", "--no-goal-triggers", "--projects")
    answer = json.loads(done.out)
    assert (done.code, answer["action"]) == (0, False)
    assert (answer["plans"], answer["heads"], answer["goals"], answer["reports"]) == ([], [], None, None)


def test_s169_26_a_plan_waiting_past_its_date_is_overdue_in_the_object_and_the_text(tmp_path: Path) -> None:
    root = checkout(tmp_path, direction("G-1"))
    words = ("--plans", "--projects", "--no-goal-triggers", "--bot-login", BOT)
    answer = json.loads(run(root, gh(plans=[plan(20, "G-1")]), *words).out)
    [row] = answer["plans"]
    assert (row["number"], row["goal"], row["state"]) == (20, "G-1", "PLAN_OVERDUE")
    assert answer["overdue"] and "#20" in answer["overdue"][0]
    shown = run(root, gh(plans=[plan(20, "G-1")]), *words, "--text").out
    assert any("#20" in line and "PLAN_OVERDUE" in line for line in shown.splitlines())


@pytest.mark.parametrize(
    ("words", "said"),
    [
        (("o",), "owner/name"),
        (("o/r", "--wip", "1"), "--wip goes with --plans"),
        (("o/r", "--no-goal-triggers"), "--no-goal-triggers goes with --plans"),
        (("o/r", "--role", "maintainer=ada"), "--role goes with --plans, --projects, or --goals"),
        (("o/r", "--plans", "--wip", "0"), "--wip must be at least 1"),
        (("o/r", "--plans", "--role", "nobody"), "--role"),
        (("o/r", "--bot-login", " "), "--bot-login must not be empty"),
        (("o/r", "--tool", "shipmill"), "--tool"),
        (("o/r", "--stale-report", "report.json"), "--stale-report"),
    ],
)
def test_s169_26_a_flag_it_cant_take_is_refused_before_any_call(
    tmp_path: Path, words: tuple[str, ...], said: str
) -> None:
    assert said in refused_by(intake_with(checkout(tmp_path), never, *words))


@pytest.mark.parametrize(
    ("config", "said"),
    [
        ('name = "demo"\n', "mode is required"),
        (CONFIG + '[autonomy]\nintake = "act"\n', "only the maintainer accepts an opportunity"),
        ("name = \n", "shipmill.toml"),
    ],
)
def test_s169_26_a_config_it_cant_read_refuses_the_run_before_any_call(tmp_path: Path, config: str, said: str) -> None:
    root = checkout(tmp_path, config=config)
    assert said in refused_by(intake_with(root, never, "o/r"))
    # the config a caller hands over is read in its place, and as strictly
    given = tmp_path / "given.toml"
    given.write_text(CONFIG, encoding="utf-8")
    assert run(root, gh(), "--config", str(given)).code == 0
    given.write_text(config, encoding="utf-8")
    assert run(root, never, "--config", str(given)).code == 2


def test_s169_26_a_failed_gh_call_is_a_refusal_with_ghs_words(tmp_path: Path) -> None:
    def failed(args: list[str]) -> str:
        raise GhFailed("gh: Bad credentials (HTTP 401)")

    assert "Bad credentials" in refused_by(run(checkout(tmp_path), gh_answering(failed)))


def test_s169_26_a_limit_the_home_wont_show_is_a_note_and_the_texts_first_line(tmp_path: Path) -> None:
    root = checkout(tmp_path, config=CONFIG + '[product]\nhome = "o/home"\n')

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        """The read token isn't here: the home is read through the pinned CLI, which says so"""
        return subprocess.CompletedProcess(cmd, 2, "", "no read token\n") if cmd[0] == "uvx" else gh()(cmd)

    answer = json.loads(run(root, execute).out)
    [note] = answer["notes"]
    assert note.startswith("note: no [agents] outcomes limit, the home's config is unreadable: ")
    assert "o/home" in note and answer["outcomes"] is None
    assert run(root, execute, "--text").out.splitlines()[0] == note


def test_1417_a_component_reads_its_own_goals_whatever_its_home_says(tmp_path: Path) -> None:
    """The plans are of the checkout's own goals: a home it can't read costs its limit and no goal"""
    text = direction("G-1").replace("By: 2099-12-31\n", "By: 2099-12-31\n  serves: G-4\n")
    root = checkout(tmp_path, text, CONFIG + '[product]\nhome = "o/home"\n')

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 2, "", "no read token\n") if cmd[0] == "uvx" else gh()(cmd)

    done = run(root, execute, "--plans", sources=Sources(lambda: {"G-1": GOAL}))
    answer = json.loads(done.out)
    assert done.code == 1 and answer["notes"]
    assert [(row["goal"], row["state"]) for row in answer["plans"]] == [("G-1", "PLAN_DUE")]


def test_s169_26_the_goals_come_from_the_direction_with_their_kind_end_and_horizon(tmp_path: Path) -> None:
    text = direction("G-1").replace(
        "- G-1: goal G-1. Check: it holds. By: 2099-12-31\n",
        "- G-1: Ship it. Check: it ships. By: 2026-10-01\n"
        "- G-2: Shipped. Check: it did. By: 2026-10-31. Met: 2026-10-30\n",
    )
    root = checkout(tmp_path, text)
    found = state_intake.goals_of(product_show.read(checkouts.newest_direction(root, lambda: None), NOW.date()))
    assert [(g.id, g.kind, g.state, g.by, g.past) for g in found] == [
        ("G-1", "goal", None, "2026-10-01", True),
        ("G-2", "goal", "met", "2026-10-31", False),
    ]


def test_s169_26_triages_room_and_the_goals_report_are_read_only_for_the_goals_triggers(tmp_path: Path) -> None:
    root = checkout(tmp_path, direction("G-1"))
    asked: list[str] = []

    def report() -> dict[str, GoalReport]:
        asked.append("report")
        return {"G-1": GOAL}

    def room(wip: int) -> int:
        asked.append(f"room {wip}")
        return 0

    sources = Sources(report, room)
    held = run(root, gh(), "--plans", "--goals", "--no-goal-triggers", "--wip", "3", sources=sources)
    assert held.code in (0, 1) and asked == []
    answer = json.loads(run(root, gh(), "--plans", "--goals", "--wip", "3", sources=sources).out)
    assert asked.count("report") == 1
    assert [(r["goal"], r["status"]) for r in answer["reports"]] == [("G-1", "no measure")]
    [row] = [r for r in answer["plans"] if r["goal"] == "G-1"]
    assert row["state"] in ("PLAN_DUE", "PLAN_WAITS")


def test_s169_26_under_wip_the_room_is_triages(tmp_path: Path) -> None:
    root = checkout(tmp_path, direction("G-1"))

    first = json.dumps({"data": {"repository": first_page([]), "search": page([])}})
    with gh_call.executing(gh_answering(lambda args: first)):
        assert state_intake.triage_room(Asked("o/r"), root, NOW, 3) == 3


@pytest.mark.parametrize("code", [0, 1, 2])
@pytest.mark.parametrize("out", ["", "not json", "[]", '{"ok": false, "refusals": []}'])
def test_s169_26_a_run_with_no_answer_is_no_empty_read_for_an_old_reader(code: int, out: str) -> None:
    """Exit 0 or 1 with no result would read as a repo with no feedback (Q-1)"""
    proc = answered(subprocess.CompletedProcess(["x"], code, out, ""))
    assert (proc.returncode, proc.stdout) == (2, "") and proc.stderr.strip()


def test_s169_26_the_old_readers_get_the_lines_the_script_printed(tmp_path: Path) -> None:
    root = checkout(tmp_path, config=CONFIG + '[agents]\nprompt = "/t"\noutcomes = 3\n')
    with gh_call.executing(gh(opened=[issue(1)], opportunities=[opportunity(10, "- #1")])):
        proc = in_process(["o/r"], root)
    first, *rows = map(json.loads, proc.stdout.splitlines())
    assert (proc.returncode, proc.stderr) == (0, "")
    assert first == {"autonomy": "propose", "outcomes": {"limit": 3, "in_flight": 1, "room": 2}}
    assert [(row["number"], row["state"]) for row in rows] == [(10, "OPPORTUNITY_OPEN")]


def plans(
    root: Path, execute: Execute, reads: PersonReads, *words: str, given: list[tuple[Path, str]] | None = None
) -> Ran:
    def settled(where: Path, repo: str) -> PersonReads:
        if given is not None:
            given.append((where, repo))
        return reads

    sources = Sources(lambda: {"G-1": GOAL}, lambda wip: wip)
    with gh_call.executing(execute):
        return command(product_plans, "o/r", "--checkout", str(root), *words, now=NOW, settled=settled, sources=sources)


def test_s112_23_product_plans_is_state_intakes_read_with_the_plans_and_goals(tmp_path: Path) -> None:
    root = checkout(tmp_path, direction("G-1"))
    asked: list[tuple[Path, str]] = []
    done = plans(root, gh(opened=[issue(1)]), PersonReads(None, None), given=asked)
    sources = Sources(lambda: {"G-1": GOAL}, lambda wip: wip)
    same = run(root, gh(opened=[issue(1)]), "--plans", "--goals", sources=sources)
    answer, other = json.loads(done.out), json.loads(same.out)
    assert (answer.pop("command"), other.pop("command")) == ("product plans", "state intake")
    assert (done.code, answer) == (same.code, other)
    assert answer["plans"] and answer["goals"] and answer["reports"]
    assert asked == [(root.resolve(), "o/r")]


def test_s112_23_product_plans_takes_the_bots_login_and_the_wip_limit(tmp_path: Path) -> None:
    """A plan the App opened is one only under its login, and the goals' work waits for room under the limit"""
    root, host = checkout(tmp_path, direction("G-1")), PersonReads(None, None)
    github = gh(plans=[plan(20, "G-1")])
    named = json.loads(plans(root, github, host, "--bot-login", BOT).out)
    assert [(row["number"], row["state"]) for row in named["plans"]] == [(20, "PLAN_OVERDUE")]
    bare = json.loads(plans(root, github, host).out)
    assert 20 not in [row["number"] for row in bare["plans"]]
    asked: list[int] = []

    def room(wip: int) -> int:
        asked.append(wip)
        return 0

    sources = Sources(lambda: {"G-1": GOAL}, room)
    words = ("o/r", "--checkout", str(root), "--wip", "2")
    with gh_call.executing(gh()):
        done = command(product_plans, *words, now=NOW, settled=lambda where, repo: host, sources=sources)
    [row] = json.loads(done.out)["plans"]
    assert (row["state"], asked) == ("PLAN_WAITS", [2])


def test_s112_17_product_plans_reads_get_the_read_token_and_only_a_fallback_says_whose_they_are(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, direction("G-1"))
    envs: list[Mapping[str, str] | None] = []
    answered = gh()

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        envs.append(gh_call.placed(None))
        return answered(cmd)

    done = plans(root, execute, PersonReads({"GH_TOKEN": "token-1"}, None))
    assert capsys.readouterr().err == ""  # S-112-20
    assert "token-1" not in done.out
    assert envs and all(env is not None and env["GH_TOKEN"] == "token-1" for env in envs)
    fell_back = plans(root, gh(), PersonReads(None, "reads as host: no key"))
    assert capsys.readouterr().err == "reads as host: no key\n"
    assert (fell_back.code, fell_back.out) == (done.code, done.out)


@pytest.mark.parametrize(
    ("words", "said"),
    [
        (("o",), "owner/name"),
        (("o/r", "--wip", "0"), "--wip must be at least 1"),
        (("o/r", "--bot-login", ""), "--bot-login must not be empty"),
        (("o/r", "--checkout", "no-such-folder"), "--checkout no-such-folder is not a folder"),
    ],
)
def test_s169_26_product_plans_refuses_a_flag_it_cant_take(tmp_path: Path, words: tuple[str, ...], said: str) -> None:
    assert said in refused_by(ran("product", "plans", "--repo", str(checkout(tmp_path)), *words))


def test_s169_26_a_report_of_no_direction_is_a_refusal(tmp_path: Path) -> None:
    """The retro's gather reads the direction at origin/HEAD: a checkout without one has no report"""
    root = checkout(tmp_path, direction("G-1"))
    Git(root).run("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    with pytest.raises(ShipmillError), gh_call.executing(never):
        state_intake.report_of(Asked("o/r"), root)


def test_3491_the_goals_report_counts_the_incidents_the_configs_label_names(tmp_path: Path) -> None:
    seen = Seen()
    config = f'{CONFIG}\n[operate]\nincident_label = "outage"\n'
    git = FakeGit({**product("G-1: Ship"), ".github/shipmill.toml": config})
    found = state_intake.report_of(Asked("o/r"), tmp_path, gather_sources(tmp_path, measure=seen, git=git))
    assert set(found) == {"G-1"} and {counted.incident_label for counted in seen.counted} == {"outage"}


def test_3553_the_goals_report_counts_the_blockers_the_configs_label_names(tmp_path: Path) -> None:
    seen = Seen()
    git = FakeGit({**product("G-1: Ship"), ".github/shipmill.toml": f'{CONFIG}\n[gates]\nblocker_label = "stop"\n'})
    state_intake.report_of(Asked("o/r"), tmp_path, gather_sources(tmp_path, measure=seen, git=git))
    assert {counted.blocker_label for counted in seen.counted} == {"stop"}


def test_s169_26_the_read_uses_the_time_it_is_given(tmp_path: Path) -> None:
    root = checkout(tmp_path, direction("G-1"))
    words = ("o/r", "--plans", "--no-goal-triggers", "--bot-login", BOT)
    early = intake_with(root, gh(plans=[plan(20, "G-1")]), *words, now=NOW - dt.timedelta(days=60))
    [row] = json.loads(early.out)["plans"]
    assert row["state"] == "PLAN_OPEN"
