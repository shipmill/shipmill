"""Spec 171's S-171-49: the rules of its section 2 that every command posting one comment shares, one
table for all of them. A command is found by what it returns, so a new one without a row here fails.
What a relay alone does more (its label, its retry) is `test_relay_commands`'"""

import ast
import importlib
import importlib.util
import typing
from pathlib import Path
from typing import Any

import pytest

import shipmill
from shipmill import commands, ops
from shipmill.views import base

from . import test_relay_commands as relays
from .test_writers_follow import RUNS

LINES: dict[str, tuple[str, ...]] = {
    "decision_answer": ("own", "note", "relayed-by"),
    "decision_ask": ("question", "option"),
    "decision_decide": ("text",),  # its other two are sentences, refused when empty alone
    "decision_note": ("text", "until", "relayed-by"),
    "decision_veto": ("text", "note", "relayed-by"),
    "goal__plan_answer": ("reason", "note", "relayed-by"),  # its --until is a wake condition
    "opportunity_accept": ("note", "relayed-by"),
    "opportunity_decline": ("reason", "note", "relayed-by"),
    "progress": (),  # its one text may hold several lines
    "project_add": ("note", "relayed-by"),
    "project_continue": ("note", "relayed-by"),
    "project_focus": ("note", "relayed-by"),
    "project_hold": ("note", "relayed-by"),
    "project_resume": ("note", "relayed-by"),
    "project_stop": ("reason", "note", "relayed-by"),
    "project_unfocus": ("note", "relayed-by"),
    "readings_record": (),  # its keys are a pair's values, checked as the marker's
    "triage_verdict": ("when",),
    "wait": ("why",),
}
"""Each command that posts one comment, and its flags that take one line"""
RELAYED = sorted(name.replace("-", "__").replace(" ", "_") for name in relays.RELAYS)
"""Those that record a person's words, so take `--by`"""


def posted(state: dict[str, Any]) -> set[str]:
    """Every comment on GitHub, by its URL"""
    return {comment["html_url"] for held in state["items"].values() for comment in held["comments"]}


def result_of(name: str) -> type[ops.Result]:
    """What a command's `run` returns, an operation's effect read through"""
    found = typing.get_type_hints(importlib.import_module(f"shipmill.commands.{name}").run)["return"]
    inner = typing.get_args(found)
    result = inner[0] if inner else found
    assert isinstance(result, type)
    return result


# proves: S-171-49
def test_s171_49_every_command_that_posts_one_comment_has_a_row() -> None:
    found = {name for name in commands.MOVED.values() if issubclass(result_of(name), ops.Recorded)}
    assert found == set(LINES)


# proves: S-171-49
@pytest.mark.parametrize("name", LINES)
def test_s171_49_one_comment_is_posted_and_its_answer_names_it(tmp_path: Path, name: str) -> None:
    world, argv, _ = RUNS[name](tmp_path)
    before = posted(world.replay.state)
    done = world.run(*argv)
    assert done.code == 0, done
    [url] = posted(world.replay.state) - before
    assert (done.json["comment"], done.json["dry_run"]) == (url, False)


# proves: S-171-49, S-171-4
@pytest.mark.parametrize("name", LINES)
def test_s171_49_a_dry_run_writes_nothing_and_shows_what_it_would(tmp_path: Path, name: str) -> None:
    world, argv, _ = RUNS[name](tmp_path)
    done = world.run(*argv, "--dry-run")
    assert (done.code, done.json["dry_run"], done.json["comment"], world.steps) == (0, True, None, []), done
    assert done.json["lines"]


# proves: S-171-49, S-171-2
@pytest.mark.parametrize("name", RELAYED)
def test_s171_49_a_by_who_is_no_maintainer_is_refused(tmp_path: Path, name: str) -> None:
    world, argv, _ = RUNS[name](tmp_path)
    done = world.run(*argv, "--by", "zed")
    assert (done.code, done.codes, world.steps) == (2, ["NOT_MAINTAINER"], [])


# proves: S-171-49, S-171-2
@pytest.mark.parametrize(("name", "flag"), [(name, flag) for name, flags in LINES.items() for flag in flags])
@pytest.mark.parametrize("text", [" ", "one\ntwo"], ids=["empty", "two lines"])
def test_s171_49_a_flag_of_one_line_is_refused_empty_or_on_several(
    tmp_path: Path, name: str, flag: str, text: str
) -> None:
    world, argv, _ = RUNS[name](tmp_path)
    done = world.run(*argv, f"--{flag}", text)
    assert (done.code, world.steps) == (2, []), done
    said = [r["message"] for r in done.json["refusals"] if r["code"] == "BAD_ARGUMENTS" and f"--{flag}" in r["message"]]
    assert any(("empty" if text == " " else "line") in message for message in said), done


# proves: S-171-49
@pytest.mark.parametrize("name", LINES)
def test_s171_49_every_one_of_them_prints_by_the_one_view(name: str) -> None:
    result = result_of(name)
    own = importlib.util.find_spec(f"shipmill.views.{name}")
    views = base.BASE if own is None else importlib.import_module(f"shipmill.views.{name}").VIEWS
    [view] = [found for found in views if found.model is result]
    assert view.text[: len(base.RECORDED.text)] == base.RECORDED.text
    assert view.exception is base.RECORDED.exception


# proves: S-171-43, S-171-49
def test_s171_43_the_old_modules_are_gone_and_cli_holds_no_gh_and_no_hub() -> None:
    src = Path(shipmill.__file__).parent
    gone = """answer decision_note decision_veto moves asking decision_label classify area_record earned decide link
        wait scripts/chains claims progress readings marker_render review_record review_marks pr_open pr_plan
        spec_open spec_adopt revert pool pool_marks scripts/pr_gate scripts/base_red scripts/landed land_window
        app_gh credit merge_gate handoff_close"""
    assert [name for name in gone.split() if (src / f"{name}.py").exists()] == []
    tree = ast.parse((src / "cli.py").read_text(encoding="utf-8"))
    names = {node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
    assert not names & {"_gh", "_through_gh"} and not [name for name in names if name.endswith("Hub")]
    called = {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names}
    assert "ops" not in called  # no operation is run from the old CLI, so nothing there answers a hub
