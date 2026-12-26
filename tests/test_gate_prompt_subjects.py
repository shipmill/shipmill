"""#3447: a gate session's prompt names every subject of each item it hands, cut or whole, from
the digits the gate parsed (spec 046), so a session handed a whole PRS_OPEN or tier 6 ISSUES
row knows which pull requests or issues are its own; CUT_LINE stays a cut item's alone"""

import datetime as dt

from shipmill.domain.gate.session_prompt import CUT_LINE
from shipmill.domain.gate.watch_row import WatchRow as Finding

from .prompt_text import prompt

NOW = dt.datetime(2026, 12, 24, 12, 0, tzinfo=dt.UTC)
REPO = "owner/repo"
SHA = "a" * 40
TEMPLATE = "/shipmill:github-issue-triage {repo} triage the new issues"
PRS = Finding("PRS_OPEN", REPO, "#3 #4", False, ((3, SHA), (4, SHA)), "land")
UNBLOCKED = Finding("ISSUES", REPO, "UNBLOCKED #3324", True, (), "triage")


def test_a_whole_prs_open_item_names_both_its_pull_requests() -> None:
    text = prompt(TEMPLATE, REPO, [PRS], NOW)
    assert f"\n- PRS_OPEN {REPO}: #3 #4 (tier 3)\n" in text
    assert CUT_LINE not in text


def test_a_whole_tier_6_issues_item_names_its_issue() -> None:
    text = prompt(TEMPLATE, REPO, [UNBLOCKED], NOW)
    assert f"\n- ISSUES UNBLOCKED {REPO}: #3324 (tier 6)\n" in text
    assert CUT_LINE not in text


def test_a_cut_item_names_its_cut_and_another_finding_its_own_subjects() -> None:
    cut = Finding("ISSUES", REPO, "VERIFY_DUE #900", True, (), "triage")
    text = prompt(TEMPLATE, REPO, [PRS, cut], NOW, subjects=(900,))
    assert f"\n- PRS_OPEN {REPO}: #3 #4 (tier 3)\n" in text
    assert f"\n- ISSUES VERIFY_DUE {REPO}: #900 (tier 6)\n" in text
    assert CUT_LINE in text


def test_a_finding_without_subjects_names_nothing() -> None:
    incident = Finding("INCIDENT_OPEN", "#42", "open 2h, no PR links it", True)
    text = prompt(TEMPLATE, REPO, [incident], NOW)
    assert "\n- INCIDENT_OPEN #42 (tier 1)\n" in text
