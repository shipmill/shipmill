"""`triage verdict` (specs 150 and 171 slice 16): the two verdicts the merge gate reads an issue's allowed
files from, posted once, and what refuses them before any write"""

from pathlib import Path

import pytest

from shipmill.domain.items.allowed_files import ALLOWING, allowing_line, files_lines
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import BODY_LIMIT
from shipmill.gitrepo import Git
from shipmill.store import checkout

from .test_decision_ask import POST, URL, message, refused
from .write_world import REPO, World

LABEL = "EDIT issue 7"
PLAN = "The plan:\n\n- read the flag"
FILES = ("--files", "src/app/a.py", "tests/unit/test_a*.py")
DIRECTION = (
    "# Demo\n\n## Mission\n\nShip widgets.\n\n## Users\n\n- U-1: Buyers\n\n## Goals\n\n"
    "- G-23: Buyers can track a widget. Check: `track` names its van. By: 2026-12-31\n\n"
    "## Non-goals\n\n- N-1: Vans\n\n## Quality bar\n\n- Q-1: Tests pass\n"
)


def world_of(tmp_path: Path, **files: str) -> World:
    """The world, with these files too on the default branch, a `/` in a name written `__`"""
    world = World.at(tmp_path)
    git = Git(world.root, "t", "t@example.com")
    for name, text in files.items():
        path = world.root / name.replace("__", "/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git.run("add", "-A")
    git.run("commit", "-q", "--allow-empty", "-m", "files")
    git.run("update-ref", "refs/remotes/origin/main", "HEAD")
    return world


def argv(world: World, *more: str, word: str = "implement", plan: str = PLAN) -> tuple[str, ...]:
    file = world.root.parent / "plan.md"
    file.write_text(plan, encoding="utf-8")
    return ("triage", "verdict", "7", word, "--plan-file", str(file), *more)


# proves: S-150-9, S-171-29
def test_s150_9_an_implement_verdict_names_the_files_the_merge_gate_reads(tmp_path: Path) -> None:
    world = world_of(tmp_path, **{"docs__product.md": DIRECTION})
    more = ("--serves", "G-23", "--when", "for the next release candidate", "--waits")
    done = world.run(*argv(world, *FILES, *more)).json
    assert (done["comment"], done["label_added"], done["files"]) == (f"{URL}9000000000", False, list(FILES[1:]))
    assert (world.steps, world.labels) == ([POST], [])
    [body] = world.bodies
    assert body.splitlines()[:3] == [
        "Triage verdict: implement; serves G-23.",
        "<!-- shipmill:verdict word=implement serves=G-23 -->",
        "Triage: **implement**, for the next release candidate. Serves: G-23. Waits on your decision below.",
    ]
    assert allowing_line(body).startswith(ALLOWING)
    assert files_lines(body) == (FILES[1:], "")


def test_s150_9_a_proposed_plan_waits_on_its_person_with_the_label(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    done = world.run(*argv(world, *FILES, "--to", "@amy", word="plan")).json
    assert (done["label_added"], world.labels) == (True, ["needs-decision"])
    lines = world.bodies[0].splitlines()
    assert lines[:3] == [
        "Asks @amy to decide in zone fix.",
        "<!-- shipmill:needs-decision zone=fix to=amy -->",
        "Proposed plan:",
    ]
    assert "@amy Reply `apply` to build it, or reply with your own." in lines
    assert allowing_line(world.bodies[0]).startswith("Proposed plan:")
    found = question_family.question(world.bodies[0])
    assert found is not None and {k: str(v) for k, v in found.values.items()} == {"zone": "fix", "to": "amy"}


# proves: S-171-3
def test_s171_3_the_same_verdict_again_posts_nothing(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.replay.state["labels"].append("needs-decision")
    world.fail(1)
    plan = argv(world, "--to", "amy", word="plan")
    assert world.run(*plan).json["written"] == [f"{URL}9000000000"]
    assert world.run(*plan).json["already"] is True
    assert (world.steps, world.labels) == ([POST, LABEL, LABEL], ["needs-decision"])
    verdict = argv(world)
    assert [world.run(*verdict).json["already"] for _ in range(2)] == [False, True]
    assert len(world.bodies) == 2


# proves: S-150-10
@pytest.mark.parametrize(
    ("more", "word", "plan", "codes"),
    [
        (("--files", "/etc/passwd"), "implement", PLAN, ["FILES_UNREADABLE"]),
        (("--files", "../up.py"), "implement", PLAN, ["FILES_UNREADABLE"]),
        (("--files", ""), "implement", PLAN, ["FILES_UNREADABLE"]),
        (("--files", "a`b"), "implement", PLAN, ["FILES_UNREADABLE"]),
        (FILES, "implement", f"{PLAN}\n\n```\nan open fence", ["FILES_UNREADABLE"]),
        ((), "implement", "x\n<!-- shipmill:zone fix -->", ["RECORD_MARKER"]),
        ((), "implement", "x\n- files: `a.py`", ["RECORD_MARKER"]),
        ((), "implement", "  ", ["BAD_ARGUMENTS"]),
        ((), "plan", PLAN, ["BAD_ARGUMENTS"]),
        (("--to", "amy", "--waits"), "plan", PLAN, ["BAD_ARGUMENTS"]),
        (("--to", "amy"), "implement", PLAN, ["BAD_ARGUMENTS"]),
        (("--when", "a\nb"), "implement", PLAN, ["BAD_ARGUMENTS"]),
        (("--serves", "G-99"), "implement", PLAN, ["BAD_ARGUMENTS"]),
        (("--serves", "speed"), "implement", PLAN, ["BAD_ARGUMENTS"]),
        ((), "implement", "x" * BODY_LIMIT, ["TOO_LONG"]),
        (
            ("--files", "/abs.py", "--serves", "G-99"),
            "implement",
            "thanks @bob, the token is ghp_" + "a1B2" * 9,
            ["BAD_ARGUMENTS", "FILES_UNREADABLE", "MENTION", "LEAK"],
        ),
    ],
)
def test_s150_10_every_broken_rule_refuses_before_any_write(
    tmp_path: Path, more: tuple[str, ...], word: str, plan: str, codes: list[str]
) -> None:
    world = world_of(tmp_path, **{"docs__product.md": DIRECTION})
    done = world.run(*argv(world, *more, word=word, plan=plan))
    assert refused(done, world) == codes, done.out


# proves: S-171-14
def test_3335_3203_a_folder_named_without_its_slash_is_refused(tmp_path: Path) -> None:
    world = world_of(tmp_path, src__app__a_py="")
    done = world.run(*argv(world, "--files", "docs/new.md", "src/app"))
    assert refused(done, world) == ["FILES_UNREADABLE"] and "`src/app/`" in message(done)
    given = ("--files", "src/app/", "docs/new/page.md", "Makefile")
    assert world.run(*argv(world, *given)).code == 0
    assert files_lines(world.bodies[0]) == (given[1:], "")


def test_2829_a_folder_is_read_on_the_default_branch(tmp_path: Path) -> None:
    world = world_of(tmp_path, src__a_py="")
    assert checkout.has_folder(world.root, "src") and not checkout.has_folder(world.root, "src/a_py")
    (world.root / "here").mkdir()
    assert not checkout.has_folder(world.root, "here")
    Git(world.root).run("symbolic-ref", "-d", "refs/remotes/origin/HEAD")
    assert not checkout.has_folder(world.root, "src")  # no default branch to read


def test_3069_a_repeated_files_flag_adds_its_paths(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    done = world.run(*argv(world, "--files", "a/b/c", "d/e/f", "--files", "g/h/i", "--dry-run")).json
    assert (done["files"], world.steps) == (["a/b/c", "d/e/f", "g/h/i"], [])
    assert world.run(*argv(world, "--dry-run")).json["files"] == []
    assert done["item"] == f"{REPO}#7"
