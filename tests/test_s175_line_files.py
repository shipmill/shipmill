"""Spec 175, slice 1: `product check` with its edits and the `review` commands from `commands/`, the reader
`review check` shares with the merge gate, and what the delivery hook makes of either check's answer"""

import io
import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from shipmill import commands
from shipmill.commands import product_check, review_check
from shipmill.domain.gate.protected import protected_areas
from shipmill.policy import rubric

from .conftest import Repo
from .moved_commands import Ran, answer, command, product, ran, refused_by, review
from .test_decide_cli import classified
from .test_decide_cli import commit as based
from .test_delivery_hooks import AGENTS, AVAILABLE, DELIVERY, edit
from .test_direction_edit import REVIEW, commit, diff, repo
from .test_product import WELL_FORMED

DIRECTION = "docs/product.md"
GOAL = "Widgets reach buyers in a day. Check: the p90. By: 2027-01-31"
TEXT = WELL_FORMED.replace("Widgets reach buyers in a day", GOAL)
PRODUCT = ("check", "add", "edit", "retire", "measure", "goal", "held", "serves", "met", "drop")
RUBRIC = ("check", "show", "add-rule", "protect", "set-cap", "retire")


# -- S-175-1, S-175-2: the commands and their edits -----------------------------------------------


@pytest.mark.parametrize(
    "words", [("product", name) for name in PRODUCT] + [("review", name) for name in RUBRIC], ids=" ".join
)
def test_s175_1_s175_2_each_command_runs_from_commands_alone(words: tuple[str, str]) -> None:
    assert words in commands.MOVED


@pytest.mark.parametrize(
    ("argv", "removed", "added"),
    [
        (["add", "users", "A seller", "--unreserved"], [], ["- U-2: A seller"]),
        (["edit", "Q-1", "Boxed"], ["- Q-1: Every widget is tested"], ["- Q-1: Boxed"]),
        (["retire", "G-3"], ["- G-3: Buyers can track a widget"], []),
        (["measure", "G-3", "human_touch <= 20%"], [], ["  measure: human_touch <= 20%"]),
        (
            ["goal", "G-1", "--check", "ci", "--by", "0.7.0"],
            [f"- G-1: {GOAL}"],
            ["- G-1: Widgets reach buyers in a day. Check: ci. By: 0.7.0"],
        ),
        (
            ["held", "G-3", "--threshold", "all", "--source", "m"],
            ["- G-3: Buyers can track a widget"],
            ["- G-3: Held: Buyers can track a widget. Threshold: all. Source: m"],
        ),
        (["serves", "G-3", "G-2"], [], ["  serves: G-2"]),
        (["met", "G-1", "--on", "2026-12-20"], [f"- G-1: {GOAL}"], [f"- G-1: {GOAL}. Met: 2026-12-20"]),
    ],
    ids=lambda value: value[0] if value and value[0].isalpha() else "",
)
def test_s175_1_an_edit_leaves_every_other_line_as_it_was(
    tmp_path: Path, argv: list[str], removed: list[str], added: list[str]
) -> None:
    config = 'name = "demo"\nmode = "off"\n\n[product]\nhome = "acme/product"\n'  # a component, for `serves`
    text = TEXT.replace("\n", "\r\n")
    root = repo(tmp_path, {DIRECTION: text, ".github/shipmill.toml": config})
    assert product(root, *argv) == 0
    lines = tuple([f"{line}\r\n".encode() for line in side] for side in (removed, added))
    assert diff(text.encode(), (root / DIRECTION).read_bytes()) == lines


def test_s175_1_drop_leaves_every_other_line_as_it_was(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path, {DIRECTION: TEXT})
    assert product(root, "drop", "G-1", "--reason", "no vans") == 0
    printed = capsys.readouterr().out
    assert printed.startswith(f"- G-1: {GOAL}. Dropped: ") and printed.endswith(": no vans\n")
    assert (root / DIRECTION).read_text() == TEXT.replace(f"- G-1: {GOAL}\n", printed)


def test_s175_1_an_id_retired_by_the_command_is_never_handed_out_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo(tmp_path, {DIRECTION: TEXT, "REVIEW.md": REVIEW})
    assert product(root, "retire", "G-3") == review(root, "retire", "I-3") == 0
    commit(root, {}, "retire both")
    capsys.readouterr()
    assert product(root, "add", "goals", "New", "--unreserved") == 0
    assert review(root, "add-rule", "New", "--unreserved") == 0
    assert capsys.readouterr().out == "- G-4: New\n- I-4: New\n"


# -- S-175-2: one reader of REVIEW.md's sections (#3541) ------------------------------------------

AREA = "- `src/land.py`: merges\n"
SECTIONS = [
    pytest.param(f"## Protected areas\n\n{AREA}", 1, id="plain"),
    pytest.param(f"## Protected areas ##\n\n{AREA}", 1, id="closing hashes"),
    pytest.param(f"##   Protected areas\n\n{AREA}", 1, id="spaces after the hashes"),
    pytest.param(f"``` a line of code ```\n\n## Protected areas\n\n{AREA}", 1, id="code spans"),
    pytest.param(f"```\na\n``` b\n## Protected areas\n\n{AREA}```\n", 0, id="in a fence"),
    pytest.param(f"````\n```\n````\n## Protected areas\n\n{AREA}", 1, id="after a longer fence"),
    pytest.param(f"    ## Protected areas\n\n{AREA}", 0, id="indented as code"),
]


@pytest.mark.parametrize(("text", "count"), SECTIONS)
def test_s175_2_check_and_the_merge_gate_read_the_same_areas(text: str, count: int) -> None:
    found, problems = rubric.parse(text, "REVIEW.md")
    assert problems == ()
    assert list(found.protected) == protected_areas(text, "REVIEW.md")
    assert len(found.protected) == count


@pytest.mark.parametrize(("text", "count"), SECTIONS)
def test_s175_2_decide_classify_goes_by_the_areas_check_reads(repo: Repo, text: str, count: int) -> None:
    """The merge gate's road: it asks `decide classify`, which parses each REVIEW.md of the default branch"""
    based(repo, **{"REVIEW.md": text})
    found = answer(classified(repo, "--files", "src/land.py"))
    assert [zone["zone"] for zone in found["zones"]] == ["protected"] * count


@pytest.mark.parametrize("name", ["REVIEW.md", "src/REVIEW.md"])
def test_s175_2_decide_classify_stops_on_a_review_md_check_refuses(repo: Repo, name: str) -> None:
    """A change is never judged by a rubric with a line nobody can read, in any of its sections"""
    based(repo, **{name: "## Nits\n\ncap: 3\ncap: 4\n"})
    done = refused_by(classified(repo, "--files", "docs/a.md"))
    assert f"{name}:4: a second `cap:` line" in done and "review check" in done


# -- S-175-3: the delivery hook over the commands themselves --------------------------------------


def hook(root: Path, rel: str, run: Callable[[Sequence[str]], Ran]) -> tuple[int, str]:
    """The hook's exit and what it prints after an edit of rel, `uvx shipmill==<version>` being run"""

    def runner(cmd: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        assert cmd[0] == "uvx" and cwd == root
        done = run(cmd[2:])
        return subprocess.CompletedProcess(list(cmd), done.code, done.out, done.err)

    err = io.StringIO()
    data = io.StringIO(json.dumps(edit("post-edit.json", root, rel)))
    code = DELIVERY.main(["post"], data, err, runner, lambda path: path.read_text(encoding="utf-8"), env=AVAILABLE)
    return code, err.getvalue()


@pytest.fixture
def edited(tmp_path: Path) -> Path:
    config = f'name = "demo"\nmode = "off"\n\n{AGENTS.replace("prs = true", 'prompt = "/t"')}'
    return repo(tmp_path, {DIRECTION: TEXT, "REVIEW.md": REVIEW, ".github/shipmill.toml": config})


@pytest.mark.parametrize(
    ("rel", "text", "problems"),
    [
        (
            DIRECTION,
            TEXT.replace("- U-1:", "- G-1:").replace("- G-3:", "- G-1:"),
            [
                "docs/product.md:11: `## Users` holds U-n items; got G-1",
                "docs/product.md:16: G-1 again; it is already on docs/product.md:15",
            ],
        ),
        (
            "REVIEW.md",
            "## Important\n\n- I-1: a\n- I-1: b\n\n## Nits\n\ncap: x\n",
            [
                "REVIEW.md:4: I-1 is already used on line 3; ids are unique",
                "REVIEW.md:8: the Nits cap is a whole number, as `cap: 5`; got 'x'",
            ],
        ),
    ],
    ids=["the direction", "the rubric"],
)
def test_s175_3_a_broken_file_exits_2_naming_each_problem(
    edited: Path, rel: str, text: str, problems: list[str]
) -> None:
    assert hook(edited, rel, lambda argv: ran(*argv)) == (0, "")
    (edited / rel).write_text(text, encoding="utf-8")
    assert hook(edited, rel, lambda argv: ran(*argv)) == (2, "".join(f"{problem}\n" for problem in problems))


@pytest.mark.parametrize(("rel", "module"), [(DIRECTION, product_check), ("REVIEW.md", review_check)])
def test_s175_3_a_crash_is_no_finding(edited: Path, rel: str, module: object) -> None:
    """The runner's own answer to a crash: INTERNAL on stdout, the traceback on stderr, exit 1"""

    class Crashing:
        NAME = getattr(module, "NAME")  # noqa: B009 - either module

        @staticmethod
        def run(argv: Sequence[str]) -> review_check.ReviewCheck:
            raise KeyError("a fault")

    crashed = command(Crashing)
    assert crashed.code == 1 and json.loads(crashed.out)["refusals"][0]["code"] == "INTERNAL"
    code, err = hook(edited, rel, lambda argv: crashed)
    assert code == 1 and "a fault" in err and err.endswith("exited 1\n")


def test_s175_3_a_check_that_refuses_to_run_is_no_finding(edited: Path) -> None:
    (edited / "REVIEW.md").unlink()
    (edited / "REVIEW.md").symlink_to("/etc/hosts")
    code, err = hook(edited, "REVIEW.md", lambda argv: ran(*argv))
    assert code == 1 and "outside the repository" in err and err.endswith("exited 2\n")
