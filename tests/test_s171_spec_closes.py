"""#3318, S-053-15: a pull request that adds a spec closes no open issue but the one its spec was written
for, end to end through the merge gate"""

from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items.closing import closing_words

from .test_pr_gate import BOT, CHECKED, MAIN_READY, SPEC_BODY, run_gate, spec_pr, thread

REFUSED = MAIN_READY.replace("READY", "REFUSED")
OPEN: dict[int, dict[str, Any]] = {12: thread(), 13: thread(), 14: {**thread(), "state": "CLOSED"}, 15: CHECKED}


def line(where: str, words: str, instead: str = "write #13 there with no close, fix or resolve word before it") -> str:
    return (
        f"  refused: {where} closes #13 by {words}, and this spec pull request may close only the issue its spec "
        f"was written for, #12: {instead}\n"
    )


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        pytest.param({"title": "Spec 053, closes #13"}, line("the title", "`closes #13`"), id="title"),
        pytest.param({"commits": ("Spec\n\nthen close\n#13",)}, line("commit abc1234", "`close #13`"), id="commit"),
        pytest.param(
            {"body": f"{SPEC_BODY}\n\nThe last step will close #13 as completed."},
            line("the body", "`close #13`"),
            id="body",
        ),
    ],
)
def test_s053_15_a_spec_pull_request_closing_another_open_issue_is_refused(
    tmp_path: Path, fields: dict[str, Any], said: str
) -> None:
    proc = run_gate(tmp_path, None, {7: spec_pr(**{"login": "amy", **fields})}, "--bot-login", BOT, issues=OPEN)
    assert (proc.returncode, proc.stdout) == (6, REFUSED + said), proc.stderr


def test_s053_15_a_link_made_by_hand_is_named_as_one(tmp_path: Path) -> None:
    linked = {"nodes": [{"number": 13, "repository": {"nameWithOwner": "demo/app"}}]}
    threads = {7: {**thread(), "closingIssuesReferences": linked}}
    proc = run_gate(tmp_path, None, {7: spec_pr(login="amy")}, "--bot-login", BOT, issues=OPEN, threads=threads)
    said = line("the body", "a link made by hand", "remove that link in the pull request's Development section")
    assert (proc.returncode, proc.stdout) == (6, REFUSED + said), proc.stderr


@pytest.mark.parametrize(
    "commit", ["Spec\n\nFixes #12", "Spec\n\nFixes #14", "Spec\n\nFixes other/repo#13", "Spec for #12, see #13"]
)
def test_s053_15_its_own_a_closed_or_another_repos_issue_is_ready(tmp_path: Path, commit: str) -> None:
    proc = run_gate(tmp_path, None, {7: spec_pr(login="amy", commits=(commit,))}, "--bot-login", BOT, issues=OPEN)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr


def test_s053_15_a_pull_request_that_adds_no_spec_closes_as_before(tmp_path: Path) -> None:
    edits = spec_pr(login="amy", commits=("Edit the spec\n\nFixes #13",), added=())
    proc = run_gate(tmp_path, None, {7: edits}, "--bot-login", BOT, issues=OPEN)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr


def test_s053_15_an_issue_with_a_check_keeps_its_own_refusal(tmp_path: Path) -> None:
    asked = spec_pr(login="amy", commits=("Spec\n\nFixes #15",))
    proc = run_gate(tmp_path, None, {7: asked}, issues=OPEN)
    assert proc.returncode == 6 and "an open issue with a ## Check" in proc.stdout
    assert "may close only" not in proc.stdout


def test_s053_15_the_words_are_given_as_written() -> None:
    text = "See #13. Resolves: https://github.com/demo/app/issues/13, fixes other/repo#14"
    assert closing_words(text, "demo/app", 13) == "Resolves: https://github.com/demo/app/issues/13"
    assert closing_words(text, "demo/app", 14) is None
