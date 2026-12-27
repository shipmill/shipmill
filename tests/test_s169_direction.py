"""Spec 169 (S-169-13): `policy.direction`, the one reader of `docs/product.md`, strict as
`shipmill product check`, which reads with it. The texts the looser readers read differently are the
`changed` tests, listed in docs/v2-cases/text-readers.md"""

from pathlib import Path

import pytest

from shipmill import ops
from shipmill.commands import script_plans
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.host import spec_check
from shipmill.host.checkout import working_tree
from shipmill.host.merge_base import direction_ids
from shipmill.policy.direction import DirectionReading, GoalKind, ItemId, Metric, OutsideRepo, Prefix, Section, read

from . import line_files

ROOT = Path(__file__).resolve().parents[1]

WELL_FORMED = """\
# Acme

## Mission

Acme ships widgets.

It ships them fast.

## Users

- U-1: A widget buyer

## Goals

- G-1: Widgets reach buyers in a day
  measure: lead_time_median < 24h
  serves: G-2, G-5
- G-3: Buyers can track a widget. Check: the page answers. By: 2027-01-31
- G-4: Old. Check: c. By: v1.2.3. Dropped: 2026-12-01: no buyer asked

## Non-goals

## Quality bar

- Q-1: Every widget is tested
"""


def files(text: str, users: str | None) -> dict[str, str]:
    return {"docs/product.md": text} | ({} if users is None else {"docs/product/users.md": users})


def problems(text: str, users: str | None = None) -> list[str]:
    found = read(files(text, users).get)
    assert (found.direction is None) == bool(found.problems)
    return [str(problem) for problem in found.problems]


def replaced(old: str, new: str) -> str:
    assert WELL_FORMED.count(old) == 1
    return WELL_FORMED.replace(old, new)


def test_s169_13_a_well_formed_direction() -> None:
    found = read(files(WELL_FORMED, None).get)
    assert found.problems == ()
    direction = found.direction
    assert direction is not None
    assert (direction.name, direction.mission) == ("Acme", "Acme ships widgets.\n\nIt ships them fast.")
    assert [str(item.id) for item in direction.all_items()] == ["U-1", "G-1", "G-3", "G-4", "Q-1"]
    assert direction.items(Section.NON_GOALS) == ()
    first, second, third = direction.goals
    assert first.measure is not None and (first.measure.metric, first.measure.target) == (Metric.LEAD_TIME_MEDIAN, 24.0)
    assert first.serves is not None and first.serves.ids() == ["G-2", "G-5"]
    assert second.form is not None and second.form.kind is GoalKind.GOAL
    assert str(third.form) == third.text
    (served,) = found.served
    assert (str(served.path), served.line, served.serves) == ("docs/product.md", 17, first.serves)


def test_s169_13_the_repos_own_direction_is_read_whole() -> None:
    paths = [ROOT / "docs/product.md", *(ROOT / "docs/product").glob("*.md")]
    texts = {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8") for path in paths}
    found = read(texts.get)
    assert found.problems == ()
    assert found.direction == line_files.read(ROOT)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (
            replaced("- G-3: Buyers", "A stray line\n- G-3: Buyers"),
            "docs/product.md:18: not an item of the form `- G-<n>: <text>`: `A stray line`",
        ),
        (
            replaced("- U-1: A widget", "- G-9: A widget"),
            "docs/product.md:11: `## Users` holds U-n items; got G-9",
        ),
        (
            replaced("- G-3: Buyers", "- G-1: Buyers"),
            "docs/product.md:18: G-1 again; it is already on docs/product.md:15",
        ),
    ],
)
def test_s169_13_a_stray_line_a_wrong_prefix_and_an_id_twice(text: str, problem: str) -> None:
    """S-169-13: each is refused, naming the line and the rule"""
    assert problems(text) == [problem]


def test_s169_13_every_break_is_named() -> None:
    """S-169-13: every break of the direction, and of a moved section's file, with its file and line"""
    text = replaced("- U-1: A widget buyer", "See [Users](product/users.md).").replace("- Q-1: Every", "- Q-1 Every")
    users = "## Users\n\n- U-1: A buyer\n- U-1: Again\nstray\n"
    assert problems(text, users) == [
        "docs/product/users.md:4: U-1 again; it is already on docs/product/users.md:3",
        "docs/product/users.md:5: not an item of the form `- U-<n>: <text>`: `stray`",
        "docs/product.md:25: not an item of the form `- Q-<n>: <text>`: `- Q-1 Every widget is tested`",
    ]


def test_s169_13_a_missing_file_and_a_link_out_of_the_repo() -> None:
    """Whoever gives the texts says what is missing and what is a link out: both are breaks"""

    def outside(path: str) -> str | None:
        raise OutsideRepo(path)

    def users_outside(path: str) -> str | None:
        if path == "docs/product.md":
            return replaced("- U-1: A widget buyer", "See [Users](product/users.md).")
        raise OutsideRepo(path)

    def said(found: DirectionReading) -> list[str]:
        assert found.direction is None
        return [str(problem) for problem in found.problems]

    nothing: dict[str, str] = {}
    assert said(read(nothing.get)) == [
        "docs/product.md:1: no such file; the direction is docs/product.md, in the grammar of spec 024"
    ]
    assert said(read(nothing.get, at="origin/main")) == ["docs/product.md:1: no docs/product.md at origin/main"]
    assert said(read(outside)) == ["docs/product.md:1: a symlink out of docs/; the direction is a file in the repo"]
    assert said(read(users_outside)) == [
        "docs/product.md:11: docs/product/users.md is a symlink out of docs/product/; a moved section is a file there"
    ]


def test_s169_13_changed_an_id_past_18_digits_is_no_item() -> None:
    """A changed case: the reader `product.py` had until slice 23 read an id of any length, and
    raised past Python's 4,300 digits"""
    text = replaced("- G-3: Buyers", f"- G-{'9' * 19}: Buyers")
    (problem,) = problems(text)
    assert problem.startswith("docs/product.md:18: not an item of the form `- G-<n>: <text>`: ")
    longest = replaced("- G-3: Buyers", f"- G-{'9' * 5000}: Buyers")
    assert len(problems(longest)) == 1
    assert ItemId.parse(f"G-{'9' * 18}") == ItemId(Prefix.GOAL, int("9" * 18))


@pytest.mark.parametrize(
    "text",
    [
        replaced("- U-1: A widget", "stray\n- U-1: A widget"),
        replaced("- U-1: A widget", "- G-9: A widget"),
        replaced("- G-3: Buyers", "- G-1: Buyers"),
        replaced("## Goals", "## Goals ##"),
        replaced("## Non-goals\n\n", ""),
        replaced("It ships them fast.", "```\n## Example\n```"),
    ],
)
def test_s169_13_changed_the_looser_readers_pass_what_is_refused(tmp_path: Path, text: str) -> None:
    """The changed cases of `script specs`, whose own reader passed each of these breaks: the one reader
    refuses each, as `product check` does, and so do `script plans` (S-169-27) and the merge gate (S-171-12),
    which read through it"""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/product.md").write_text(text, encoding="utf-8")
    assert problems(text) != []
    (tmp_path / "docs/specs").mkdir()
    assert spec_check.problems(tmp_path) == tuple(str(problem) for problem in problems(text))
    with pytest.raises(ops.Refused, match="a plan's goal is one the direction lists"):
        script_plans.goals_of(working_tree(tmp_path))
    with pytest.raises(GateError, match=r"^docs/product.md.*the maintainer merges the fix by hand"):
        direction_ids(files(text, None).get)
