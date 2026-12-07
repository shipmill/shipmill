"""#2334: a pull request the session's own agents opened or pushed to carries its session's trailer,
so `review record` refuses that session's review (D-132); the skills leave it for another session's
review instead of dispatching reviewers whose verdicts can't count"""

from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parents[1] / "skills"
ISSUE_TRIAGE = SKILLS / "github-issue-triage" / "SKILL.md"
PR_TRIAGE = SKILLS / "github-pr-triage" / "SKILL.md"
LANDING = SKILLS / "github-pr-triage" / "references" / "landing.md"
REVIEWER = SKILLS / "github-pr-triage" / "references" / "reviewer-brief.md"
RULE = "a pull request this session's agents opened or pushed to is left for another session's review"
STATUS = "`shipmill gh pr comment <n> --status --body-file <file>`"


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def section(text: str, start: str, end: str) -> str:
    return text[text.index(start) : text.index(end, text.index(start))]


@pytest.mark.parametrize(
    ("path", "start", "end"),
    [
        (ISSUE_TRIAGE, "### 6. Land", "### 7. Close the loop"),
        (PR_TRIAGE, "## Inputs", "## Hard rules"),
        (LANDING, "## Recording the review", "## Merge style"),
        (REVIEWER, "# Reviewer brief", "## Open PR"),
    ],
)
def test_each_place_that_picks_the_prs_to_review_leaves_the_sessions_own_to_another(
    path: Path, start: str, end: str
) -> None:
    part = section(folded(path), start, end)
    assert RULE in part.lower()
    assert "the gate's next PRS_OPEN hand" in part
    assert "D-132" in part


@pytest.mark.parametrize(
    ("path", "start", "end"),
    [(ISSUE_TRIAGE, "### 6. Land", "### 7. Close the loop"), (PR_TRIAGE, "## Inputs", "## Hard rules")],
)
def test_the_session_dispatches_no_reviewer_and_ends_with_the_status_comment(path: Path, start: str, end: str) -> None:
    part = section(folded(path), start, end)
    assert "dispatches no reviewer for it" in part
    assert f"ends its pass with each such pull request's status comment ({STATUS})" in part


def test_merge_when_green_still_hands_over_the_prs_other_sessions_opened() -> None:
    text = folded(ISSUE_TRIAGE)
    inputs = section(text, "## Inputs", "## Hard rules")
    assert '"merge when green" / "land": also hand the PRs to github-pr-triage' in inputs
    step6 = section(text, "### 6. Land", "### 7. Close the loop")
    assert "the pull requests other sessions opened are handed over as before" in step6
