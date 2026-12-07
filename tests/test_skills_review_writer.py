"""Spec 118 in the skills (#2193): commits name their session, review records name their writer,
and a session that pushed a commit to a pull request leaves its review record to another"""

from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parents[1] / "skills"
RESOLVE = SKILLS / "github-issue-resolve" / "SKILL.md"
BRIEF = SKILLS / "github-issue-triage" / "references" / "implementer-brief.md"
LANDING = SKILLS / "github-pr-triage" / "SKILL.md"
RECORDING = SKILLS / "github-pr-triage" / "references" / "landing.md"
REVIEWER = SKILLS / "github-pr-triage" / "references" / "reviewer-brief.md"
TRAILER = '--trailer "Shipmill-Session: <session id>"'


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def section(text: str, start: str, end: str) -> str:
    return text[text.index(start) : text.index(end, text.index(start))]


@pytest.mark.parametrize("path", [RESOLVE, BRIEF, LANDING, RECORDING, REVIEWER])
def test_s118_17_each_skill_file_names_the_commit_trailer(path: Path) -> None:
    text = folded(path)
    assert TRAILER in text
    assert "the id the delivery hook's refusal names" in text or "the one the delivery hook's refusal names" in text


def test_s118_17_resolve_and_the_implementer_commit_with_the_trailer() -> None:
    phase6 = section(folded(RESOLVE), "## Phase 6:", "## Phase 7:")
    assert f"1. Commit only the relevant paths, with `{TRAILER}`" in phase6
    assert "the session that pushed a commit to a pull request leaves its review record to another session" in phase6
    brief = folded(BRIEF)
    assert f'(`git commit -m "..." {TRAILER} -- <paths>`)' in brief
    assert "a session that pushed a commit to a pull request leaves its review record to another session" in brief


@pytest.mark.parametrize("path", [LANDING, RECORDING, REVIEWER])
def test_s118_17_the_landing_skill_records_with_writer_and_leaves_its_own_pushes_to_another(path: Path) -> None:
    text = folded(path)
    assert "review record" in text and "--writer <session id>" in text
    assert any(
        rule in text
        for rule in (
            "a session that pushed a commit to the PR leaves its review record to another session",
            "A session that pushed a commit to the PR, a reviewer's fix included, records no review of it",
            "a session that pushed a commit leaves the record to another",
        )
    )


def test_s118_17_landing_md_shows_the_writer_on_both_verdicts_and_the_small_fix() -> None:
    recording = section(folded(RECORDING), "## Recording the review", "It posts a COMMENT review")
    assert "--verdict merge|refuse --writer <session id> --body-file <report>" in recording
    assert "--verdict refuse --writer <session id> --findings confirmed=N,rejected=N,minor=N --body-file" in recording
    assert "a MERGE AFTER SMALL FIX is recorded by the next session's review of the fixed head" in recording
    assert "a trusted person's approval of the head still lands it" in recording
    reviewer = folded(REVIEWER)
    assert "A fix you commit makes your session one that pushed to the PR, so another session records its review" in (
        reviewer
    )
