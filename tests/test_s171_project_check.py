"""`shipmill project check` (specs 108 and 171): a head's check issue filed, then made its sub-issue"""

import functools
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.agent_marker import marked
from shipmill.commands import Command, project_check
from shipmill.domain.items import item_marks
from shipmill.domain.items.intake_shown import HeadShown
from shipmill.state import intake as intake_module

from . import items
from .test_intake_projects import head as head_node
from .test_s171_link import OWN, issue
from .write_world import BOT, CONFIG, REPO, World

TITLE = "the page shows the plan"
PAIR = items.pair(check=True, repo=item_marks.HOME)
BODY = f"{PAIR}\n\n## Check\n\nOpen /plans and see the new plan.\n"
CLEANUP = "\n## Cleanup\n\n- [ ] drop the flag\n"
FILED = f"https://github.com/{REPO}/issues/10"


@dataclass
class Placed:
    HELP: str
    run: Any


@dataclass
class Headed(World):
    """A world whose intake read gives these project heads"""

    shown: dict[int, HeadShown] = field(default_factory=dict)

    def load(self, name: str) -> Command:
        def read(*_: object) -> Mapping[int, HeadShown]:
            return self.shown

        assert name == "project_check"
        run = functools.partial(project_check.run, at=self.desk, heads=read)
        return Placed(project_check.HELP, run)


def node_after(labels: tuple[str, ...], subs: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    """The head as intake_state.py reads it once the App labelled it project (S-106: a head the
    --bot-login labelled counts)"""
    return head_node(labels=labels, association="NONE", author="someone", labelled_by=BOT, subs=subs)


def state(node: dict[str, Any]) -> tuple[str, str]:
    row = intake_module.project_row(node, BOT)
    assert row is not None
    return row.state, row.note


def head(state_: str = "PROJECT_HELD", check: int | None = None) -> HeadShown:
    return HeadShown(7, state_, "A project", "", None, check, {})


def world(tmp_path: Path, given: HeadShown | None = None) -> Headed:
    """Item 7 is the project's head, and 9 an open issue"""
    found = Headed.at(tmp_path)
    assert isinstance(found, Headed)
    found.replay.state["items"].update({"7": issue(7, labels=("project",)), "9": issue(9)})
    found.shown = {} if given is None else {7: given}
    return found


def argv(tmp_path: Path, title: str = TITLE, check: str = "Open /plans and see the new plan.\n") -> list[str]:
    path = tmp_path / "check.md"
    path.write_text(check, encoding="utf-8")
    return ["project", "check", "7", "--title", title, "--check-file", str(path), "--json"]


# proves: S-171-28, S-108-5
def test_s108_5_check_files_the_check_issue_and_links_it_to_the_head(tmp_path: Path) -> None:
    held = world(tmp_path, head())
    cleanup = tmp_path / "cleanup.md"
    cleanup.write_text("- [ ] drop the flag\n", encoding="utf-8")
    done = held.run(*argv(tmp_path), "--cleanup-file", str(cleanup))
    assert done.json == {
        "ok": True,
        "command": "project check",
        "item": f"{REPO}#7",
        "issue": f"{REPO}#10",
        "url": FILED,
        "dry_run": False,
        "already": False,
        "lines": [],
    }
    filed, link = held.replay.sent()
    assert (filed["body"]["title"], filed["body"]["body"]) == (f"Check: {TITLE}", marked(BODY + CLEANUP))
    assert link["body"] == {"issue": f"{REPO}#7", "other": f"{REPO}#10"}
    assert held.replay.state["children"] == [[f"{REPO}#7", f"{REPO}#10"]] and held.bodies == []  # no relay
    sub = {"number": 10, "title": filed["body"]["title"], "body": filed["body"]["body"], "state": "OPEN"}
    sub |= {"updatedAt": "2026-11-25T10:00:00Z", "subIssues": {"totalCount": 0, "nodes": []}}
    assert state(node_after(("project",), (sub,))) == ("PROJECT_ACTIVE", "no part filed")


# proves: S-108-11, S-171-28
@pytest.mark.parametrize(
    ("config", "said"),
    [
        (CONFIG.replace('identity = "host"', "app_id = 1"), "no App private key at"),
        (CONFIG.replace('identity = "host"', 'identity = "none"'), "owner chose that agents don't write"),
    ],
    ids=["no key", "none"],
)
def test_s108_11_with_nobody_to_write_as_nothing_is_called(tmp_path: Path, config: str, said: str) -> None:
    held = Headed.at(tmp_path, config=config)
    done = held.run(*argv(tmp_path))
    assert (done.code, held.replay.state["calls"]) == (2, []) and said in done.json["refusals"][0]["message"]


def test_s108_15_it_prints_the_url_alone(tmp_path: Path) -> None:
    assert world(tmp_path, head()).run(*argv(tmp_path)[:-1], "--text").out == f"{FILED}\n"


def test_s108_5_a_closed_check_issue_lets_a_new_one_be_filed(tmp_path: Path) -> None:
    held = world(tmp_path, head("PROJECT_CLOSING", 9))
    held.replay.state["items"]["9"]["issue"]["state"] = "closed"
    assert held.run(*argv(tmp_path)).json["issue"] == f"{REPO}#10"


# proves: S-108-6
@pytest.mark.parametrize(
    ("given", "title", "check", "code", "said"),
    [
        (head(check=9), TITLE, "Look", "MOVE_CONFLICT", "open check issue already, #9"),
        (head(), " ", "Look", "BAD_ARGUMENTS", "--title is empty"),
        (head(), "one\ntwo", "Look", "BAD_ARGUMENTS", "several lines"),
        (head(), TITLE, "  \n", "BAD_ARGUMENTS", "--check-file is empty"),
        (None, TITLE, "Look", "NOT_THIS_KIND", "no project head"),
        (head("PROJECT_STOP_DUE"), TITLE, "Look", "MOVE_CONFLICT", "stop pending"),
    ],
)
def test_s108_6_a_check_its_head_cant_take_is_refused(
    tmp_path: Path, given: HeadShown | None, title: str, check: str, code: str, said: str
) -> None:
    held = world(tmp_path, given)
    done = held.run(*argv(tmp_path, title, check))
    assert (done.code, done.codes, held.steps) == (2, [code], [])
    assert said in done.json["refusals"][0]["message"]


@pytest.mark.parametrize("change", [{"state": "closed"}, {"pull_request": {}}], ids=["closed", "pull"])
def test_s108_6_a_closed_item_or_a_pull_request_gets_no_check(tmp_path: Path, change: dict[str, Any]) -> None:
    held = world(tmp_path, head())
    held.item["issue"].update(change)
    assert held.run(*argv(tmp_path)).codes == ["NOT_THIS_KIND"] and held.steps == []


def test_s108_6_a_missing_file_and_every_bad_argument_are_refused_before_any_read(tmp_path: Path) -> None:
    held = world(tmp_path, head())
    given = argv(tmp_path)
    given[given.index("--check-file") + 1] = str(tmp_path / "gone.md")
    assert held.run(*given).codes == ["BAD_ARGUMENTS"]
    assert held.run(*argv(tmp_path, " ", " ")).codes == ["BAD_ARGUMENTS", "BAD_ARGUMENTS"]
    assert held.replay.state["calls"] == []


# proves: S-108-12
def test_s108_12_a_dry_run_prints_every_step_and_writes_nothing(tmp_path: Path) -> None:
    held = world(tmp_path, head())
    done = held.run(*argv(tmp_path)[:-1], "--dry-run", "--text")
    assert done.out == f"issue: Check: {TITLE}\n{marked(BODY)}\nlink: {REPO}#7 --child the new issue\n"
    assert done.code == 0 and held.steps == []


# proves: S-171-3, S-171-28, S-108-12
def test_s171_28_a_check_whose_link_fails_is_named_and_a_rerun_links_it_alone(tmp_path: Path) -> None:
    held = world(tmp_path, head())
    held.fail(1)
    done = held.run(*argv(tmp_path))
    assert (done.code, done.codes, done.json["written"]) == (2, ["FAILED"], [FILED])
    [refusal] = done.json["refusals"]
    assert f"{REPO}#10 is open" in refusal["message"] and f"link {REPO}#7 --child {REPO}#10" in refusal["fix"]
    again = held.run(*argv(tmp_path)).json
    assert (again["issue"], again["already"]) == (f"{REPO}#10", True)
    assert [step.split()[0] for step in held.steps] == ["POST", "RELATE", "RELATE"]


def test_s171_28_another_heads_check_or_a_persons_issue_is_not_taken_for_the_failed_runs(tmp_path: Path) -> None:
    held = world(tmp_path, head())
    same = {"title": f"Check: {TITLE}", "body": marked(BODY)}
    for number, login in ((11, BOT), (12, "amy")):
        made = issue(number, login=login, body=OWN)
        made["issue"].update(same)
        held.replay.state["items"][str(number)] = made
    held.replay.state["children"].append([f"{REPO}#9", f"{REPO}#11"])  # the check of another head
    assert held.run(*argv(tmp_path)).json["issue"] == f"{REPO}#13"
