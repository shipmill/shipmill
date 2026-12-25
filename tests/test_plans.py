"""`shipmill script plans` (specs 028 and 169): a goal plan's grammar and its items, without gh or the
network"""

import json
import subprocess
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import script_plans
from shipmill.domain.items import goal_plan
from shipmill.domain.items.goal import GoalKind
from shipmill.domain.items.goal_plan import WorkKind
from shipmill.domain.marks import plan_marks
from shipmill.domain.marks.agent_marker import marked, stripped
from shipmill.domain.reference import ItemRef
from shipmill.forge.goal_plan import filed_plan
from shipmill.store.checkout import working_tree

from . import pairs
from .moved_commands import Ran, moved, ran

ROOT = Path(__file__).resolve().parents[1]
WORDS = ("script", "plans")

DIRECTION = """# Example

## Mission

Ship it.

## Users

- U-1: A maintainer

## Goals

- G-3: Releases go out on their own
- G-6: Agents propose the work that reaches a goal

## Non-goals

## Quality bar

- Q-1: Every change is proven
"""
SEE_GOALS = (
    "# Example\n\n## Mission\n\nShip it.\n\n## Users\n\n- U-1: A maintainer\n\n## Goals\n\n"
    "See [Goals](product/goals.md).\n\n## Non-goals\n\n## Quality bar\n\n- Q-1: Proven\n"
)
GOALS = {"G-3": None}

WORK_IDS = ["W-1", "W-2", "W-3", "W-4"]


def pair(goal: str = "G-3", work: list[str] = WORK_IDS) -> str:
    """The plan pair `shipmill marker render plan` prints"""
    return pairs.pair(plan_marks.PLAN, "o/r", goal=goal, rev=1, work=work)


PAIR = pair()
PLAN = (
    PAIR
    + """
## Goal

G-3: Releases go out on their own

Trigger: no-work
Measure: none yet

## Work

- W-1 existing: #212
- W-2 feature: A release cut on every green batch
- W-3 fix: The lane stalls on a flaky job (after W-2)
- W-4 feature: Notices name the release (after W-1, W-3)

## Order

The existing issue first, then the feature the fix builds on.

## Milestone

none

## Notes

Left out: dates (D-32).
"""
)
POSTED = marked(PLAN)  # the plan body as `shipmill gh` posts it, its plan pair signed (D-62)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "product.md").write_text(DIRECTION, encoding="utf-8")
    return tmp_path


def check(root: Path, body: str) -> tuple[int, str]:
    """`script plans check`'s exit code and each rule the plan breaks, as `<file>:<line>: <rule>`"""
    file = root / "plan.md"
    file.write_text(body, encoding="utf-8")
    done = ran(*WORDS, "check", str(file), "--root", str(root))
    answer = json.loads(done.out)
    assert done.err == "" and "refusals" not in answer, answer
    assert answer["outcome"] == ("broken" if answer["problems"] else "well formed")
    return done.code, "\n".join(f"{p['file']}:{p['line']}: {p['rule']}" for p in answer["problems"])


def stopped(root: Path, body: str = "") -> dict[str, Any]:
    """The one refusal of a check that could not be made"""
    file = root / "plan.md"
    file.write_text(body or PLAN, encoding="utf-8")
    return refused(ran(*WORDS, "check", str(file), "--root", str(root)))


def refused(done: Ran) -> dict[str, Any]:
    assert done.code == 2 and done.err == "", done
    (found,) = json.loads(done.out)["refusals"]
    assert isinstance(found, dict)
    return found


def no_gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(cmd, 1, "", "gh: Not Found (HTTP 404)")


def items(*argv: str, run: Any, gh: Any = no_gh, tty: bool = False) -> Ran:
    """`script plans items` with GitHub's answers run's, and gh's the permission reads'"""
    return moved({WORDS: partial(script_plans.run, graphql=run, gh=gh)}, [*WORDS, "items", *argv], tty=tty)


def test_s028_6_a_well_formed_plan_passes(root: Path) -> None:
    assert check(root, PLAN) == (0, "")
    without_notes = PLAN.split("## Notes")[0].replace("none\n", "Release 1.0\n")
    assert check(root, without_notes) == (0, "")


def test_s028_6_a_plan_parses_into_its_items() -> None:
    plan, problems = goal_plan.read(PLAN, GOALS)
    assert problems == () and plan is not None
    assert (plan.goal, plan.rev, plan.milestone) == ("G-3", 1, None)
    assert [(i.id, i.kind, i.text, i.after) for i in plan.items] == [
        ("W-1", WorkKind.EXISTING, "#212", ()),
        ("W-2", WorkKind.FEATURE, "A release cut on every green batch", ()),
        ("W-3", WorkKind.FIX, "The lane stalls on a flaky job", ("W-2",)),
        ("W-4", WorkKind.FEATURE, "Notices name the release", ("W-1", "W-3")),
    ]


NO_ITEMS = (
    pair(work=["W-1"])
    + """
## Goal

G-3: Releases go out on their own

## Work

## Order

Nothing to do.

## Milestone

none
"""
)
OPENS = "the body opens with the plan pair"

REFUSED = [
    ("no marker", PLAN.replace(PAIR + "\n", ""), 1, OPENS),
    ("malformed marker", PLAN.replace("rev=1", "rev=0"), 1, OPENS),
    ("legacy marker", PLAN.replace(PAIR, "<!-- shipmill:plan goal=G-3 rev=1 -->"), 1, OPENS),
    ("marker not first", "Hello\n" + PLAN, 1, OPENS),
    ("unlisted goal", PLAN.replace(PAIR, pair("G-9")), 2, "names G-9, which docs/product.md doesn't list"),
    (
        "work not the Work section",
        PLAN.replace(PAIR, pair(work=["W-1", "W-2"])),
        2,
        "work names W-1, W-2, and the Work section lists W-1, W-2, W-3, W-4",
    ),
    ("missing heading", PLAN.replace("## Order\n", ""), 20, "no `## Order` before `## Milestone`"),
    ("missing last heading", PLAN.split("## Milestone")[0], 20, "no `## Milestone` section"),
    ("extra heading", PLAN.replace("## Notes", "## Risks"), 25, "`## Risks` is not a plan heading"),
    ("level-one heading", PLAN.replace("## Notes", "# Notes"), 25, "`# Notes` is not a plan heading"),
    ("second heading", PLAN + "\n## Order\n\nAgain.\n", 29, "a second `## Order`"),
    (
        "out of order",
        PLAN.replace("## Order\n\nThe existing issue first, then the feature the fix builds on.\n\n", "").replace(
            "## Notes", "## Order\n\nLate.\n\n## Notes"
        ),
        21,
        "`## Order` is out of order",
    ),
    ("text before Goal", PLAN.replace("-->\n", "-->\nHello\n"), 3, "nothing but the plan pair comes before"),
    ("no items", NO_ITEMS, 8, "Work holds at least one item"),
    ("item form", PLAN.replace("- W-2 feature:", "- W-2 idea:"), 13, "a Work line is an item"),
    (
        "item without text",
        PLAN.replace("- W-2 feature: A release cut on every green batch", "- W-2 feature:"),
        13,
        "a Work line is an item",
    ),
    (
        "prose in Work",
        PLAN.replace("- W-1 existing: #212\n", "- W-1 existing: #212\nAnd more.\n"),
        13,
        "a Work line is an item",
    ),
    ("duplicate id", PLAN.replace("- W-2 feature:", "- W-1 feature:"), 13, "W-1 is a duplicate item id"),
    ("out of sequence", PLAN.replace("- W-1 existing: #212", "- W-5 existing: #212"), 12, "W-5 is out of sequence"),
    (
        "existing prose",
        PLAN.replace("- W-1 existing: #212", "- W-1 existing: the release issue"),
        12,
        "its text is one issue reference",
    ),
    (
        "existing two refs",
        PLAN.replace("- W-1 existing: #212", "- W-1 existing: #212 #213"),
        12,
        "its text is one issue reference",
    ),
    (
        "after a later item",
        PLAN.replace("(after W-2)", "(after W-4)"),
        14,
        "W-3 comes after W-4, which isn't an item before it",
    ),
    (
        "after itself",
        PLAN.replace("(after W-2)", "(after W-3)"),
        14,
        "W-3 comes after W-3, which isn't an item before it",
    ),
    ("after malformed", PLAN.replace("(after W-2)", "(after 2)"), 14, "`(after ...)` names earlier items"),
    (
        "milestone two lines",
        PLAN.replace("## Milestone\n\nnone\n", "## Milestone\n\nnone\nRelease 1.0\n"),
        24,
        "Milestone holds one line",
    ),
    ("milestone empty", PLAN.replace("## Milestone\n\nnone\n", "## Milestone\n\n"), 22, "Milestone holds one line"),
]


@pytest.mark.parametrize(("case", "body", "line", "rule"), REFUSED, ids=[c[0] for c in REFUSED])
def test_s028_6_check_refuses_naming_the_line_and_rule(
    root: Path,
    case: str,
    body: str,
    line: int,
    rule: str,
) -> None:
    code, err = check(root, body)
    assert code == 2, case
    assert any(f"plan.md:{line}: " in shown and rule in shown for shown in err.splitlines()), err


def test_check_reads_a_moved_goals_section(root: Path) -> None:
    (root / "docs" / "product.md").write_text(SEE_GOALS, encoding="utf-8")
    (root / "docs" / "product").mkdir()
    (root / "docs" / "product" / "goals.md").write_text("## Goals\n\n- G-3: Releases\n", encoding="utf-8")
    assert check(root, PLAN) == (0, "")


MEASURED = DIRECTION.replace("own\n", "own\n  measure: issue_to_release_p90 < 2d\n")
NOT_A_GOAL = "not an item of the form `- G-<n>: <text>`"


def test_check_skips_a_goals_measure_line(root: Path) -> None:
    # #749: a goal's measure line (spec 027) under its item line holds no id and is skipped
    (root / "docs" / "product.md").write_text(MEASURED, encoding="utf-8")
    assert script_plans.goals_of(working_tree(root)) == {"G-3": None, "G-6": None}
    assert check(root, PLAN) == (0, "")


def test_check_skips_a_measure_line_in_a_moved_goals_section(root: Path) -> None:
    (root / "docs" / "product.md").write_text(SEE_GOALS, encoding="utf-8")
    (root / "docs" / "product").mkdir()
    (root / "docs" / "product" / "goals.md").write_text(
        "## Goals\n\n- G-3: Releases\n  measure: change_failure_rate <= 5%\n", encoding="utf-8"
    )
    assert check(root, PLAN) == (0, "")


def test_s071_11_check_reads_goals_that_carry_serves_lines_as_without_them(root: Path) -> None:
    served = DIRECTION.replace("own\n", "own\n  serves: G-2, G-4\n").replace(
        "a goal\n", "a goal\n  measure: issue_to_release_p90 < 2d\n  serves: G-1\n"
    )
    (root / "docs" / "product.md").write_text(served, encoding="utf-8")
    assert script_plans.goals_of(working_tree(root)) == {"G-3": None, "G-6": None}
    assert check(root, PLAN) == (0, "")
    (root / "docs" / "product.md").write_text(DIRECTION.replace("own\n", "own\n\n  serves: G-2\n"), encoding="utf-8")
    assert "docs/product.md:15: " in stopped(root)["message"]  # a serves line after a blank line still stops it


STRAY = [
    ("prose under a goal", MEASURED.replace("  measure:", "And more:"), f"docs/product.md:14: {NOT_A_GOAL}"),
    (
        "unindented measure",
        MEASURED.replace("  measure:", "measure:"),
        "docs/product.md:14: a measure line is `  measure: <metric> <comparison> <target>`",
    ),
    ("other indented key", MEASURED.replace("  measure:", "  target:"), f"docs/product.md:14: {NOT_A_GOAL}"),
    (
        "measure after a blank line",
        MEASURED.replace("\n  measure:", "\n\n  measure:"),
        "docs/product.md:15: a measure line sits right under its goal's item line",
    ),
    (
        "second measure line",
        MEASURED.replace("< 2d\n", "< 2d\n  measure: change_failure_rate <= 5%\n"),
        "docs/product.md:15: a second measure line under G-3",
    ),
    (
        "measure outside Goals",
        MEASURED.replace("maintainer\n", "maintainer\n  measure: x < 1\n"),
        "docs/product.md:10: a measure line sits only under a goal",
    ),
]


@pytest.mark.parametrize(("case", "direction", "error"), STRAY, ids=[c[0] for c in STRAY])
def test_check_still_refuses_a_stray_direction_line(root: Path, case: str, direction: str, error: str) -> None:
    (root / "docs" / "product.md").write_text(direction, encoding="utf-8")
    found = stopped(root)
    assert found["code"] == "DIRECTION_UNREADABLE" and error in found["message"], case
    assert found["fix"].endswith(" product check`")


def test_check_without_a_direction_stops(tmp_path: Path) -> None:
    found = stopped(tmp_path)
    assert found["code"] == "DIRECTION_UNREADABLE" and "docs/product.md" in found["message"]


def test_s169_27_a_file_that_cannot_be_read_is_a_bad_argument(root: Path) -> None:
    missing = refused(ran(*WORDS, "check", str(root / "none.md"), "--root", str(root)))
    assert missing["code"] == "BAD_ARGUMENTS" and "no file" in missing["message"]
    (root / "latin.md").write_bytes(b"caf\xe9")
    latin = refused(ran(*WORDS, "check", str(root / "latin.md"), "--root", str(root)))
    assert latin["code"] == "BAD_ARGUMENTS" and "is not UTF-8 text" in latin["message"]


@pytest.mark.parametrize(
    "argv",
    [("check", "plan.md", "--bot-login", "a[bot]"), ("items", "o/r#3", "--root", "."), ("show", "plan.md"), ("check",)],
)
def test_s169_27_an_option_of_the_other_action_is_refused(argv: tuple[str, ...]) -> None:
    assert refused(ran(*WORDS, *argv))["code"] == "BAD_ARGUMENTS"


def test_s169_27_the_checkout_is_repos_when_root_is_not_given(root: Path) -> None:
    (root / "plan.md").write_text(PLAN, encoding="utf-8")
    assert ran(*WORDS, "check", str(root / "plan.md"), "--repo", str(root)).code == 0
    # a repository whose settings keep the keys v2 dropped is checked as any other: none are read
    (root / ".github").mkdir()
    (root / ".github/shipmill.toml").write_text('[agents]\nnotify = "x"\nremind_hours = 4\n', encoding="utf-8")
    assert ran(*WORDS, "check", str(root / "plan.md"), "--repo", str(root)).code == 0


def issue_node(
    number: int, body: str, *, association: str = "NONE", bot: bool = True, repo: str = "o/r"
) -> dict[str, Any]:
    author = {"__typename": "Bot", "login": "shipmill"} if bot else {"__typename": "User", "login": "someone"}
    return {
        "number": number,
        "body": body,
        "author": author,
        "authorAssociation": association,
        "repository": {"nameWithOwner": repo},
    }


def item_pair(plan: int, work: str) -> str:
    """A filed item's opening: its item pair, the plan-item pair right under it, marked as posted"""
    item = "Filed by shipmill; serves G-3.\n<!-- shipmill:item serves=G-3 -->"
    return marked(f"{item}\n{pairs.pair(plan_marks.ITEM, 'o/r', plan=f'#{plan}', work=work)}\nThe item.")


class Fake:
    """GitHub answering the items query, the plan's sub-issues, and the read of the issues
    labelled project (none); records each call"""

    def __init__(self, body: str, subs: list[dict[str, Any]]) -> None:
        self.body, self.subs = body, subs
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((query, variables))
        if "filedItems: issues" in query:
            listed = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
            return {"data": {"repository": {"filedItems": listed}}}
        return {
            "data": {
                "repository": {
                    "issue": {
                        "number": variables["number"],
                        "body": self.body,
                        "planItems": {"pageInfo": {"hasNextPage": False}, "nodes": self.subs},
                    }
                },
            }
        }


def test_s028_7_items_lists_each_item_and_its_filed_issue() -> None:
    fake = Fake(
        marked(PLAN),
        subs=[
            issue_node(301, item_pair(300, "W-2")),
            issue_node(305, item_pair(300, "W-3"), association="OWNER", bot=False),
            issue_node(304, item_pair(300, "W-3")),
            issue_node(306, item_pair(30, "W-4")),  # another plan's item, linked here by mistake
            issue_node(307, marked(f"Quoted:\n{item_pair(300, 'W-4')}")),  # opens with no pair
            issue_node(308, marked("<!-- shipmill:plan-item #300 W-1 -->\nlegacy")),  # counts for nothing
        ],
    )
    done = items("o/r#300", "--bot-login", "shipmill[bot]", run=fake)
    answer = json.loads(done.out)
    assert (done.code, answer["ok"], answer["command"], answer["plan"]) == (0, True, "script plans", "o/r#300")
    assert answer["items"] == [
        {"id": "W-1", "kind": "existing", "text": "#212", "after": [], "issue": None, "linked": None},
        {
            "id": "W-2",
            "kind": "feature",
            "text": "A release cut on every green batch",
            "after": [],
            "issue": 301,
            "linked": True,
        },
        {
            "id": "W-3",
            "kind": "fix",
            "text": "The lane stalls on a flaky job",
            "after": ["W-2"],
            "issue": 304,
            "linked": True,
        },
        {
            "id": "W-4",
            "kind": "feature",
            "text": "Notices name the release",
            "after": ["W-1", "W-3"],
            "issue": None,
            "linked": None,
        },
    ]
    assert len(fake.calls) == 2  # the sub-issues, then the issues labelled project for W-4
    (query, variables), (labelled, _) = fake.calls
    assert "subIssues" in query and "search" not in query and "search" not in variables  # D10: no search
    assert "filedItems: issues(labels:" in labelled and "search" not in labelled


def carrier_of(work: str, fake: Any, bot_login: str | None = "shipmill[bot]") -> int | None:
    """The number of the issue carrying an item of o/r#300"""
    found = filed_plan(ItemRef("o/r", 300), bot_login, fake)
    return next(None if carrier is None else carrier.number for item, carrier in found.items if item.id == work)


def test_s028_7_items_reads_a_marker_only_from_a_trusted_author_of_this_repo() -> None:
    marker = item_pair(300, "W-2")
    fake = Fake(
        PLAN,
        subs=[
            issue_node(310, marker, bot=False),  # an outsider (D-29)
            issue_node(311, marker, repo="o/other"),  # another repository
        ],
    )
    assert carrier_of("W-2", fake) is None
    assert carrier_of("W-2", Fake(PLAN, [issue_node(312, marker)]), None) is None  # the App's only with --bot-login
    trusted = Fake(PLAN, [issue_node(313, marker, association="MEMBER", bot=False)])
    assert carrier_of("W-2", trusted, None) == 313
    hand = Fake(PLAN, [issue_node(314, stripped(marker), association="MEMBER", bot=False)])
    assert carrier_of("W-2", hand, None) is None  # unsigned: prose


def test_s169_27_an_author_with_write_access_is_trusted_whatever_the_association_reads() -> None:
    """D-223: `items` asks an outsider's permission, once an author, as the other reads do"""
    asked: list[list[str]] = []

    def writer(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"permission": "write"}), "")

    subs = [issue_node(number, item_pair(300, work), bot=False) for number, work in ((315, "W-2"), (316, "W-3"))]
    rows = json.loads(items("o/r#300", run=Fake(PLAN, subs), gh=writer).out)["items"]
    assert [row["issue"] for row in rows] == [None, 315, 316, None]
    assert asked == [["gh", "api", "repos/o/r/collaborators/someone/permission"]]
    rows = json.loads(items("o/r#300", run=Fake(PLAN, subs)).out)["items"]  # the read refused: no permission
    assert [row["issue"] for row in rows] == [None] * 4


def test_items_text_output() -> None:
    done = items("o/r#300", run=Fake(PLAN, []), tty=True)
    assert done.code == 0
    assert done.out.splitlines() == [
        "plan: o/r#300",
        "id: W-1  kind: existing  issue: none  linked: none  after: none  text: #212",
        "id: W-2  kind: feature  issue: none  linked: none  after: none  text: A release cut on every green batch",
        "id: W-3  kind: fix  issue: none  linked: none  after: W-2  text: The lane stalls on a flaky job",
        "id: W-4  kind: feature  issue: none  linked: none  after: W-1, W-3  text: Notices name the release",
    ]


def test_items_on_a_malformed_plan_stops() -> None:
    found = refused(items("o/r#300", run=Fake(PLAN.replace("- W-2 feature:", "- W-1 feature:"), [])))
    assert "o/r#300:13: W-1 is a duplicate item id" in found["message"]


class Paged(Fake):
    """GitHub answering with more sub-issues than one page holds"""

    def __init__(self) -> None:
        super().__init__(PLAN, [])

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        response = super().__call__(query, variables)
        response["data"]["repository"]["issue"]["planItems"]["pageInfo"]["hasNextPage"] = True
        return response


def test_s028_7_items_past_one_page_stops_rather_than_truncating() -> None:
    assert "more than 100 sub-issues" in refused(items("o/r#300", run=Paged()))["message"]


def test_items_on_a_missing_issue_or_graphql_errors_stops() -> None:
    def missing(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        return {"data": {"repository": {"issue": None}}}

    def errors(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        return {"data": None, "errors": [{"message": "Could not resolve to a Repository"}]}

    for run, shown in ((missing, "no issue o/r#300"), (errors, "Could not resolve to a Repository")):
        assert shown in refused(items("o/r#300", run=run))["message"]


def test_items_names_a_plan_as_owner_repo_number() -> None:
    found = refused(items("#300", run=Fake(PLAN, [])))
    assert found["code"] == "BAD_ARGUMENTS" and "owner/repo#N" in found["message"]


# -- the plan a goal's next plan follows (spec 097, #1712)

FOLLOWING = PLAN.replace("Measure: none yet\n", "Measure: none yet\nFollows: #752\n")


def test_s097_8_one_follows_line_after_measure_passes(root: Path) -> None:
    assert check(root, FOLLOWING) == (0, "")
    assert check(root, PLAN) == (0, "")  # none: a goal's first plan, or one before spec 097
    later = FOLLOWING.replace("Follows: #752\n", "\nFollows: #752\n")  # a blank line between is fine
    assert check(root, later) == (0, "")
    plan, _ = goal_plan.read(FOLLOWING, GOALS)
    assert plan is not None and plan.follows == 752 and [i.id for i in plan.items] == ["W-1", "W-2", "W-3", "W-4"]
    first, _ = goal_plan.read(PLAN, GOALS)
    assert first is not None and first.follows is None


@pytest.mark.parametrize(
    ("name", "body", "line", "rule"),
    [
        ("no #", FOLLOWING.replace("#752", "752"), 9, "a Follows line is `Follows: #<n>`"),
        ("a repo", FOLLOWING.replace("#752", "o/r#752"), 9, "a Follows line is `Follows: #<n>`"),
        ("two plans", FOLLOWING.replace("#752", "#752, #800"), 9, "a Follows line is `Follows: #<n>`"),
        ("words", FOLLOWING.replace("#752", "#752 (the last one)"), 9, "a Follows line is `Follows: #<n>`"),
        ("before Measure", PLAN.replace("Trigger:", "Follows: #752\nTrigger:"), 7, "comes after the Goal section's"),
        ("second", FOLLOWING.replace("#752\n", "#752\nFollows: #753\n"), 10, "a second `Follows: #<n>` line"),
        ("in Order", PLAN.replace("then the feature", "then the feature\nFollows: #752\n"), 20, "belongs in the Goal"),
        ("in Notes", PLAN + "Follows: #752\n", 28, "belongs in the Goal section"),
    ],
)
def test_s097_8_any_other_follows_line_exits_2_naming_it(
    root: Path, name: str, body: str, line: int, rule: str
) -> None:
    code, err = check(root, body)
    assert code == 2, name
    assert f"plan.md:{line}: " in err and rule in err, err


# -- the Goal section's lines for the goal's kind (spec 105, #1731)

KINDS = DIRECTION.replace(
    "reaches a goal\n",
    "reaches a goal\n"
    "- G-4: The maintainer sees what waits on them. Check: `queue --fleet` lists it all. By: 2026-12-31\n"
    "- G-5: Held: agents keep to the direction. Threshold: every pull request names a goal. Source: the plan check\n"
    "  measure: issue_to_release_p90 < 2d\n"
    "- G-7: A release goal. Check: 0.7.0 is out. By: v0.7.0\n",
)
GOAL_PLAN = PLAN.replace(PAIR, pair("G-4")).replace(
    "Measure: none yet\n", "Check: `queue --fleet` lists it all\nBy: 2026-12-31\n"
)
MEASURE_PLAN = PLAN.replace(PAIR, pair("G-5")).replace(
    "Measure: none yet\n",
    "Threshold: every pull request names a goal\nSource: the plan check\nMeasure: issue_to_release_p90 < 2d\n",
)


@pytest.fixture
def kinded(root: Path) -> Path:
    (root / "docs" / "product.md").write_text(KINDS, encoding="utf-8")
    return root


def test_s105_9_check_reads_each_goals_kind_from_the_direction(kinded: Path) -> None:
    assert script_plans.goals_of(working_tree(kinded)) == {
        "G-3": None,
        "G-6": None,
        "G-4": GoalKind.GOAL,
        "G-5": GoalKind.MEASURE,
        "G-7": GoalKind.GOAL,
    }


@pytest.mark.parametrize("end", ["Met: 2026-11-29", "Dropped: 2026-11-29: moot"])
def test_s106_1_a_met_or_dropped_goal_reads_as_kind_goal(kinded: Path, end: str) -> None:
    ended = KINDS.replace("By: 2026-12-31\n", f"By: 2026-12-31. {end}\n")
    (kinded / "docs" / "product.md").write_text(ended, encoding="utf-8")
    assert script_plans.goals_of(working_tree(kinded))["G-4"] is GoalKind.GOAL


def test_s105_9_check_reads_this_repositorys_direction() -> None:
    kinds = script_plans.goals_of(working_tree(ROOT))
    assert kinds["G-1"] is GoalKind.MEASURE and kinds["G-13"] is GoalKind.GOAL


def test_s105_9_check_passes_a_plan_for_each_kind(kinded: Path) -> None:
    assert check(kinded, GOAL_PLAN) == (0, "")
    release = GOAL_PLAN.replace(pair("G-4"), pair("G-7")).replace("By: 2026-12-31", "By: v0.7.0")
    assert check(kinded, release) == (0, "")
    assert check(kinded, MEASURE_PLAN) == (0, "")
    assert check(kinded, PLAN) == (0, "")  # kind none: `Measure:` alone, as before
    # spec 097's Follows line comes after the last of the kind's lines
    following = GOAL_PLAN.replace("By: 2026-12-31\n", "By: 2026-12-31\nFollows: #752\n")
    assert check(kinded, following) == (0, "")
    measured = MEASURE_PLAN.replace("< 2d\n", "< 2d\nFollows: #752\n")
    assert check(kinded, measured) == (0, "")
    # without the direction (`items` reads a plan as written), the lines show the kind
    plan, problems = goal_plan.read(following)
    assert problems == () and plan is not None and plan.follows == 752


GOAL_SECTION_REFUSED = [
    (
        "goal without Check",
        GOAL_PLAN.replace("Check: `queue --fleet` lists it all\n", ""),
        9,
        "no `Check: <check>` line",
    ),
    ("goal without By", GOAL_PLAN.replace("By: 2026-12-31\n", ""), 9, "no `By: <horizon>` line"),
    (
        "goal with Measure",
        GOAL_PLAN.replace("By: 2026-12-31\n", "By: 2026-12-31\nMeasure: none\n"),
        10,
        "`Measure:` line",
    ),
    ("goal with Source", GOAL_PLAN.replace("By: 2026-12-31\n", "By: 2026-12-31\nSource: x\n"), 10, "`Source:` line"),
    ("goal By twice", GOAL_PLAN.replace("By: 2026-12-31\n", "By: 2026-12-31\nBy: 0.7.0\n"), 10, "a second `By:` line"),
    ("goal Check twice", GOAL_PLAN.replace("Check:", "Check: twice\nCheck:"), 9, "a second `Check:` line"),
    ("goal bad horizon", GOAL_PLAN.replace("By: 2026-12-31", "By: Q4"), 9, "a By line's horizon is a date"),
    ("goal no calendar date", GOAL_PLAN.replace("By: 2026-12-31", "By: 2026-13-01"), 9, "got `2026-13-01`"),
    ("goal empty Check", GOAL_PLAN.replace("Check: `queue --fleet` lists it all", "Check:"), 8, "`Check: <check>`"),
    (
        "goal By before Check",
        GOAL_PLAN.replace("Check: `queue --fleet` lists it all\nBy: 2026-12-31\n", "By: 2026-12-31\nCheck: c\n"),
        9,
        "`Check:` comes before `By:`",
    ),
    (
        "goal before Trigger",
        GOAL_PLAN.replace("Trigger: no-work\n", "").replace("By: 2026-12-31\n", "By: 2026-12-31\nTrigger: no-work\n"),
        7,
        "comes after the Goal section's `Trigger:` line",
    ),
    (
        "goal Follows before By",
        GOAL_PLAN.replace("By: 2026-12-31\n", "Follows: #752\nBy: 2026-12-31\n"),
        9,
        "comes after the Goal section's `By:` line",
    ),
    (
        "measure without Threshold",
        MEASURE_PLAN.replace("Threshold: every pull request names a goal\n", ""),
        10,
        "no `Threshold: <threshold>` line",
    ),
    ("measure without Source", MEASURE_PLAN.replace("Source: the plan check\n", ""), 10, "no `Source: <source>` line"),
    ("measure without Measure", MEASURE_PLAN.replace("Measure: issue_to_release_p90 < 2d\n", ""), 10, "no `Measure:"),
    (
        "measure with Check",
        MEASURE_PLAN.replace("Trigger: no-work\n", "Trigger: no-work\nCheck: c\n"),
        8,
        "`Check:` line",
    ),
    ("measure with By", MEASURE_PLAN.replace("< 2d\n", "< 2d\nBy: 2026-12-31\n"), 11, "`By:` line"),
    (
        "measure Source twice",
        MEASURE_PLAN.replace("Source: the plan check\n", "Source: a\nSource: b\n"),
        10,
        "a second `Source:`",
    ),
    (
        "measure Measure first",
        MEASURE_PLAN.replace("Measure: issue_to_release_p90 < 2d\n", "").replace(
            "Trigger: no-work\n", "Trigger: no-work\nMeasure: none\n"
        ),
        9,
        "`Threshold:` comes before `Measure:`",
    ),
    ("none with Check", PLAN.replace("Measure: none yet\n", "Measure: none yet\nCheck: c\n"), 9, "`Check:` line"),
    (
        "none with Threshold",
        PLAN.replace("Measure: none yet\n", "Threshold: t\nMeasure: none yet\n"),
        8,
        "`Threshold:` line",
    ),
    (
        "none without Measure",
        PLAN.replace("Measure: none yet\n", ""),
        8,
        "no `Measure: <the measure line, or none>` line",
    ),
    (
        "none Measure twice",
        PLAN.replace("Measure: none yet\n", "Measure: none yet\nMeasure: none\n"),
        9,
        "a second `Measure:`",
    ),
]


@pytest.mark.parametrize(
    ("case", "body", "line", "rule"), GOAL_SECTION_REFUSED, ids=[c[0] for c in GOAL_SECTION_REFUSED]
)
def test_s105_9_check_refuses_a_goal_section_line_naming_it(
    kinded: Path,
    case: str,
    body: str,
    line: int,
    rule: str,
) -> None:
    code, err = check(kinded, body)
    assert code == 2, case
    assert any(f"plan.md:{line}: " in shown and rule in shown for shown in err.splitlines()), err


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("Ship. Check: c", "`. Check: ` with no `. By: ` after it"),
        ("Ship. By: 2026-12-31", "`. By: ` with no `. Check: ` before it"),
        ("Ship. Check: c. By: 2026-12-31.", "a horizon is a date"),
        ("Held: x. Source: s", "`Held: ` with no `. Threshold: `"),
        ("Held: x. Threshold: t. Source: s. Check: c. By: 0.7.0", "the text holds both a goal's labels"),
        (". Check: c. By: 0.7.0", "its outcome is empty"),
    ],
)
def test_s105_9_check_stops_on_a_malformed_goal_in_the_direction(root: Path, text: str, rule: str) -> None:
    (root / "docs" / "product.md").write_text(DIRECTION.replace("Releases go out on their own", text), encoding="utf-8")
    found = stopped(root)
    assert "docs/product.md:13: G-3: " in found["message"] and rule in found["message"], found
