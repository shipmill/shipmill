"""#3470: implementer and reviewer reports name the problems found and not fixed, a "Found, not
done" section, and the coordinating sessions give each line one of three outcomes; text checks
over the skill files that say so"""

from shipmill.host.skills import skills_dir

ISSUE_TRIAGE = skills_dir() / "github-issue-triage"
PR_TRIAGE = skills_dir() / "github-pr-triage"
IMPLEMENTER = ISSUE_TRIAGE / "references" / "implementer-brief.md"
REVIEWER = PR_TRIAGE / "references" / "reviewer-brief.md"

SECTION = '"Found, not done" section'
LINE = "with its file and line, what is wrong, and `reproduced` or `read`; `none` when there is nothing"
OUTCOMES = (
    "a link to the open issue that already covers it, a new issue, "
    "or dropped with a one-line reason in the pass's report"
)
ASK_AGAIN = "A report without the section is asked for again (SendMessage to the same agent); no code refuses it"


def section(text: str, heading: str) -> str:
    """The text under a `## ` heading, up to the next one"""
    start = text.index(f"\n## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def final_report(text: str) -> str:
    """The line of a brief's template that asks for its final report"""
    [line] = [line for line in text.splitlines() if "Final report" in line]
    return line


def test_the_implementer_briefs_final_report_asks_for_found_not_done() -> None:
    line = final_report(IMPLEMENTER.read_text(encoding="utf-8"))
    assert SECTION in line
    assert LINE in line
    assert "Never file an issue for one" in line


def test_the_reviewers_open_pr_briefs_final_report_asks_for_found_not_done() -> None:
    text = REVIEWER.read_text(encoding="utf-8")
    line = final_report(text[: text.index("\n## Post-merge review\n")])
    assert SECTION in line
    assert LINE in line
    assert "An `F-n` is about what the PR changes" in line
    assert "Never file an issue for one" in line


def test_the_post_merge_review_briefs_final_report_asks_for_found_not_done() -> None:
    line = final_report(section(REVIEWER.read_text(encoding="utf-8"), "Post-merge review"))
    assert SECTION in line
    assert LINE in line


def test_issue_triage_gives_each_line_one_of_three_outcomes() -> None:
    [line] = [
        line
        for line in (ISSUE_TRIAGE / "SKILL.md").read_text(encoding="utf-8").splitlines()
        if "Found, not done" in line
    ]
    assert OUTCOMES in line
    assert ASK_AGAIN in line


def test_pr_triage_gives_each_line_one_of_three_outcomes() -> None:
    [line] = [
        line for line in (PR_TRIAGE / "SKILL.md").read_text(encoding="utf-8").splitlines() if "Found, not done" in line
    ]
    assert OUTCOMES in line
    assert ASK_AGAIN in line
