"""Spec 111's last part: the watch hands intake's GOAL_GONE and DECLINE_RECHECK in tier 7
(S-111-12), the skills give each spec 111 state its step (S-111-13), and the direction
recheck question is written once for both skills, with its marker line (S-111-14)"""

import datetime as dt
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import question_family
from shipmill import walk as gate_walk
from shipmill.agent_marker import marked
from shipmill.domain.items import intake_rows
from shipmill.findings import Finding
from shipmill.gate import parse_findings
from shipmill.state import intake as intake_module

from . import intake_out
from .test_intake_direction_recheck import GONE, REASON, declined, recheck, serving
from .test_intake_state import issue, said

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
WATCH = SKILLS / "github-ship-watch" / "scripts" / "watch_state.py"
INTAKE = SKILLS / "product-intake" / "scripts" / "intake_state.py"
TRIAGE_SKILL = SKILLS / "github-issue-triage" / "SKILL.md"
RUBRIC = SKILLS / "github-issue-triage" / "references" / "triage-rubric.md"
COMMENTS = SKILLS / "github-issue-triage" / "references" / "comments.md"
INTAKE_SKILL = SKILLS / "product-intake" / "SKILL.md"
OPPORTUNITY = SKILLS / "product-intake" / "references" / "opportunity.md"
BOT = "shipmill-app[bot]"
REPO = "o/r"
NOW = dt.datetime(2026, 11, 22, 12, 0, tzinfo=dt.timezone.utc)  # noqa: UP017 (as the other watch tests)
RETRY = dt.timedelta(hours=6)


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load("watch_state_direction_recheck_steps", WATCH)


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return intake_module


def flat(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


# -- S-111-12: intake's GOAL_GONE and DECLINE_RECHECK are tier 7's -------------------------


def intake_text(ist: ModuleType, author: str = BOT, association: str = "NONE") -> str:
    """intake_state.py --plans --json's lines for a GOAL_GONE and a DECLINE_RECHECK
    opportunity, after the autonomy line, each as the script itself prints it"""
    rows = [
        intake_rows.Item(
            10, "opportunity", "SECRET", 0, state="GOAL_GONE", note=GONE[1], author=author, association=association
        ),
        intake_rows.Item(
            12,
            "opportunity",
            "SECRET",
            0,
            state="DECLINE_RECHECK",
            note="declined on N-4, which the direction no longer lists",
            author=author,
            association=association,
        ),
    ]
    first = json.dumps(intake_out.lines(intake_out.answer())[0])
    return "\n".join([first, *(json.dumps(intake_rows.json_row(r)) for r in rows)]) + "\n"


def test_s111_12_intakes_rows_are_actions_of_the_plans_row(ws: ModuleType, ist: ModuleType) -> None:
    assert {"GOAL_GONE", "DECLINE_RECHECK"} <= set(ws.OPPORTUNITY_ACTION) <= set(ws.PLANS_ACTION)
    (row,) = ws.plans_rows(intake_text(ist), REPO, BOT, trusted_only=True).rows
    assert (row.state, row.detail) == ("PLANS", "GOAL_GONE #10; DECLINE_RECHECK #12")
    assert row.action and row.json()["agent"] is True
    assert "SECRET" not in row.detail and "no longer lists" not in row.detail  # numbers only (D-16)
    # neither is a feedback row: the PLANS row alone hands them
    assert ws.feedback_rows(intake_text(ist), REPO, NOW, BOT).rows == []


def test_s111_12_the_gate_hands_them_in_tier_7(ws: ModuleType, ist: ModuleType) -> None:
    assert "PLANS" in ws.TIERS[7] and ws.TIERS[7] == gate_walk.TIERS[7] and "PLANS" in gate_walk.SWEPT
    printed = "\n".join(json.dumps(r.json(), sort_keys=True) for r in ws.plans_rows(intake_text(ist), REPO, BOT).rows)
    (plans,) = parse_findings(printed)
    assert plans.kind == "PLANS" and gate_walk.tier_of(plans) == 7
    swept = gate_walk.Swept(NOW, (plans,), None)
    found = gate_walk.walk(gate_walk.Rows(()), gate_walk.Changes("sig"), swept, gate_walk.Handed(), NOW, RETRY, False)
    assert (found.item, found.tier) == (plans, 7)


def test_s111_12_an_outsiders_opportunity_starts_no_session(ws: ModuleType, ist: ModuleType) -> None:
    headless = ws.plans_rows(intake_text(ist, "drive-by"), REPO, BOT, trusted_only=True)
    assert headless.rows == [] and headless.untrusted == {10, 12}  # D-16


def test_s111_12_triages_decline_recheck_stays_an_issue_of_tier_6(ws: ModuleType) -> None:
    assert "DECLINE_RECHECK" in ws.TRIAGE_ACTION and "REVISIT" in ws.TRIAGE_ACTION
    found = Finding("ISSUES", REPO, "DECLINE_RECHECK #11", True, (), "/shipmill:github-issue-triage o/r")
    assert found.kind == "ISSUES DECLINE_RECHECK" and gate_walk.tier_of(found) == 6


# -- S-111-13: the skills' steps -----------------------------------------------------------


def test_s111_13_triage_gives_revisit_with_a_direction_note_and_decline_recheck() -> None:
    skill = flat(TRIAGE_SKILL.parent / "references" / "flags.md")
    assert (
        "- **REVISIT with a direction note** (spec 111: `direction changed in <sha7> after the postpone`,"
        " `serves G-n, which the direction no longer lists` or `records as dropped`, or `hits N-n, which the"
        " direction no longer lists`): triage the issue again against today's direction" in skill
    )
    assert "and post a new verdict comment" in skill
    assert (
        "- **DECLINE_RECHECK:** a closed won't fix whose non-goal the direction no longer lists, noted"
        " `N-n is no longer a non-goal` (spec 111). Reopen it with `shipmill gh issue reopen <n>`: its won't fix"
        " was triage's own verdict, in the `triage-verdict` zone (D-48)" in skill
    )
    assert (
        "Then triage it again as REVISIT with a direction note says; a user's request goes to product intake" in skill
    )
    rubric = flat(RUBRIC)
    assert "With a direction note (spec 111)" in rubric and "post a new verdict comment" in rubric
    assert (
        "| DECLINE_RECHECK | A closed won't fix whose non-goal the direction no longer lists (spec 111): reopen it"
        in rubric
    )


def test_s111_13_intake_gives_goal_gone_and_decline_recheck() -> None:
    skill = flat(INTAKE_SKILL)
    goal_gone = skill[skill.index("| GOAL_GONE |") : skill.index("| DECLINE_RECHECK |")]
    assert "On an OPPORTUNITY_OPEN, rewrite the body's `Serves:` line against today's goals" in goal_gone
    assert "(`Serves no goal` when none fits)" in goal_gone
    assert (
        "On an ACCEPTED or ACCEPTED_INTO one the maintainer chose it for that goal: ask one needs-decision" in goal_gone
    )
    decline = skill[skill.index("| DECLINE_RECHECK |") : skill.index("| NO_REASON |")]
    assert "Never reopen it (rule 3, D-10): ask one needs-decision question" in decline
    assert "with its marker line; only the maintainer reopens it" in decline
    assert "references/opportunity.md" in goal_gone and "references/opportunity.md" in decline


# -- S-111-14: the direction recheck question ----------------------------------------------


def section(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index("## The direction recheck\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def questions(path: Path) -> list[str]:
    return re.findall(r"```markdown\n(.*?)```", section(path), re.DOTALL)


def filled(template: str, ident: str) -> str:
    """The question as a session posts it: each placeholder filled, the id in its marker"""
    return re.sub(r"\{[^}]*\}", lambda m: ident if m.group(0) in ("{G-n}", "{N-n}") else "x", template)


def test_s111_14_both_skills_give_the_same_two_questions() -> None:
    assert questions(COMMENTS) == questions(OPPORTUNITY)
    assert len(questions(COMMENTS)) == 2
    for path in (COMMENTS, OPPORTUNITY):
        prose = " ".join(section(path).split())
        assert "--zone scope --recheck <id>" in prose  # spec 150: `decision ask` writes the pair
        assert "the id it rechecks in" in prose and "needs-decision marker" in prose
        assert "`{sha7}` is the commit" in prose
        # the accept is taken up in the body: intake reads `accept G-m` only on an accept from spec 106 on
        assert "reply `accept {G-m}` and shipmill rewrites its `Serves:` line to {G-m}" in prose
        assert "Taking up `accept {G-m}`, rewrite the body's `Serves:` line to name {G-m}" in prose


@pytest.mark.parametrize(("index", "ident"), [(0, "{G-n}"), (1, "{N-n}")])
def test_s111_14_each_question_has_its_shape_and_marker_line(index: int, ident: str) -> None:
    lines = questions(COMMENTS)[index].splitlines()
    # the needs-decision shape (spec 160): the visible line and the marker naming the zone (#1922,
    # D-130) and the id it rechecks, then the one mention (D-61), options with one recommended
    assert lines[:2] == [
        f"Asks @{{login}} to decide in zone scope, rechecking {ident}.",
        f"<!-- shipmill:needs-decision zone=scope to={{login}} recheck={ident} -->",
    ]
    assert lines[2].startswith("@{login} Decision needed: ") and ident in lines[2] and "since {sha7}" in lines[2]
    options = [line for line in lines if re.match(r"[0-9]\. ", line)]
    assert len(options) == 2 and sum("(recommended)" in o for o in options) == 1
    assert lines[-1].startswith("Reply here with a number or your own answer;")
    if ident == "{G-n}":
        assert options[0].startswith("1. Keep it under {G-m}") and options[1].startswith("2. Decline it")
    else:
        assert options[0].startswith("1. Reopen it") and options[1].startswith("2. Keep it declined")
        assert "Only you reopen it: shipmill never does (D-10)." in lines[-1]


def test_s111_14_the_posted_question_settles_goal_gone_and_decline_recheck(ist: ModuleType) -> None:
    goal, non_goal = questions(OPPORTUNITY)
    posted = [filled(goal, "G-9"), filled(non_goal, "N-4")]
    assert question_family.recheck(marked(posted[0])) == "G-9"

    def by_app(body: str) -> dict[str, object]:
        return said(f"{body}<!-- shipmill:agent -->", "2026-11-21T10:00:00Z", "NONE", "shipmill-app", "Bot")

    accepted = serving(11, "Serves: G-9.", 1, by_app(posted[0]), labels=("planned",))
    decline = declined(12, 2, REASON, by_app(posted[1]))
    found = recheck(ist, [issue(2)], [accepted, decline])
    assert found == {11: ("ACCEPTED", "asked about G-9"), 12: ("DECLINED", REASON)}
    # the answer taken up: `Serves:` rewritten to a listed goal reads ACCEPTED, no GOAL_GONE again
    rewritten = serving(11, "Serves: G-1.", 1, labels=("planned",))
    assert recheck(ist, [issue(1)], [rewritten])[11][0] == "ACCEPTED"
