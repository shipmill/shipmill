"""The shared triage verdict fixtures (tests/verdicts.py) are what their readers read: each
builder's text reads back through triage's verdict reader as the verdict it says"""

from shipmill import model, question_family
from shipmill.state import triage

from . import verdicts

REPO = ("o", "r")


def facts(body: str) -> model.TriageVerdict:
    return triage.verdict_facts(body, verdicts.MARKER, REPO)


def goals(*ids: str) -> tuple[model.GoalRef, ...]:
    return tuple(model.GoalRef.parse(goal) for goal in ids)


def test_the_verdict_fixture_reads_as_its_word_and_the_goals_it_serves() -> None:
    found = facts(verdicts.verdict("feature", " A new export format.", serves=("G-2", "G-3")))
    assert (found.word, found.serves, found.lead) == ("feature", goals("G-2", "G-3"), goals("G-2", "G-3"))
    assert verdicts.verdict("implement") == "Triage: **implement**"
    assert facts(verdicts.verdict("implement")).implement
    assert facts(verdicts.verdict("clarify", ". Which flag?")).word == "clarify"


def test_the_plain_fixture_has_no_bold_word_and_still_says_implement() -> None:
    assert verdicts.plain("implement", ", a build issue of S-007") == "Triage: implement, a build issue of S-007"
    found = facts(verdicts.plain("implement"))
    assert found.word is None and found.implement


def test_the_postponed_fixtures_read_their_revisit_paths() -> None:
    found = facts(verdicts.postponed(". After the parser lands.", "src/a/**", "docs/x.md"))
    assert found.word == "postponed"
    assert found.revisit == model.RevisitLine(("src/a/**", "docs/x.md"), True)
    assert facts(verdicts.postponed(".")).revisit is None
    goal_less = facts(verdicts.no_goal(" It asks for x.", revisit=True))
    assert goal_less.word == "postponed"
    assert goal_less.revisit == model.RevisitLine(verdicts.DIRECTION_FILES, True)


def test_the_wont_fix_fixture_reads_as_the_non_goal_it_hits() -> None:
    found = facts(verdicts.wont_fix("N-4", "Not a hosted service", " It asks for a hosted dashboard."))
    assert (found.word, found.hits) == ("won't fix", "N-4")
    assert facts(verdicts.wont_fix("N-3")).hits == "N-3"


def test_the_grouped_and_kept_fixtures_read_their_opportunity_and_condition() -> None:
    found = facts(verdicts.grouped("#12"))
    assert (found.word, found.grouped) == ("opportunity", (model.ItemRef("o/r", 12),))
    assert facts(verdicts.grouped("#16", None)).grouped == (model.ItemRef("o/r", 16),)
    kept = verdicts.kept_open("a team asks", serves=("G-1",))
    assert facts(kept).word == "opportunity"
    found_kept = triage.KEPT_LINE.search(kept)
    assert found_kept is not None and found_kept[1] == "a team asks"


def test_the_plan_fixtures_read_as_product_intakes_plan_verdict() -> None:
    found = facts(verdicts.plan("G-6", " It waits for the maintainer's answer."))
    assert (found.word, found.plan, found.serves) == ("plan", True, goals("G-6"))
    filed = facts(verdicts.filed("W-1 #13, W-2 #14"))
    assert (filed.word, filed.plan, filed.implement) == ("plan", True, False)


def test_the_command_fixtures_are_what_the_commands_post() -> None:
    implement = verdicts.implement(serves=("G-2",), files=("src/a.py",))
    assert implement.startswith("Triage: **implement**. Serves: G-2.\n")
    assert facts(implement).implement and facts(implement).serves == goals("G-2")
    proposed = question_family.question(verdicts.proposed(to="amy"))
    assert proposed is not None and {k: str(v) for k, v in proposed.values.items()} == {"zone": "fix", "to": "amy"}
    feature = verdicts.feature(40, goals=("G-1",))
    assert feature.startswith("Triage: **feature**. Serves: G-1. The behaviour is new")
    assert "On hold: the build waits on o/r#40, the spec PR." in feature
    assert facts(feature).word == "feature"
    duplicate = verdicts.duplicate(3)
    assert duplicate.startswith("Triage: **duplicate** of #3.\n") and facts(duplicate).word == "duplicate"
