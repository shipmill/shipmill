"""The shared triage verdict fixtures (tests/verdicts.py) are what their readers read: each
builder's text reads back through the verdict reader (`shipmill.domain.marks.verdicts`) as the verdict it says"""

from shipmill.domain import reference
from shipmill.domain.marks import question_family
from shipmill.domain.marks import verdicts as marks_verdicts

from . import verdicts

REPO = "o/r"


def facts(body: str) -> marks_verdicts.Verdict:
    found = marks_verdicts.read(body, REPO)
    assert found is not None
    return found


def goals(*ids: str) -> tuple[reference.GoalRef, ...]:
    return tuple(reference.GoalRef.parse(goal) for goal in ids)


def test_the_verdict_fixture_reads_as_its_word_and_the_goals_it_serves() -> None:
    found = facts(verdicts.verdict("feature", " A new export format.", serves=("G-2", "G-3")))
    assert (found.word, found.serves, found.lead) == ("feature", goals("G-2", "G-3"), goals("G-2", "G-3"))
    assert facts(verdicts.verdict("implement")).implement
    assert facts(verdicts.verdict("clarify", ". Which flag?")).word == "clarify"


def test_the_postponed_fixtures_read_their_revisit_paths() -> None:
    found = facts(verdicts.postponed(". After the parser lands.", "src/a/**", "docs/x.md"))
    assert (found.word, found.revisit) == ("postponed", ("src/a/**", "docs/x.md"))
    assert facts(verdicts.postponed(".")).revisit == ()
    goal_less = facts(verdicts.no_goal(" It asks for x.", revisit=True))
    assert (goal_less.word, goal_less.revisit) == ("postponed", verdicts.DIRECTION_FILES)


def test_the_wont_fix_fixture_reads_as_the_non_goal_it_hits() -> None:
    found = facts(verdicts.wont_fix("N-4", "Not a hosted service", " It asks for a hosted dashboard."))
    assert (found.word, found.hits) == ("won't fix", "N-4")


def test_the_grouped_and_kept_fixtures_read_their_opportunity_and_condition() -> None:
    found = facts(verdicts.grouped("#12"))
    assert (found.word, found.grouped) == ("opportunity", (reference.ItemRef("o/r", 12),))
    kept = facts(verdicts.kept_open("a team asks", serves=("G-1",)))
    assert (kept.word, kept.kept, kept.serves) == ("opportunity", "a team asks", goals("G-1"))


def test_the_plan_fixtures_read_as_product_intakes_plan_verdict() -> None:
    found = facts(verdicts.plan("G-6", " It waits for the maintainer's answer."))
    assert (found.word, found.plan, found.serves) == ("plan", True, goals("G-6"))
    filed = facts(verdicts.filed("W-1 #13, W-2 #14"))
    assert (filed.word, filed.plan, filed.implement) == ("plan", True, False)


def test_the_command_fixtures_are_what_the_commands_post() -> None:
    implement = verdicts.implement(serves=("G-2",), files=("src/a.py",))
    assert facts(implement).implement and facts(implement).serves == goals("G-2")
    assert "\nTriage: **implement**. Serves: G-2.\n" in implement
    proposed = question_family.question(verdicts.proposed(to="amy"))
    assert proposed is not None and {k: str(v) for k, v in proposed.values.items()} == {"zone": "fix", "to": "amy"}
    feature = verdicts.feature(40, goals=("G-1",))
    assert "On hold: the build waits on o/r#40, the spec PR." in feature
    assert (facts(feature).word, facts(feature).serves) == ("feature", goals("G-1"))
    assert facts(verdicts.duplicate(3)).word == "duplicate"
