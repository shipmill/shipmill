"""D-235: a lesson from an agent's mistake becomes a rule in code (a test, a hook or the gate), and no
skill or template sends one to the evals, which are removed"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = sorted(path.parent.name for path in (ROOT / "skills").glob("*/SKILL.md"))


def folded(path: Path) -> str:
    """A file with its line wrapping folded, so a statement reads as one line"""
    return " ".join(path.read_text(encoding="utf-8").split())


def section(text: str, heading: str) -> str:
    """The body of a `## <heading>` section in a folded text, up to the next `## `"""
    assert f"## {heading} " in text, heading
    return text.split(f"## {heading} ", 1)[1].split(" ## ", 1)[0]


def test_the_postmortem_template_asks_for_the_rule_in_code() -> None:
    text = folded(ROOT / "docs" / "postmortems" / "TEMPLATE.md")
    assert "## Eval case" not in text
    body = section(text, "Rule in code")
    assert "The test, hook, or gate check that now holds what an agent got wrong" in body
    assert "`none:` and why no agent's instructions were involved" in body


def test_every_skill_is_checked() -> None:
    # a new skill joins the parametrized test below by having a SKILL.md
    assert len(SKILLS) >= 6
    assert {"github-issue-resolve", "shipmill-setup"} <= set(SKILLS)


@pytest.mark.parametrize("skill", SKILLS)
def test_each_skill_puts_a_rule_that_must_hold_in_code(skill: str) -> None:
    body = section(folded(ROOT / "skills" / skill / "SKILL.md") + " ## ", "Improve the skill")
    assert (
        "When a rule must hold, put it in code too (a script with its test, a hook, or the gate),"
        " since a skill's prose only makes it likely."
    ) in body, skill


def test_no_skill_names_the_evals() -> None:
    naming = [
        str(path.relative_to(ROOT))
        for path in sorted((ROOT / "skills").rglob("*.md"))
        for word in ("the evals", "`evals", "evals.yml", "evals/")
        if word in path.read_text(encoding="utf-8")
    ]
    assert naming == []
