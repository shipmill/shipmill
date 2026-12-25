"""Spec 154's pr_gate.py part: `pr_gate.py --json` gives each condition that keeps a pull request
from READY its code, rule, fix, and whose step it is, beside the lines the gate prints without
--json, which stay byte for byte as they were; `shipmill gh pr merge` reads that object (S-154-4
to S-154-12). End to end through pr_gate.py with test_pr_gate.py's stand-in gh"""

import json
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from shipmill import UVX
from shipmill.domain.gate.merge_verdict import Check, Gate
from shipmill.operations import Code, Next
from shipmill.ops.gate_lines import lines, refusals
from shipmill.ops.gate_review import NO_WRITER
from shipmill.ops.gate_specs import CHANGES_APPROVED

from . import gate_command as gate
from . import reviews, verdicts
from .conftest import Repo
from .test_allowed_files import allowing
from .test_allowed_files import verdict as files_verdict
from .test_app_gh_merge import FakeGate
from .test_coded_gh_refusals import refused as merge_refused
from .test_pr_gate import (
    AGENTS,
    AUTHORED,
    BASE_SHA,
    BOT,
    CLOSED,
    CLOSING,
    DEPLOYS,
    DIRECTION,
    DIRECTION_ZONE,
    HEAD_SHA,
    ISSUES,
    LATER,
    OLD_SHA,
    ON_LATEST,
    PROTECTED_ZONE,
    RED_BASE,
    REVERT_BODY,
    REVIEW,
    SPACED,
    VETO,
    WINDOW_CONFIG,
    WRITER,
    asked,
    at,
    base_run,
    checkout,
    classify_as,
    comment,
    decided_by_app,
    fork_pr,
    gate_in_process,
    headed,
    held,
    in_process,
    incident_base,
    labelled,
    listed,
    park_as,
    part_of,
    pr,
    question,
    read_part,
    recorded,
    relayed,
    revert_base,
    review,
    run_gate,
    spec_pr,
    thread,
    unchecked_pr,
    window_as,
)
from .test_serves_matches_verdict import plan, triaged

ROOT = Path(__file__).resolve().parents[1]
Run = Callable[..., subprocess.CompletedProcess[str]]  # the gate with the scenario's words, and more after them


def person_pr(files: tuple[str, ...] = ("src/app.py",)) -> dict[str, Any]:
    """A person's green pull request changing files: no plan, and no review record needed"""
    return pr(body="Fixes #7", login="amy", files=files)


def person(**fields: Any) -> dict[str, Any]:
    """person_pr's, its gh pr view fields replaced by fields"""
    return {**person_pr(), **fields}


def unread_comment(body: str, id: int = 31) -> dict[str, Any]:
    """A maintainer's comment as the thread's read gives it, its databaseId a reading binds to"""
    return {**comment(body, at(12)), "databaseId": id, "lastEditedAt": None}


def legacy_comment(id: int = 30) -> dict[str, Any]:
    """A comment of the App's written before spec 160 (D-199): the agent marker with no visible line"""
    body = "Triage: **implement**. Serves: G-1.\n\n<!-- shipmill:agent -->"
    return {**comment(body, at(11), login="shipmill-demo", association="NONE", bot=True), "databaseId": id}


def directed(tmp_path: Path) -> Path:
    return checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW})


def with_agents(tmp_path: Path) -> Path:
    return checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, ".github/shipmill.toml": AGENTS})


def gate_on(tmp_path: Path, work: Path | None, prs: dict[int, dict[str, Any]], *words: str, **kw: Any) -> Run:
    def run(*more: str) -> subprocess.CompletedProcess[str]:
        return run_gate(tmp_path, work, prs, *words, *more, **kw)

    return run


def answered(tmp_path: Path, data: dict[str, Any], *comments: dict[str, Any]) -> Run:
    """An agent's pull request changing the protected src/land.py, its thread holding comments,
    reviewed, romamo the admin, as test_pr_gate's protected() runs it"""
    work = directed(tmp_path)
    reviews = {7: [review(commit=data["headRefOid"])]}
    threads = {7: thread(*comments)}
    permissions = {"romamo": "admin"}
    return gate_on(
        tmp_path, work, {7: data}, "--bot-login", BOT, threads=threads, reviews=reviews, permissions=permissions
    )


def files_gate(tmp_path: Path, issue: dict[str, Any], files: tuple[str, ...] = ("src/a.py",)) -> Run:
    """The App's pull request closing #12, changing files, #12's thread as given (spec 085)"""
    return gate_on(tmp_path, None, {7: pr(body="Fixes #12", files=files)}, "--bot-login", BOT, issues={12: issue})


def reviewed(tmp_path: Path, records: list[dict[str, Any]], **fields: Any) -> Run:
    """The App's pull request with the review records given (spec 055, spec 118)"""
    return gate_on(tmp_path, None, {7: pr(**fields)}, "--bot-login", BOT, reviews={7: records})


REFUSE_ON_FINDINGS = review(
    reviews.body("refuse", (2, 0, 0), writer=None),
    HEAD_SHA,
    BOT,
    "COMMENTED",
    "NONE",
    "Bot",
)
ACCEPTED_ZONE = {"zone": "accepted-spec", "level": "notify", "reason": "docs/specs/054-release-digest.md is new"}


def zoned(tmp_path: Path, zone: dict[str, str], files: tuple[str, ...]) -> Run:
    classify_as(tmp_path, {7: [zone]})
    return gate_on(tmp_path, with_agents(tmp_path), {7: pr(files=files)}, "--bot-login", BOT)


# each condition's scenario, built in its own folder: the gate run on it, without --json, then with
SCENARIOS: dict[Code, Callable[[Path], Run]] = {
    Code.HEAD_CHECK_FAILED: lambda t: gate_on(
        t, None, {7: person(statusCheckRollup=[{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}])}
    ),
    Code.HEAD_CHECK_PENDING: lambda t: gate_on(
        t, None, {7: person(statusCheckRollup=[{"name": "test", "status": "IN_PROGRESS", "conclusion": None}])}
    ),
    Code.NO_CHECKS: lambda t: gate_on(t, None, {7: person(statusCheckRollup=[])}),
    Code.MERGEABILITY_PENDING: lambda t: gate_on(t, None, {7: person(mergeable="UNKNOWN")}),
    Code.PR_CLOSED: lambda t: gate_on(t, None, {7: person(state="CLOSED")}),
    Code.HEAD_CONFLICTS: lambda t: gate_on(t, None, {7: person(mergeable="CONFLICTING")}),
    Code.BASE_CHECK_FAILED: lambda t: gate_on(t, None, {7: person()}, base={"check_runs": [base_run("failure")]}),
    Code.BASE_CHECK_RERUNNING: lambda t: gate_on(
        t,
        None,
        {7: person()},
        base={"check_runs": [base_run("failure"), base_run(None, "in_progress", job=905, started=LATER)]},
    ),
    Code.PLAN_REFUSED: lambda t: gate_on(t, directed(t), {7: pr(body="none")}, "--bot-login", BOT),
    Code.SERVES_OTHER_GOAL: lambda t: gate_on(
        t,
        checkout(t, {"docs/product.md": DIRECTION}),
        {7: pr(body=plan("G-1"))},
        "--bot-login",
        BOT,
        issues={12: thread(triaged(verdicts.verdict("feature", serves=("G-3",))))},
    ),
    Code.CLOSES_PART_OF: lambda t: gate_on(
        t, None, {7: part_of(("Serve it\n\nFixes #12",))}, "--bot-login", BOT, issues=CLOSING, threads=read_part(12)
    ),
    Code.CLOSES_CHECKED_ISSUE: lambda t: gate_on(
        t, None, {7: part_of(("Serve it\n\n- Closes #13",), body="Serves it")}, issues=CLOSING
    ),
    Code.CLOSES_PULL_REQUEST: lambda t: gate_on(
        t, None, {7: person(body="Fixes #15")}, issues={15: {"__typename": "PullRequest", "state": "OPEN"}}
    ),
    Code.CLOSES_OTHER_ISSUE: lambda t: gate_on(
        t, None, {7: spec_pr(commits=("Add the spec\n\nThen close #13",))}, issues={12: thread(), 13: thread()}
    ),
    Code.DEPENDABOT_NUMBER: lambda t: gate_on(t, None, {7: person(title="Bump the lockfile for Dependabot #5")}),
    Code.SPEC_NO_ISSUE: lambda t: gate_on(t, None, {7: spec_pr(body="Fixes #7", login="amy")}, issues=ISSUES),
    Code.ZONE_NEVER: lambda t: zoned(t, DIRECTION_ZONE, ("docs/product.md",)),
    Code.ZONE_ASK: lambda t: zoned(t, PROTECTED_ZONE, ("src/land.py",)),
    Code.ACCEPTED_SPEC_UNDECIDED: lambda t: zoned(t, ACCEPTED_ZONE, ("src/app.py",)),
    Code.DIRECTION_EDIT: lambda t: gate_on(t, directed(t), {7: person_pr(("docs/product.md",))}),
    Code.PROTECTED_AREA: lambda t: gate_on(t, directed(t), {7: person_pr(("src/land.py",))}),
    Code.ISSUE_QUESTION_OPEN: lambda t: gate_on(
        t,
        None,
        {7: person(body="Fixes #12")},
        "--bot-login",
        BOT,
        issues={12: labelled(thread(asked(at(9)), created=at(7)), "needs-decision")},
    ),
    Code.ANSWER_DIFFERS: lambda t: answered(
        t,
        headed(commits=((OLD_SHA, at(10, 30)), (HEAD_SHA, at(11, 30))), files=("src/land.py",)),
        asked(head=OLD_SHA),
        comment("1", at(12)),
    ),
    Code.ANSWER_NOT_RECOMMENDED: lambda t: answered(t, headed(files=("src/land.py",)), asked(), comment("2", at(12))),
    Code.RELAY_UNCOUNTED: lambda t: answered(
        t, headed(files=("src/land.py",)), asked(), relayed(option=1, refused="format")
    ),
    Code.QUESTION_NO_HEAD: lambda t: answered(
        t,
        headed(files=("src/land.py",)),
        comment(question(None), at(11), "shipmill-demo", "NONE", True),
        comment("1", at(12)),
    ),
    Code.FILE_OUTSIDE: lambda t: files_gate(t, thread(files_verdict("src/a.py")), ("src/a.py", "src/b.py")),
    Code.ALLOWANCE_UNREADABLE: lambda t: files_gate(
        t, thread(allowing("Triage: **implement**.\n\n- Files: src/a.py\n\n<!-- shipmill:agent -->\n"))
    ),
    Code.ALLOWANCE_CUT_OFF: lambda t: files_gate(t, thread(comment("a note", at(9)), whole=False)),
    Code.ALLOWANCE_EDITED: lambda t: files_gate(t, thread({**files_verdict("src/a.py"), "lastEditedAt": at(11)})),
    Code.VETO_OPEN: lambda t: gate_on(
        t, None, {7: person(body="Fixes #12")}, "--bot-login", BOT, threads={7: thread(decided_by_app(), VETO)}
    ),
    Code.VETO_CUT_OFF: lambda t: gate_on(
        t,
        None,
        {7: person(body="Fixes #12")},
        "--bot-login",
        BOT,
        threads={7: thread(comment("an earlier note", at(11)), VETO, whole=False)},
    ),
    # S-160-13: a maintainer's comment no reading binds holds the pull request until triage reads it
    Code.UNREAD_TEXT: lambda t: gate_on(
        t, None, {7: person()}, "--bot-login", BOT, threads={7: thread(unread_comment("Wait for #12 first."))}
    ),
    # S-160-34 (D-199): a legacy text of shipmill's own, no newer review record, holds it until triage reads it
    Code.LEGACY_TEXT: lambda t: gate_on(
        t, None, {7: person()}, "--bot-login", BOT, threads={7: thread(legacy_comment())}
    ),
    Code.UNREVIEWED_HEAD: lambda t: reviewed(t, []),
    Code.REVIEW_REFUSES: lambda t: reviewed(t, [REFUSE_ON_FINDINGS]),
    Code.REVIEW_UNCONFIRMED: lambda t: reviewed(t, [recorded("refuse")]),
    Code.REVIEW_NO_WRITER: lambda t: reviewed(t, [recorded("merge", writer=None)]),
    Code.COMMITS_UNREAD: lambda t: reviewed(
        t, [recorded("merge")], commits=tuple(f"Change {i}\n\n{AUTHORED}" for i in range(250))
    ),
    Code.REVIEWER_PUSHED: lambda t: reviewed(
        t, [recorded("merge")], commits=(f"Change the app\n\n{AUTHORED}", f"Fix it\n\nShipmill-Session: {WRITER}")
    ),
    Code.COMMIT_WITHOUT_SESSION: lambda t: reviewed(
        t, [recorded("merge")], commits=(f"Change the app\n\n{AUTHORED}", "Fix it")
    ),
    Code.BEHIND_BASE: lambda t: gate_on(t, None, {7: person()}, behind={f"{BASE_SHA}...{HEAD_SHA}": 2}),
    Code.REVERT_HELD: lambda t: gate_on(
        t, revert_base(t, "propose"), {7: pr(body=REVERT_BODY)}, "--bot-login", BOT, base=RED_BASE
    ),
    Code.INCIDENT_HOLDS: lambda t: gate_on(
        t,
        incident_base(t),
        {7: pr()},
        "--bot-login",
        BOT,
        deployments=DEPLOYS,
        incidents={"incident": [ON_LATEST]},
    ),
    Code.WINDOW_CLOSED: lambda t: (
        window_as(t, CLOSED),
        gate_on(t, checkout(t, {".github/shipmill.toml": WINDOW_CONFIG}), {7: held()}),
    )[1],
    Code.WINDOW_SPACING: lambda t: (
        window_as(t, SPACED),
        gate_on(t, checkout(t, {".github/shipmill.toml": WINDOW_CONFIG}), {7: held()}),
    )[1],
    Code.FORK_FIRST: lambda t: gate_on(  # D-218, #3166: fork #5's approved PR lands first
        t, None, {7: pr(body="Fixes #7", login="amy")}, others={5: fork_pr()}, open_prs=[listed(5)]
    ),
    Code.DRAFT_OWN: lambda t: gate_on(t, None, {7: pr(draft=True)}, "--bot-login", BOT),
    Code.DRAFT_PERSON: lambda t: gate_on(t, None, {7: pr(draft=True, login="amy")}),
}

# what spec 154's table gives each code: its fix (WAIT, EDIT, or a command of the pull request) and next
WAIT = f"{UVX} script pr-gate 7 --wait"
EDIT = f"{UVX} gh pr edit 7 --body-file <file>"
FIXES = {
    Code.HEAD_CHECK_PENDING: WAIT,
    Code.MERGEABILITY_PENDING: WAIT,
    Code.BASE_CHECK_RERUNNING: WAIT,
    Code.PLAN_REFUSED: EDIT,
    Code.SERVES_OTHER_GOAL: EDIT,
    Code.SPEC_NO_ISSUE: f"{UVX} readings record 7 --of body --edited <time> spec_for=#<issue>",  # spec 160
    Code.FILE_OUTSIDE: (  # #3317
        f"{UVX} decision ask 7 --to <maintainer> --zone scope "
        "--question 'May this pull request change `src/b.py` too?' "
        "--option 'Yes: merge it with these files' --option 'No: take them out of it'"
    ),
    Code.BEHIND_BASE: f"{UVX} gh pr update-branch 7",
    Code.DRAFT_OWN: f"{UVX} gh pr ready 7",
}
YOURS = {Code.HEAD_CHECK_PENDING, Code.MERGEABILITY_PENDING, Code.BASE_CHECK_RERUNNING}
MAINTAINERS = {
    Code.PR_CLOSED,
    Code.APPROVED_SPEC_CHANGED,
    Code.ZONE_NEVER,
    Code.ZONE_ASK,
    Code.DIRECTION_EDIT,
    Code.PROTECTED_AREA,
    Code.ISSUE_QUESTION_OPEN,
    Code.FILE_OUTSIDE,
    Code.ALLOWANCE_UNREADABLE,
    Code.ALLOWANCE_CUT_OFF,
    Code.ALLOWANCE_EDITED,
    Code.VETO_CUT_OFF,
    Code.COMMITS_UNREAD,
    Code.COMMIT_WITHOUT_SESSION,
    Code.REVERT_HELD,
    Code.DRAFT_PERSON,
}
# spec 154's pr_gate.py codes and their rules, as its table gives them
TABLE = {
    Code.HEAD_CHECK_FAILED: "S-154-5",
    Code.HEAD_CHECK_PENDING: "S-154-5",
    Code.NO_CHECKS: "S-154-5",
    Code.MERGEABILITY_PENDING: "S-154-5",
    Code.PR_CLOSED: "S-154-5",
    Code.HEAD_CONFLICTS: "S-154-5",
    Code.BASE_CHECK_FAILED: "D-75",
    Code.BASE_CHECK_RERUNNING: "D-75",
    Code.PLAN_REFUSED: "S-024-7",
    Code.SERVES_OTHER_GOAL: "S-154-5",
    Code.CLOSES_PART_OF: "D-79",
    Code.CLOSES_CHECKED_ISSUE: "D-79",
    Code.CLOSES_PULL_REQUEST: "S-154-5",
    Code.CLOSES_OTHER_ISSUE: "S-053-15",
    Code.DEPENDABOT_NUMBER: "S-154-5",
    Code.SPEC_NO_ISSUE: "S-053-9",
    Code.APPROVED_SPEC_CHANGED: "D-81",
    Code.ZONE_NEVER: "D-48",
    Code.ZONE_ASK: "D-48",
    Code.DIRECTION_EDIT: "D-34",
    Code.PROTECTED_AREA: "D-34",
    Code.ISSUE_QUESTION_OPEN: "S-154-5",
    Code.ANSWER_DIFFERS: "S-055-5",
    Code.ANSWER_NOT_RECOMMENDED: "S-055-5",
    Code.RELAY_UNCOUNTED: "D-228",
    Code.QUESTION_NO_HEAD: "S-055-5",
    Code.ACCEPTED_SPEC_UNDECIDED: "S-067-8",
    Code.FILE_OUTSIDE: "S-085-4",
    Code.ALLOWANCE_UNREADABLE: "S-085-8",
    Code.ALLOWANCE_CUT_OFF: "S-085-8",
    Code.ALLOWANCE_EDITED: "D-106",
    Code.VETO_OPEN: "D-48",
    Code.VETO_CUT_OFF: "S-154-5",
    Code.UNREAD_TEXT: "S-160-13",
    Code.LEGACY_TEXT: "S-160-34",
    Code.UNREVIEWED_HEAD: "D-132",
    Code.REVIEW_REFUSES: "S-075-7",
    Code.REVIEW_UNCONFIRMED: "S-075-7",
    Code.REVIEW_NO_WRITER: "S-118-11",
    Code.COMMITS_UNREAD: "S-118-13",
    Code.REVIEWER_PUSHED: "S-118-9",
    Code.COMMIT_WITHOUT_SESSION: "S-118-12",
    Code.BEHIND_BASE: "D-119",
    Code.REVERT_HELD: "S-079-12",
    Code.INCIDENT_HOLDS: "S-154-5",
    Code.WINDOW_CLOSED: "S-056-4",
    Code.WINDOW_SPACING: "S-056-5",
    Code.FORK_FIRST: "D-219",
    Code.DRAFT_OWN: "D-67",
    Code.DRAFT_PERSON: "D-67",
}
# the conditions the verdict line names, and the kinds of the lines that refuse nothing
FROM_THE_VERDICT_LINE = (Code.PR_CLOSED, Code.HEAD_CONFLICTS, Code.MERGEABILITY_PENDING)
NO_REFUSAL = ("  base: repairs: ", "  parked: ", "  accepted: ", "  notify: ")
KIND = re.compile(r"  (failed|pending|no checks|base: red|base: pending|refused|spec|maintainer-only|needs-decision"
                  r"|files|decided|unread|unreviewed|behind|revert|incident|queued|draft): (.*)")  # fmt: skip


def blocks(stdout: str) -> list[list[str]]:
    """The prose's lines, by pull request: each verdict line and the lines under it"""
    found: list[list[str]] = []
    for line in stdout.splitlines():
        if line.startswith("  ") and found:
            found[-1].append(line)
        else:
            found.append([line])
    return found


def judged(go: Run, *words: str) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    """S-154-7: the gate without --json and with it, on the same reads: the object's exit is the run's,
    its lines the prose's byte for byte, and nothing goes to stderr; the prose run and the object"""
    prose = go(*words)
    coded = go(*words, "--json")
    found = json.loads(coded.stdout)
    assert coded.stderr == "", coded.stderr
    assert coded.returncode == prose.returncode == found["exit"], (prose.stdout, coded.stdout)
    assert found["ok"] is True and found["command"] == "script pr-gate"
    assert [entry["lines"] for entry in found["prs"]] == blocks(prose.stdout)
    for entry in found["prs"]:
        assert set(entry) == {"number", "verdict", "exit", "state", "mergeable", "base", "head", "refusals", "lines"}
        assert entry["lines"][0].startswith(f"#{entry['number']} {entry['verdict']} state={entry['state']} ")
        assert all(set(r) == {"code", "rule", "message", "fix", "next"} for r in entry["refusals"])
        assert pairs(entry), entry
    return prose, found


def pairs(entry: dict[str, Any]) -> bool:
    """S-154-8: the refusals of the verdict line's conditions first, then one for each line that
    refuses something, in the order the lines print, its message the line's text after its kind"""
    refusals = entry["refusals"]
    lead = [r for r in refusals if r["code"] in FROM_THE_VERDICT_LINE]
    assert refusals[: len(lead)] == lead
    assert [r["code"] for r in lead] == [c.value for c in FROM_THE_VERDICT_LINE if c.value in [r["code"] for r in lead]]
    texts = [m.group(2) for line in entry["lines"][1:] if (m := KIND.fullmatch(line))]
    assert all(line.startswith(NO_REFUSAL) or KIND.fullmatch(line) for line in entry["lines"][1:]), entry["lines"]
    return [r["message"] for r in refusals[len(lead) :]] == texts


def entry_of(found: dict[str, Any], number: int = 7) -> dict[str, Any]:
    entries: list[dict[str, Any]] = [e for e in found["prs"] if e["number"] == number]
    [entry] = entries
    return entry


# -- S-154-7, S-154-1: each condition refuses with its code, rule, fix, and next ------------------


# proves: S-154-1
@pytest.mark.parametrize("code", list(SCENARIOS), ids=[c.value for c in SCENARIOS])
def test_s154_7_each_condition_refuses_with_its_code(tmp_path: Path, code: Code) -> None:
    prose, found = judged(SCENARIOS[code](tmp_path))
    entry = entry_of(found)
    assert entry["verdict"] != "READY" and entry["exit"] == prose.returncode
    [refusal] = [r for r in entry["refusals"] if r["code"] == code.value][:1]
    expected = Next.YOU if code in YOURS else Next.MAINTAINER if code in MAINTAINERS else Next.GATE
    assert (refusal["rule"], refusal["fix"], refusal["next"]) == (TABLE[code], FIXES.get(code), expected.value)
    assert not re.search(rf"\b{code.value}\b", prose.stdout + prose.stderr)  # S-154-6: no line carries a code


# proves: S-154-1
def test_s154_7_the_table_is_the_codes_and_rules_of_operations() -> None:
    assert set(SCENARIOS) | {Code.APPROVED_SPEC_CHANGED} == set(TABLE)
    assert {code: code.rule for code in TABLE} == TABLE


# -- S-154-5: the rules recorded only in issues so far, as the gate applies them -----------------

RULED = {
    Code.HEAD_CHECK_FAILED: "FAILED",
    Code.HEAD_CHECK_PENDING: "PENDING",
    Code.MERGEABILITY_PENDING: "PENDING",
    Code.NO_CHECKS: "PENDING",  # #1776
    Code.PR_CLOSED: "BLOCKED",
    Code.HEAD_CONFLICTS: "BLOCKED",
    Code.SERVES_OTHER_GOAL: "REFUSED",  # #1767
    Code.CLOSES_PULL_REQUEST: "REFUSED",  # #1321
    Code.DEPENDABOT_NUMBER: "REFUSED",  # #1321
    Code.ISSUE_QUESTION_OPEN: "NEEDS_DECISION",  # #1942
    Code.VETO_CUT_OFF: "BLOCKED",  # #1330
    Code.INCIDENT_HOLDS: "BLOCKED",  # #1481
}


@pytest.mark.parametrize("code", list(RULED), ids=[c.value for c in RULED])
def test_s154_5_each_rule_reads_its_verdict_and_names_s154_5(tmp_path: Path, code: Code) -> None:
    prose, found = judged(SCENARIOS[code](tmp_path))
    entry = entry_of(found)
    assert entry["verdict"] == RULED[code] and prose.stdout.startswith(f"#7 {RULED[code]} "), prose.stdout
    assert [r["rule"] for r in entry["refusals"] if r["code"] == code.value] == ["S-154-5"]
    if code is Code.NO_CHECKS:
        assert f"  no checks: none ran on {HEAD_SHA[:7]}" in prose.stdout


def test_s154_7_a_spec_changing_approved_behaviour_is_approved_spec_changed() -> None:
    """D-81: the `<spec> changes approved Behaviour` ask, the maintainer's, under its `spec:` line"""
    asked_spec = CHANGES_APPROVED.format(spec="docs/specs/030-decision-policy.md")
    judged_gate = Gate(7, "OPEN", "MERGEABLE", "main", HEAD_SHA, (Check("test", True, "SUCCESS"),))
    held_gate = replace(judged_gate, spec_asks=(asked_spec,))
    [refusal] = refusals(held_gate, UVX)
    assert (refusal.code, refusal.source, refusal.fix, refusal.next) == (
        Code.APPROVED_SPEC_CHANGED,
        "D-81",
        None,
        Next.MAINTAINER,
    )
    assert lines(held_gate)[1] == f"  spec: {refusal.message}"
    assert refusals(judged_gate, UVX) == ()  # a READY pull request has none


def test_s154_7_no_checks_is_the_maintainers_once_park_parked_it(tmp_path: Path) -> None:
    """D-178: --park parks a reviewed pull request with no checks in a repo without pull-request CI"""
    park_as(tmp_path, {7: []}, ["romamo"])
    go = gate_on(
        tmp_path, with_agents(tmp_path), {7: unchecked_pr()}, "--bot-login", BOT, reviews={7: [recorded("merge")]}
    )
    _, unparked = judged(go)
    prose, parked = judged(go, "--park")
    assert prose.returncode == gate.PENDING
    assert [(r["code"], r["next"]) for r in entry_of(unparked)["refusals"]] == [("NO_CHECKS", "gate")]
    assert [(r["code"], r["next"]) for r in entry_of(parked)["refusals"]] == [("NO_CHECKS", "maintainer")]
    assert entry_of(parked)["lines"][-1].startswith("  parked: ")


def test_s154_7_wait_exits_as_without_json_and_prints_one_object(tmp_path: Path) -> None:
    waiting = person(statusCheckRollup=[{"name": "test", "status": "IN_PROGRESS", "conclusion": None}])
    go = gate_on(tmp_path, None, {7: waiting}, "--wait", "--interval", "1", "--timeout", "1")
    prose, found = judged(go)
    assert prose.returncode == found["exit"] == gate.PENDING
    assert [r["code"] for r in entry_of(found)["refusals"]] == ["HEAD_CHECK_PENDING"]


def test_s154_7_several_pull_requests_each_get_their_entry_and_the_worst_exit(tmp_path: Path) -> None:
    prs = {7: person(), 8: person(mergeable="CONFLICTING", body="Fixes #8")}
    prose, found = judged(gate_on(tmp_path, None, prs))
    assert prose.returncode == found["exit"] == gate.BLOCKED
    assert [(e["number"], e["verdict"], e["exit"]) for e in found["prs"]] == [(7, "READY", 0), (8, "BLOCKED", 4)]
    assert entry_of(found)["refusals"] == []


def test_s154_7_a_ready_pull_request_is_ok_with_no_refusal(tmp_path: Path) -> None:
    prose, found = judged(gate_on(tmp_path, None, {7: person()}))
    assert (prose.returncode, found["ok"], entry_of(found)["refusals"]) == (0, True, [])
    assert entry_of(found)["head"] == HEAD_SHA and entry_of(found)["base"] == "main"


# -- S-154-6: without --json, nothing changes -----------------------------------------------------


def test_s154_6_the_prose_carries_no_code_and_json_changes_nothing_of_it(tmp_path: Path) -> None:
    """every code of the gate stays out of its prose; the existing pr_gate tests, unchanged, hold
    every line, stderr, and exit code byte for byte"""
    for at_code, scenario in SCENARIOS.items():
        here = tmp_path / at_code.value
        here.mkdir()
        prose = scenario(here)()
        for code in TABLE:
            assert not re.search(rf"\b{code.value}\b", prose.stdout + prose.stderr), (code, prose.stdout)


# -- S-154-8: the verdict line's conditions come first ------------------------------------------


def test_s154_8_closed_and_conflicting_come_before_the_lines_refusals(tmp_path: Path) -> None:
    failing = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    data = person(state="CLOSED", mergeable="CONFLICTING", statusCheckRollup=failing)
    _, found = judged(gate_on(tmp_path, None, {7: data}, base={"check_runs": [base_run("failure")]}))
    codes = [r["code"] for r in entry_of(found)["refusals"]]
    assert codes == ["PR_CLOSED", "HEAD_CONFLICTS", "HEAD_CHECK_FAILED"]
    assert entry_of(found)["refusals"][0]["message"] == "state=CLOSED: the pull request is not open"


def test_s154_8_unknown_mergeability_comes_before_the_lines_in_their_order(tmp_path: Path) -> None:
    running = [{"name": "lint", "status": "IN_PROGRESS", "conclusion": None}]
    data = person(mergeable="UNKNOWN", statusCheckRollup=running)
    _, found = judged(gate_on(tmp_path, None, {7: data}, base={"check_runs": [base_run("failure")]}))
    codes = [r["code"] for r in entry_of(found)["refusals"]]
    assert codes == ["MERGEABILITY_PENDING", "HEAD_CHECK_PENDING", "BASE_CHECK_FAILED"]


# -- S-154-9: a state it can't judge, and a gh failure ------------------------------------------


def test_s154_9_a_state_it_cant_judge_prints_no_pull_request_and_one_failed(tmp_path: Path) -> None:
    plain = tmp_path / "plain"  # not a git checkout, so --checkout names none
    go = gate_on(tmp_path, plain, {7: person()})
    prose = go()
    coded = go("--json")
    assert (prose.returncode, prose.stdout) == (2, "") and coded.returncode == 2 and coded.stderr == ""
    found = json.loads(coded.stdout)
    assert (found["ok"], found["command"], set(found)) == (False, "script pr-gate", {"ok", "command", "refusals"})
    [failed] = found["refusals"]
    assert (failed["code"], failed["rule"], failed["fix"], failed["next"]) == ("FAILED", None, None, "you")
    assert prose.stderr == f"pr_gate: {failed['message']}\n"


def test_s154_9_a_gh_failure_prints_no_pull_request_and_exits_2(tmp_path: Path) -> None:
    """In process, every gh read failing as a gh that exits 1 (#3141)"""

    def answer(fake: dict[str, Any], args: list[str], sys: Any, print: Any) -> None:
        sys.exit("gh: Not Found (HTTP 404)")

    fakes = tmp_path / "fakes"
    fakes.mkdir()
    env = {
        **os.environ,
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "GIT_CEILING_DIRECTORIES": str(tmp_path),
        "XDG_STATE_HOME": str(tmp_path / "host-state"),  # spec 155: the test's own host state
    }
    outside = tmp_path / "outside"
    outside.mkdir()

    def run(*more: str) -> subprocess.CompletedProcess[str]:
        execute = in_process({}, tmp_path / "gh-calls", env, outside, answer)
        return gate_in_process(["7", *more], execute, env, outside)

    prose, coded = run(), run("--json")
    assert (prose.returncode, prose.stdout) == (2, "") and (coded.returncode, coded.stderr) == (2, "")
    found = json.loads(coded.stdout)
    assert (found["ok"], set(found)) == (False, {"ok", "command", "refusals"})
    [failed] = found["refusals"]
    assert failed["code"] == "FAILED" and failed["message"].startswith("gh failed for #7: ")
    assert prose.stderr == f"pr_gate: {failed['message']}\n"


# -- S-154-10: the review record naming no writer -------------------------------------------------


def test_s154_10_a_record_naming_no_writer_is_review_no_writer_the_gates_step(tmp_path: Path) -> None:
    prose, found = judged(reviewed(tmp_path, [recorded("merge", writer=None)]))
    entry = entry_of(found)
    assert (prose.returncode, entry["verdict"]) == (gate.UNREVIEWED, "UNREVIEWED")
    [refusal] = entry["refusals"]
    assert refusal == {
        "code": "REVIEW_NO_WRITER",
        "rule": "S-118-11",
        "message": NO_WRITER.format(sha7=HEAD_SHA[:7]),
        "fix": None,
        "next": "gate",
    }
    assert entry["lines"][1] == f"  unreviewed: {refusal['message']}" == prose.stdout.splitlines()[1]


# -- S-154-4: the merge reads the gate's --json object -------------------------------------------


def gate_json(tmp_path: Path, go: Run) -> tuple[str, int, dict[str, Any]]:
    run = go("--json")
    return run.stdout, run.returncode, entry_of(json.loads(run.stdout))


def test_s154_4_an_unreviewed_pull_request_naming_no_writer_is_the_gates_step(repo: Repo, tmp_path: Path) -> None:
    (tmp_path / "gate").mkdir()
    stdout, code, entry = gate_json(tmp_path, reviewed(tmp_path / "gate", [recorded("merge", writer=None)]))
    found = merge_refused(repo, tmp_path, ["pr", "merge", "7"], gate=FakeGate(stdout, code))
    assert (found.code, found.source, found.fix, found.next) == (Code.GATE_NOT_READY, "S-055-1", None, Next.GATE)
    assert found.message.splitlines() == [
        "gh pr merge is refused: pr_gate.py reads #7 UNREVIEWED (exit 9)",
        *entry["lines"],
    ]


def test_s154_4_a_closed_pull_requests_first_refusal_is_pr_closed(repo: Repo, tmp_path: Path) -> None:
    (tmp_path / "gate").mkdir()
    failing = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    go = gate_on(tmp_path / "gate", None, {7: person(state="CLOSED", statusCheckRollup=failing)})
    stdout, code, entry = gate_json(tmp_path, go)
    assert [r["code"] for r in entry["refusals"]] == ["PR_CLOSED", "HEAD_CHECK_FAILED"]
    found = merge_refused(repo, tmp_path, ["pr", "merge", "7"], gate=FakeGate(stdout, code))
    assert (found.code, found.fix, found.next) == (Code.GATE_NOT_READY, None, Next.MAINTAINER)


def test_s154_4_a_pending_pull_requests_fix_is_the_gates_wait(repo: Repo, tmp_path: Path) -> None:
    (tmp_path / "gate").mkdir()
    running = [{"name": "test", "status": "IN_PROGRESS", "conclusion": None}]
    stdout, code, _ = gate_json(tmp_path, gate_on(tmp_path / "gate", None, {7: person(statusCheckRollup=running)}))
    found = merge_refused(repo, tmp_path, ["pr", "merge", "7"], gate=FakeGate(stdout, code))
    assert (found.code, found.fix, found.next) == (Code.GATE_NOT_READY, WAIT, Next.YOU)


class NoConvert(FakeGate):
    """pr_gate.py answering stdout as given, --json or not"""

    def __call__(self, cmd: Any, env: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((list(cmd), dict(env)))
        return subprocess.CompletedProcess(list(cmd), self.returncode, self.stdout, self.stderr)


@pytest.mark.parametrize(
    ("stdout", "said"),
    [
        pytest.param(
            json.dumps({"ok": True, "command": "script pr-gate", "exit": 0, "prs": []}),
            "printed no verdict",
            id="no entry",
        ),
        pytest.param(
            json.dumps(
                {
                    "ok": True,
                    "command": "script pr-gate",
                    "exit": 4,
                    "prs": [{"number": 8, "verdict": "BLOCKED", "lines": ["#8 BLOCKED state=CLOSED"], "refusals": []}],
                }
            ),
            "printed no verdict for #7",
            id="another pull request's entry",
        ),
        pytest.param("#7 READY state=OPEN head=" + "0" * 40 + "\n", "printed no verdict for #7", id="no object"),
        pytest.param(
            json.dumps(
                {
                    "ok": False,
                    "command": "script pr-gate",
                    "refusals": [{"code": "FAILED", "rule": None, "message": "no base", "fix": None, "next": "you"}],
                }
            ),
            "it said:\npr_gate: no base",
            id="a state it can't judge",
        ),
    ],
)
def test_s154_4_an_object_with_no_entry_for_the_pull_request_is_gate_no_verdict(
    repo: Repo, tmp_path: Path, stdout: str, said: str
) -> None:
    found = merge_refused(repo, tmp_path, ["pr", "merge", "7"], gate=NoConvert(stdout, 2 if "can't" in said else 0))
    assert (found.code, found.source, found.fix, found.next) == (Code.GATE_NO_VERDICT, "S-055-3", None, Next.YOU)
    assert said in found.message


# -- S-154-11: the codes live in Code alone --------------------------------------------------------


def test_s154_11_no_module_or_skill_script_declares_a_code_outside_code() -> None:
    names = "|".join(code.value for code in TABLE)
    literal = re.compile(rf"""["']({names})["']""")
    sources = [*(ROOT / "src" / "shipmill").rglob("*.py"), *(ROOT / "skills").rglob("*.py")]
    found = [
        f"{path.relative_to(ROOT)}: {match.group(1)}"
        for path in sources
        if path != ROOT / "src" / "shipmill" / "ops" / "refusal.py"  # spec 166 section 5: Code lives in ops
        for match in literal.finditer(path.read_text(encoding="utf-8"))
    ]
    assert found == []


# -- S-154-12: the skills say whose step each refusal is ------------------------------------------


@pytest.mark.parametrize("doc", ["skills/github-pr-triage/SKILL.md", "skills/github-pr-triage/references/landing.md"])
def test_s154_12_the_skills_say_json_gives_each_refusals_code_fix_and_next(doc: str) -> None:
    text = " ".join((ROOT / doc).read_text(encoding="utf-8").split())
    assert "--json" in text and "`fix`" in text and "`next`" in text, doc
    assert "`gate` or `maintainer`" in text and "relay" in text, doc
    assert "`shipmill: <CODE>: `" in text, doc
