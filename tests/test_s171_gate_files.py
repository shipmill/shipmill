"""Spec 171's slice 5 (S-171-14): plans, allowed files and closing keywords as the modules the merge gate,
`triage verdict` and `pr open` share read them, and a `Files:` folder named without its slash"""

import shlex
from pathlib import Path

import pytest

from shipmill import UVX
from shipmill.domain.items.allowed_files import bare_folder, files_lines, unslashed
from shipmill.domain.items.plan_section import unfenced
from shipmill.domain.items.pull_plan import plan_problems, plan_serves
from shipmill.ops.gate_files import FILES_SHOWN, Outside

from .test_allowed_files import gated, held, outside, verdict
from .test_pr_gate import thread

PLAN = "## Plan\n\n- Serves: G-1\n- Files: `src/a.py`\n- Order: one step\n- Proof: a test"
ASK = f"{UVX} decision ask 7 --to <maintainer> --zone scope"

# --- a folder named without its slash (#3335, #3203, #2829) ------------------------------------------


def test_3335_the_hold_says_the_name_is_a_folder_and_how_to_write_it(tmp_path: Path) -> None:
    """The verdict stays as it was: a bare name allows no file under it (S-085-3)"""
    proc = gated(tmp_path, ("tests/test_a.py", "src/b.py"), {12: thread(verdict("tests", "src/a.py"))})
    assert held(proc) == [
        outside("tests/test_a.py") + "; `tests` is a folder, which allows its files only as `tests/`",
        outside("src/b.py"),
    ]


@pytest.mark.parametrize(
    ("path", "allowed", "folder"),
    [
        ("tests/a.py", ("tests",), "tests"),
        ("src/x/a.py", ("docs", "src/x"), "src/x"),
        ("tests_more/a.py", ("tests",), None),
        ("tests", ("tests",), None),
        ("tests/a.py", ("tests/b",), None),
    ],
)
def test_3335_a_bare_folder_is_an_allowed_path_the_file_sits_under(
    path: str, allowed: tuple[str, ...], folder: str | None
) -> None:
    assert bare_folder(path, allowed) == folder


def test_2829_s171_14_a_folder_with_its_slash_and_a_file_pass() -> None:
    assert unslashed(("tests/", "Makefile"), lambda path: path == "tests") == ""


# --- the way through a held file (#3317) ---------------------------------------------------------------


def test_3317_a_held_file_names_the_question_that_lifts_it() -> None:
    lines = Outside(("src/b.py", "it's/c.py"), (12,), ("src/a.py",), ASK).lines()
    [fix] = {line.fix for line in lines}
    assert fix is not None and fix.startswith(ASK)
    words = shlex.split(fix.replace("<maintainer>", "amy"))
    assert words[words.index("--question") + 1] == "May this pull request change `src/b.py`, `it's/c.py` too?"
    assert words.count("--option") == 2


def test_3317_a_long_hold_names_twenty_files_and_counts_the_rest() -> None:
    lines = Outside(tuple(f"src/m{i}.py" for i in range(FILES_SHOWN + 3)), (12,), (), ASK).lines()
    assert lines[-1] == "and 3 more outside the allowed files"
    assert lines[0].fix is not None and "`src/m19.py` and 3 more too?" in lines[0].fix


# --- one plan, quoted for none (S-171-14) --------------------------------------------------------------


@pytest.mark.parametrize("fence", ["```", "~~~", "````"])
def test_s171_14_a_plan_quoted_in_a_fence_counts_for_none(fence: str) -> None:
    quoted = f"The plan was:\n\n{fence}markdown\n{PLAN}\n{fence}\n"
    ids = frozenset({"G-1"})
    assert plan_problems(PLAN, ids) == [] and plan_serves(PLAN) == "G-1"
    assert plan_problems(quoted, ids) != [] and plan_serves(quoted) is None
    assert plan_problems(f"{quoted}\n{PLAN}", ids) == []


def test_s171_14_a_files_line_quoted_in_a_fence_allows_nothing() -> None:
    body = "Triage: **implement**.\n\n```\n- Files: `src/quoted.py`\n```\n\n- Files: `src/a.py`\n"
    assert files_lines(body) == (("src/a.py",), "")
    assert "- Files: `src/quoted.py`" not in unfenced(body)
