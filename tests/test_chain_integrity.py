"""Spec 041, #714: a strict Depends on line, and MALFORMED_DEPENDS for one outside it"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from . import threads, verdicts
from .test_chains import Forge, link
from .test_triage_human import run_script
from .test_triage_state import MAINTAINER, first_page, forward, open_issue

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
REPO = ("acme", "home")
TRIAGED = {
    "body": verdicts.verdict("implement", ", a build issue of S-041"),
    "createdAt": "2026-09-01T10:00:00Z",
    "author": {"__typename": "Bot", "login": "shipmill-gate"},  # D-62: the App writes it, run_script's --bot-login
    "authorAssociation": "NONE",
}
FENCE = "`" * 3
# The three lines of #680, each read on main as a hold on every reference in it
PROSE_LINES = [
    "Depends on: D1 for the type names (decisions D1–D5: acme/home#32)",
    "Depends on: acme/api#129 deployed; D1 (decisions D1–D5: acme/home#32)",
    "Depends on: the classifier deployed and decision D4 on #32",
]


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    spec = importlib.util.spec_from_file_location("triage_state_chain_integrity", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def triaged(body: str, number: int = 7) -> dict[str, Any]:
    item = open_issue(number, [TRIAGED])
    item["body"] = body
    item["blockedBy"] = forward([])
    item["subIssues"] = forward([])
    return item


def refs(ts: ModuleType, body: str) -> list[tuple[str, str, int]]:
    found: list[tuple[str, str, int]] = ts.dependency_refs({"body": body}, REPO)
    return found


def classify(ts: ModuleType, item: dict[str, Any], states: dict[tuple[str, str, int], str]) -> tuple[str, str]:
    verdict: tuple[str, str] = ts.classify_open(item, "Triage:", "postponed", states, None, REPO)
    return verdict


def test_s041_1_a_strict_line_holds_on_every_reference(ts: ModuleType) -> None:
    three = [("acme", "api", 3), ("acme", "home", 1), ("acme", "home", 2)]
    assert refs(ts, "Depends on #1, #2 and acme/api#3\n") == three
    assert refs(ts, "Depends on: #1 #2") == [("acme", "home", 1), ("acme", "home", 2)]
    assert refs(ts, "- depends on #1, and #2") == [("acme", "home", 1), ("acme", "home", 2)]
    urls = "Depends on https://github.com/o/r/issues/5 and https://github.com/o/r/pull/6"
    assert refs(ts, urls) == [("o", "r", 5), ("o", "r", 6)]
    placeholders = {"body": "Depends on #{B1}, acme/api#{B2} and #4\n"}
    assert ts.unfilled_dependencies(placeholders) == ["B1", "B2"]
    for body in ("Depends on #1, #2 and acme/api#3", "Depends on: #1 #2", urls, placeholders["body"]):
        assert ts.malformed_dependencies({"body": body}) == []


def test_s041_2_a_note_after_the_references_holds_nothing(ts: ModuleType) -> None:
    assert refs(ts, "Depends on acme/api#129 (deployed)") == [("acme", "api", 129)]
    assert refs(ts, "Depends on #5 (decided in #9)") == [("acme", "home", 5)]
    assert refs(ts, "Depends on #5; see #9 for the decision") == [("acme", "home", 5)]
    assert refs(ts, "Depends on #5, #6 — #9 holds the decision") == [("acme", "home", 5), ("acme", "home", 6)]
    for body in ("Depends on acme/api#129 (deployed)", "Depends on #5; see #9", "Depends on #5 — see #9"):
        assert ts.malformed_dependencies({"body": body}) == []
    # A placeholder in a note is no dependency either
    assert ts.unfilled_dependencies({"body": "Depends on #5 (split names it #{B1})"}) == []


@pytest.mark.parametrize("line", PROSE_LINES)
def test_s160_23_a_line_of_680_is_prose_and_reads_no_malformed_depends(ts: ModuleType, line: str) -> None:
    # spec 160 (#2960) retires S-041-3's read: a person's Depends on line is prose, a reading
    # records what it holds, so no line reads MALFORMED_DEPENDS; the parser stays for part 3e-3
    body = f"Build the reader.\n\n{line}\n"
    assert classify(ts, triaged(body), {}) == ("NEEDS_PR", "")
    assert ("acme", "home", 32) in refs(ts, body)


def test_s160_23_the_script_reads_a_line_of_680_as_prose(tmp_path: Path) -> None:
    item = triaged(f"Build the reader.\n\n{PROSE_LINES[1]}\n")
    proc = run_script(tmp_path, first_page([item]))
    assert proc.returncode == 1, proc.stderr  # NEEDS_PR
    assert [json.loads(line)["state"] for line in proc.stdout.splitlines()] == ["NEEDS_PR"]


def test_s041_4_prose_and_fenced_lines_hold_nothing(ts: ModuleType) -> None:
    prose = "Depends on the parser landing first\n"
    assert refs(ts, prose) == [] and ts.malformed_dependencies({"body": prose}) == []
    assert classify(ts, triaged(prose), {})[0] == "NEEDS_PR"
    for fence in (FENCE, "~~~"):
        body = f"An example:\n\n{fence}md\nDepends on #7\nDepends on: the classifier and #32\n{fence}\n"
        assert refs(ts, body) == []
        assert ts.malformed_dependencies({"body": body}) == []
        assert ts.unfilled_dependencies({"body": f"{fence}\nDepends on #{{B1}}\n{fence}\n"}) == []
        assert classify(ts, triaged(body), {})[0] == "NEEDS_PR"
    # A line after the fence closes is read again, and its number counts the fenced lines
    after = f"{FENCE}\nDepends on #7\n{FENCE}\nDepends on #8 deployed\n"
    assert refs(ts, after) == [("acme", "home", 8)]
    assert ts.malformed_dependencies({"body": after}) == ["line 4: Depends on #8 deployed"]


def test_s160_23_unfilled_and_malformed_lines_never_come_before_the_holds(ts: ModuleType) -> None:
    # spec 160 (#2960) retires S-041-5's order: the lines hold nothing, the holds read as usual
    wait = threads.waits_on("acme/home#3", "it lands first", repo="acme/home")
    on_hold = {"body": wait, "createdAt": "2026-09-02T10:00:00Z", **MAINTAINER}
    for hold, usual in (("CLOSED_UNMERGED", "SPEC_REFUSED"), ("OPEN", "BLOCKED"), ("CLOSED", "UNBLOCKED")):
        states = {("acme", "home", 3): hold}
        for body in ("Depends on #{B1}\nDepends on #3 deployed\n", "Depends on #3 deployed\n"):
            item = triaged(body)
            item["comments"]["nodes"].append(on_hold)
            assert classify(ts, item, states)[0] == usual, body


def test_s041_1_a_run_of_blanks_reads_in_linear_time() -> None:
    # The strict shape backtracked exponentially on a run of blanks before a character
    # outside it: 24 spaces took 3 s, so one such body stalled every gate tick. A child
    # process with a timeout fails here instead of hanging the suite
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); import triage_state as t; "
        "print(t.malformed_dependencies({'body': 'Depends on #1' + ' ' * 200 + 'x'}), "
        "t.dependency_refs({'body': 'Depends on #1,' + ' \\t' * 200 + '#2 x'}, ('o', 'r')))"
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-c", code, str(SCRIPT.parent)], capture_output=True, text=True, timeout=30, check=True
    )
    assert proc.stdout.strip() == f"['line 1: Depends on #1{' ' * 200}x'] [('o', 'r', 1), ('o', 'r', 2)]"


@pytest.fixture(scope="module")
def ch() -> ModuleType:
    scripts = SCRIPT.parent
    sys.path.insert(0, str(scripts))  # chains imports triage_state, as when run from its folder
    try:
        spec = importlib.util.spec_from_file_location("chains_integrity", scripts / "chains.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(scripts))
    return module


def test_s041_6_s160_23_a_relation_in_place_is_already_linked_whatever_the_lines_say(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    # S-160-23: no Depends on line is written or read; the relation is the link
    forge = Forge(ch)
    a = forge.add("o/r#7", "Depends on #5 (see #4)\n")
    b = forge.add("o/r#4")
    forge.add("o/r#5")
    forge.blocked.add((a, b))
    assert link(ch, forge, "o/r#7", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == [] and forge.body("o/r#7") == "Depends on #5 (see #4)\n"
    assert capsys.readouterr().out.strip() == "already linked"

    # A strict line naming it: already linked, nothing written
    forge = Forge(ch)
    a = forge.add("o/r#7", "Depends on #5 and #4 (both deployed)\n")
    b = forge.add("o/r#4")
    forge.blocked.add((a, b))
    assert link(ch, forge, "o/r#7", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == []
    assert capsys.readouterr().out.strip() == "already linked"
