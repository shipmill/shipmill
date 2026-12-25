"""S-171-15: the merge gate's answers in v2, and the cases that changed: an answered ask beside a conflict
and one that says more of its spec's work (#3152), a spec's sections filled in since the answer (#2967),
and a stacked spec whose decision its base landed (#3143)"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from shipmill.ops.spec_approval import asks_approval

from .test_answer_per_ask import APPROVAL, APPROVAL_ASK, DRAFT, differs, judged, same_asked, spec_moved
from .test_pr_gate import (
    APPROVED_SPEC,
    BOT,
    SPEC,
    asked,
    at,
    comment,
    directed,
    headed,
    protected,
    relayed,
    thread,
)
from .test_specs import ANSWERED, DECISIONS, SPEC_PATH, answered_repo, commit, git, same

__all__ = ["directed"]

NOT_ACCEPTED = "; its work is not accepted: #3 was filed by app[bot], a bot"
ACCEPTED = ", and its work is accepted: #3 is an accepted opportunity"


# #3152: an answered ask is no ask, whatever else holds the pull request


@pytest.mark.parametrize(("mergeable", "code"), [("MERGEABLE", 0), ("CONFLICTING", 4)])
def test_s171_15_an_answered_ask_is_not_asked_beside_a_conflict(
    tmp_path: Path, directed: Path, mergeable: str, code: int
) -> None:
    data = {**headed(files=("src/land.py",)), "mergeable": mergeable}
    proc = protected(tmp_path, directed, data, thread(asked(), comment("1", at(12))))
    assert (proc.returncode, "needs-decision" in proc.stdout) == (code, False), proc.stdout + proc.stderr


def test_s171_15_an_open_ask_is_still_asked_beside_a_conflict(tmp_path: Path, directed: Path) -> None:
    data = {**headed(files=("src/land.py",)), "mergeable": "CONFLICTING"}
    proc = protected(tmp_path, directed, data, thread(asked()))
    assert (proc.returncode, "needs-decision" in proc.stdout) == (4, True), proc.stdout + proc.stderr


@pytest.mark.parametrize("work", [NOT_ACCEPTED, ACCEPTED])
def test_s171_15_a_spec_approval_lifts_whatever_its_ask_says_of_the_work(tmp_path: Path, work: str) -> None:
    repo, answered, head = spec_moved(tmp_path, DRAFT, APPROVED_SPEC, APPROVED_SPEC)
    ask = {**APPROVAL, "reason": APPROVAL["reason"] + work}
    assert judged(tmp_path, repo, answered, head, [ask], "scope") == (0, [same_asked(answered)])


@pytest.mark.parametrize("work", ["", NOT_ACCEPTED, ACCEPTED])
def test_s171_15_an_ask_joined_to_a_spec_approval_is_not_lifted_with_it(tmp_path: Path, work: str) -> None:
    """classify joins a zone's reasons in one line: the answer approved the spec alone"""
    repo, answered, head = spec_moved(tmp_path, DRAFT, APPROVED_SPEC, APPROVED_SPEC)
    joined = f"{work}; docs/specs/007-other.md's status line becomes approved"
    ask = {**APPROVAL, "reason": APPROVAL["reason"] + joined}
    assert judged(tmp_path, repo, answered, head, [ask], "scope") == (5, [APPROVAL_ASK + joined, differs(answered)])


def test_s171_15_an_approval_ask_names_its_own_spec() -> None:
    assert asks_approval(f"{SPEC}'s status line becomes approved{NOT_ACCEPTED}", SPEC)
    assert not asks_approval(f"{SPEC}'s status line becomes approved{NOT_ACCEPTED}", "docs/specs/007-other.md")
    assert not asks_approval(f"{SPEC} is a draft spec", SPEC)


# S-171-46: the gate asks the one rule whether an issue's question is answered


@pytest.mark.parametrize(
    ("answer", "waits"),
    [
        pytest.param(relayed(option=1), False, id="counted"),
        pytest.param(relayed(option=1, refused="format"), True, id="refused"),
    ],
)
def test_s171_15_an_issue_waits_while_its_relay_is_not_counted(
    tmp_path: Path, answer: dict[str, Any], waits: bool
) -> None:
    """D-228: a relay its marker refuses is no answer, so the issue's question stays open"""
    from shipmill.ops.gate_answer import open_questions

    issue = {**thread(asked(), answer), "labels": {"nodes": [{"name": "needs-decision"}]}}
    assert open_questions({12: issue}, BOT, frozenset({"romamo"})) == (("#12 waits on its question",) if waits else ())


# #2967: the sections filled in after the approval


@pytest.mark.parametrize(
    "section", ["## Issues\n\n- o/r#12: S-001-1, S-001-2\n", "## Verification\n\n- S-001-1: ran\n"]
)
def test_s171_15_a_section_filled_in_after_the_approval_lands_on_the_answer(tmp_path: Path, section: str) -> None:
    text = ANSWERED.split("## Issues", 1)[0].rstrip() + "\n"
    root, answered = answered_repo(tmp_path, text)
    commit(root, {SPEC_PATH: f"{text}\n{section}"})
    assert same(root, answered).returncode == 0
    commit(root, {SPEC_PATH: f"{text}\n{section}".replace("- Undo", "- Redo")})
    out = same(root, answered)
    assert out.returncode == 1
    assert "## Out of scope" in out.stdout and section.split("\n")[0] not in out.stdout


FILLED = "\n## Issues\n\n- o/r#12: S-001-1, S-001-2\n\n## Verification\n\n- S-001-1: ran it, holds\n"
EXTRA = "\n## Extra\n\nIt also deletes\n\n- S-001-3: it deletes\n"


@pytest.mark.parametrize(
    ("before", "after", "said"),
    [
        pytest.param("holds\n", "holds\n\n### Later\n\nMore.\n", "### Later", id="a heading under Verification"),
        pytest.param("S-001-2\n", "S-001-2\n\n  # Later\n", "# Later", id="a heading of another level"),
        pytest.param("S-001-2\n", "S-001-2\n\nLater\n-----\n", "Issues: Later", id="an underlined heading"),
        pytest.param("holds\n", "holds\n\n## Later\n", "## Later", id="an empty section of its own"),
        pytest.param("## Verification", "## Results", "## Results", id="Verification renamed"),
        pytest.param("\n## Out of scope", f"{FILLED}\n## Out of scope", "## Issues", id="moved up the spec"),
        pytest.param("- o/r#12", "- S-001-3: tool run logs\n- o/r#12", "S-001-3", id="a criterion under Issues"),
        pytest.param("holds\n", "holds\n- S-001-3: tool run logs\n", "S-001-3", id="one under Verification"),
        pytest.param("holds\n", f"holds\n\n```shipmill x``` passes\n{EXTRA}", "## Extra", id="after inline code"),
        pytest.param("holds\n", f"holds\n\n    ```\n{EXTRA}", "## Extra", id="after a deep-indented mark"),
        pytest.param("holds\n", f"holds\n\n````\n```\n````\n{EXTRA}", "## Extra", id="after a longer fence"),
        pytest.param("holds\n", f"holds\n\n  ```\nx\n```\n{EXTRA}", "## Extra", id="after an indented fence"),
        pytest.param("holds\n", f"holds\n- y\n  ```\n{EXTRA}", "## Extra", id="after a list item's fence"),
        pytest.param(
            "holds\n",
            "holds\n\n```\n## Acceptance criteria\n\n- S-001-3: new\n```\n\n- S-001-3: new\n",
            "## Acceptance criteria",
            id="a criterion vouched for by a quoted one",
        ),
        pytest.param("writes nothing", "writes a log", "S-001-2", id="a criterion changed"),
    ],
)
def test_s171_15_a_heading_or_a_criterion_beside_the_filled_sections_asks_again(
    tmp_path: Path, before: str, after: str, said: str
) -> None:
    """D-233 leaves out what those two sections hold, never a heading or a criterion's line"""
    text = ANSWERED.split("## Issues", 1)[0].rstrip() + "\n"
    root, answered = answered_repo(tmp_path, text)
    commit(root, {SPEC_PATH: text + FILLED})
    assert same(root, answered).returncode == 0
    changed = (text + FILLED).replace(before, after)
    if before.startswith("\n## Out"):
        changed = changed.removesuffix(FILLED)
    commit(root, {SPEC_PATH: changed})
    out = same(root, answered)
    assert out.returncode == 1, out.stdout + out.stderr
    assert said in out.stdout


MISREAD = "\n```shipmill x``` passes\n"  # inline code, which a loose reader takes for a fence
NO_SCOPE = "\n## Out of scope\n\n- Undo\n"


@pytest.mark.parametrize(
    ("approved", "later"),
    [
        pytest.param(
            lambda t: t.replace(NO_SCOPE, ""),
            lambda t: f"{t}{MISREAD}\n## Out of scope\n\nIt also deletes\n",
            id="a template section the spec lacked",
        ),
        pytest.param(
            lambda t: t.replace("- D-2: New\n", "").replace("as D-2 says", "as said"),
            lambda t: f"{t}{MISREAD}\n## Decisions relied on\n\n- D-9: More\n",
            id="a second Decisions relied on",
        ),
        pytest.param(
            lambda t: f"{t}{MISREAD}\n## Notes\n\nIt reads files\n",
            lambda t: t.replace("It reads files", "It deletes files"),
            id="the text of a section after them",
        ),
        pytest.param(
            lambda t: t.replace(NO_SCOPE, f"\n````\n```\n## Issues\nIt reads files\n```\n````\n{NO_SCOPE}"),
            lambda t: t.replace("It reads files", "It deletes files"),
            id="the text under a quoted Issues",
        ),
    ],
)
def test_s171_15_text_a_misread_fence_puts_under_the_filled_sections_asks_again(
    tmp_path: Path, approved: Callable[[str], str], later: Callable[[str], str]
) -> None:
    before = ANSWERED.split("## Issues", 1)[0].rstrip() + "\n" + FILLED
    text = approved(before)
    root, answered = answered_repo(tmp_path, text)
    assert later(text) != text
    commit(root, {SPEC_PATH: later(text)})
    out = same(root, answered)
    assert out.returncode == 1, out.stdout + out.stderr


# #3143: a spec stacked on another, whose decision the base lands


def entry(number: int, title: str, rule: str) -> str:
    return (
        f"\n## D-{number}: {title}\n\n- Decided: 2026-10-03, in o/r#3\n- Rule: {rule}\n- Why: w\n- Applies to: x\n"
        "- Enforced by: review\n"
    )


THEIRS = entry(3, "Theirs", "t")


def stacked(tmp_path: Path, landed: str) -> tuple[Path, str]:
    """The answered head claims D-3, whose entry its stack's base brings; main then takes D-3 for another
    and lands ``landed`` as D-4, and the spec is rebuilt on it naming D-4, which it claims no more"""
    text = ANSWERED.replace("as D-2 says", "as D-3 says").replace("- D-2: New", "- D-2: New\n- D-3: Ours")
    root, answered = answered_repo(tmp_path, text, DECISIONS + entry(3, "Ours", "r"))
    git(root, "switch", "-q", "main")
    commit(root, {"docs/decisions.md": DECISIONS + THEIRS + landed})
    git(root, "switch", "-q", "-c", "rebuilt")
    commit(root, {SPEC_PATH: text.replace("D-3", "D-4")})
    return root, answered


def test_s171_15_a_decision_the_base_landed_reads_as_the_one_the_spec_claimed(tmp_path: Path) -> None:
    root, answered = stacked(tmp_path, entry(4, "Ours", "r"))
    out = same(root, answered)
    assert out.returncode == 0, out.stdout + out.stderr


@pytest.mark.parametrize(
    "landed",
    [
        pytest.param(entry(4, "Ours", "another rule"), id="other words"),
        pytest.param(entry(4, "Another", "r"), id="another title"),
        pytest.param(entry(4, "Ours", "r").replace("- Why: w", "- Why: other"), id="another reason"),
        pytest.param(entry(4, "Ours", "r").replace("- Applies to: x", "- Applies to: y"), id="another scope"),
        pytest.param(entry(4, "Ours", "r") + "- Refines: D-1\n", id="another field"),
    ],
)
def test_s171_15_a_decision_landed_with_other_words_asks_again(tmp_path: Path, landed: str) -> None:
    root, answered = stacked(tmp_path, landed)
    out = same(root, answered)
    assert out.returncode == 1
    assert "D-4" in out.stdout
