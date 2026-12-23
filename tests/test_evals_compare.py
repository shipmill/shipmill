"""Specs 025 and 169 (S-169-35): `shipmill evals compare` judges a pull request's eval run against
the default branch's"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from .moved_commands import ran, refusal

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "evals"
BASE = FIXTURES / "base.json"
HEAD = FIXTURES / "head.json"
PAD = "github-issue-triage/pad"  # a large steady case, so one case's move barely shifts the suite


def _run(passed: bool, **extra: object) -> dict[str, object]:
    grader = {"name": "verdict", "passed": passed, "weight": 1, "scored": True}
    return {"error": None, "skippedPaidGraders": False, "graders": [grader], **extra}


def _case(path: str, runs: list[dict[str, object]], per_case: int = 3) -> dict[str, object]:
    return {"name": path.rsplit("/", 1)[-1], "dir": f"evals/{path}", "runsPerCase": per_case, "arms": {"with": runs}}


def _write(tmp_path: Path, name: str, cases: list[dict[str, object]], **top: object) -> Path:
    file = tmp_path / f"{name}.json"
    file.write_text(json.dumps({"schemaVersion": 1, "partial": False, "cases": cases, **top}), encoding="utf-8")
    return file


def _result(tmp_path: Path, name: str, cases: dict[str, tuple[int, int]]) -> Path:
    """A runner result, in the runner's format, whose cases pass the first `passed` of their `runs` runs"""
    return _write(
        tmp_path, name, [_case(p, [_run(n < passed) for n in range(runs)]) for p, (passed, runs) in cases.items()]
    )


def _argv(base: Path, head: Path, *extra: str) -> list[str]:
    return ["evals", "compare", "--base", str(base), "--head", str(head), *extra]


def _record(base: Path, head: Path, *extra: str) -> tuple[int, dict[str, Any]]:
    done = ran(*_argv(base, head, *extra))
    return done.code, json.loads(done.out)


def _rate(rate: dict[str, Any] | None) -> str:
    return "none" if rate is None else f"{rate['passed']}/{rate['runs']}"


def _compare(base: Path, head: Path, *extra: str) -> tuple[int, list[str]]:
    """The exit code, and what the record says: each moved case, a worse suite, both pass rates,
    or the budget a run stopped at"""
    code, record = _record(base, head, *extra)
    if record["budget"] is not None:
        assert record["outcome"] == "budget reached"
        assert (record["moved"], record["base"], record["head"]) == ([], None, None)
        return code, [f"budget: {record['budget']['done']} of {record['budget']['planned']}"]
    assert record["outcome"] == ("worse" if code else "passed")
    lines = [f"{m['move']} {m['case']}: {_rate(m['base'])} -> {_rate(m['head'])}" for m in record["moved"]]
    lines += ["suite worse"] if record["suite_worse"] else []
    return code, [*lines, f"base {_rate(record['base'])}", f"head {_rate(record['head'])}"]


def _refused(base: Path, head: Path, *extra: str) -> str:
    return refusal(*_argv(base, head, *extra))


def test_s025_8_prints_each_moved_case_and_both_rates() -> None:
    code, lines = _compare(BASE, HEAD)
    assert code == 1
    assert lines == [
        "regressed github-issue-triage/breaks: 3/3 -> 1/3",
        "new failing github-issue-resolve/added: none -> 1/3",
        "improved github-pr-triage/heals: 1/3 -> 3/3",
        "removed github-pr-triage/dropped: 3/3 -> none",
        "base 7/9",
        "head 7/9",
    ]


def test_s025_8_same_results_pass() -> None:
    code, lines = _compare(BASE, BASE)
    assert code == 0
    assert lines == [
        "base 10/12",
        "head 10/12",
    ]


@pytest.mark.parametrize(("head_passed", "code"), [(19, 0), (18, 1)])
def test_s025_8_suite_drop_of_exactly_the_tolerance_passes(tmp_path: Path, head_passed: int, code: int) -> None:
    base = _result(tmp_path, "base", {PAD: (20, 20)})
    head = _result(tmp_path, "head", {PAD: (head_passed, 20)})
    found, lines = _compare(base, head)
    assert found == code
    rates = ["base 20/20", f"head {head_passed}/20"]
    assert lines == (["suite worse"] if code else []) + rates


def test_s025_8_tolerance_flag_changes_the_suite_rule(tmp_path: Path) -> None:
    base = _result(tmp_path, "base", {PAD: (20, 20)})
    head = _result(tmp_path, "head", {PAD: (18, 20)})
    assert _compare(base, head, "--tolerance", "0.1")[0] == 0


@pytest.mark.parametrize(
    ("base_passed", "head_passed", "code"),
    [(3, 1, 1), (3, 0, 1), (3, 2, 0), (2, 0, 0)],  # only a 3 of 3 case falling to at most 1 of 3 regresses
)
def test_s025_8_case_regresses_from_three_to_at_most_one(
    tmp_path: Path, base_passed: int, head_passed: int, code: int
) -> None:
    case = "github-pr-triage/case"
    base = _result(tmp_path, "base", {PAD: (60, 60), case: (base_passed, 3)})
    head = _result(tmp_path, "head", {PAD: (60, 60), case: (head_passed, 3)})
    assert _compare(base, head)[0] == code


@pytest.mark.parametrize(("head_passed", "code"), [(2, 0), (1, 1), (0, 1)])
def test_s025_8_new_case_passes_two_of_three_on_its_own(tmp_path: Path, head_passed: int, code: int) -> None:
    case = "github-issue-resolve/new"
    base = _result(tmp_path, "base", {PAD: (60, 60)})
    head = _result(tmp_path, "head", {PAD: (60, 60), case: (head_passed, 3)})
    found, lines = _compare(base, head)
    assert found == code
    assert (f"new failing {case}: none -> {head_passed}/3" in lines) is bool(code)
    assert "head 60/60" in lines  # a new case is judged against itself only


def test_s025_8_changed_case_is_judged_against_itself(tmp_path: Path) -> None:
    case = "github-pr-triage/case"
    base = _result(tmp_path, "base", {PAD: (60, 60), case: (0, 3)})
    head = _result(tmp_path, "head", {PAD: (60, 60), case: (2, 3)})
    code, lines = _compare(base, head, "--changed", case)
    assert code == 0
    assert not [line for line in lines if line.startswith("improved")]
    head = _result(tmp_path, "head", {PAD: (60, 60), case: (1, 3)})
    code, lines = _compare(base, head, "--changed", case)
    assert code == 1
    assert f"new failing {case}: 0/3 -> 1/3" in lines


def test_s025_8_removed_case_never_fails(tmp_path: Path) -> None:
    case = "github-pr-triage/gone"
    base = _result(tmp_path, "base", {PAD: (60, 60), case: (0, 3)})
    head = _result(tmp_path, "head", {PAD: (60, 60)})
    code, lines = _compare(base, head)
    assert code == 0
    assert lines[0] == f"removed {case}: 0/3 -> none"


def test_s025_8_changed_names_a_case_the_head_holds(tmp_path: Path) -> None:
    said = _refused(BASE, HEAD, "--changed", "github-pr-triage/nowhere")
    assert re.search("--changed github-pr-triage/nowhere: .*holds no such case", said)


@pytest.mark.parametrize("flag", [["--tolerance", "1.5"], ["--tolerance", "-0.1"], ["--changed", "../escape"]])
def test_s025_8_malformed_flags_exit_2(flag: list[str]) -> None:
    assert flag[0] in _refused(BASE, HEAD, *flag)


def test_s025_9_a_run_passes_only_when_every_scored_grader_passed(tmp_path: Path) -> None:
    """base.json's steady case passes 3 of 3 despite a failing unscored grader; its heals case
    passes 1 of 3: one run had a scored grader fail, one ended on an API error"""
    code, lines = _compare(BASE, BASE)
    assert code == 0
    assert "base 10/12" in lines
    verdict = {"name": "verdict", "passed": True, "weight": 1, "scored": True}
    unscored = {"name": "note", "passed": False, "weight": 1, "scored": False}
    run = _run(True, graders=[verdict, unscored])
    file = _write(tmp_path, "one", [_case(PAD, [run])])
    code, lines = _compare(file, file)
    assert code == 0
    assert "head 1/1" in lines


def test_s025_9_a_real_runner_result_compares_against_itself() -> None:
    """A result one `claude plugin eval` run wrote (shipmill/shipmill#443), whose runsPerCase
    says 3 though it ran one: the runs present are the runs made"""
    real = FIXTURES / "runner-result.json"
    code, lines = _compare(real, real)
    assert code == 0
    assert lines == [
        "base 1/1",
        "head 1/1",
    ]


@pytest.mark.parametrize(
    "failed",
    [
        _run(True, error="API error: overloaded", graders=[]),
        {"error": "API error: rate limited", "skippedPaidGraders": False},  # no grader results at all
        _run(True, aborted=True),
        _run(True, skippedPaidGraders=True),
    ],
    ids=["error", "error-without-graders", "aborted", "skipped-paid-graders"],
)
def test_s025_9_an_errored_aborted_or_half_graded_run_fails(tmp_path: Path, failed: dict[str, object]) -> None:
    base = _result(tmp_path, "base", {PAD: (3, 3)})
    head = _write(tmp_path, "head", [_case(PAD, [_run(True), failed, failed])])
    code, lines = _compare(base, head)
    assert code == 1
    assert f"regressed {PAD}: 3/3 -> 1/3" in lines


def test_s025_9_cases_of_one_name_in_two_skills_stay_apart(tmp_path: Path) -> None:
    one, two = "github-issue-triage/same", "github-pr-triage/same"
    base = _result(tmp_path, "base", {one: (3, 3), two: (3, 3)})
    head = _result(tmp_path, "head", {one: (3, 3), two: (0, 3)})
    code, lines = _compare(base, head)
    assert code == 1
    assert lines[0] == f"regressed {two}: 3/3 -> 0/3"


def test_s025_9_a_run_without_a_scored_grader_is_malformed(tmp_path: Path) -> None:
    run = _run(True, graders=[{"name": "note", "passed": True, "scored": False}])
    file = _write(tmp_path, "unscored", [_case(PAD, [run])])
    assert "unscored.json: github-issue-triage/pad: run 1: no scored grader" in _refused(file, file)


_CASE = '{"name": "b", "dir": "evals/a/b", "runsPerCase": 3, "arms": {"with": %s}}'
_TOP = '{"schemaVersion": 1, "partial": false, "cases": [%s]}'


@pytest.mark.parametrize(
    ("body", "fault"),
    [
        ("[]", "the result is a JSON object"),
        ("{", "not valid JSON"),
        ('{"partial": false, "cases": []}', "schemaVersion is 1"),
        ('{"schemaVersion": 2, "partial": false, "cases": []}', "schemaVersion is 1"),
        ('{"schemaVersion": 1, "partial": 0, "cases": []}', "partial is true or false"),
        ('{"schemaVersion": 1, "partial": false}', "cases is a list of cases"),
        (_TOP % "", "cases holds no case"),
        (_TOP % '{"dir": "evals/a/b"}', "name is a non-empty string"),
        (_TOP % '{"name": "b", "dir": "a/b"}', "dir is the case's directory under evals/"),
        (_TOP % '{"name": "b", "dir": "evals/../x"}', "dir is the case's directory under evals/"),
        (_TOP % '{"name": "b", "dir": "evals/a/b", "arms": {"with": []}}', "runsPerCase is a whole number"),
        (_TOP % '{"name": "b", "dir": "evals/a/b", "runsPerCase": 3, "runs": []}', "arms.with is a list"),
        (_TOP % (_CASE % "[]"), "at least one run"),
        (_TOP % (_CASE % '[{"error": null}]'), "graders is a list"),
        (_TOP % (_CASE % '[{"error": null, "aborted": "no", "graders": []}]'), "aborted is true or false"),
        (_TOP % (_CASE % '[{"error": null, "graders": [{"passed": true}]}]'), "name is a non-empty string"),
    ],
)
def test_s025_9_malformed_result_names_the_file_and_the_fault(tmp_path: Path, body: str, fault: str) -> None:
    file = tmp_path / "aggregate-result.json"
    file.write_text(body, encoding="utf-8")
    assert re.search(f"aggregate-result.json: .*{fault}", _refused(file, HEAD))


def test_s025_9_a_case_listed_twice_is_malformed(tmp_path: Path) -> None:
    file = _write(tmp_path, "twice", [_case(PAD, [_run(True)]), _case(PAD, [_run(True)])])
    assert "twice.json: case 'pad': dir 'evals/github-issue-triage/pad' is listed twice" in _refused(file, file)


def test_s025_9_missing_or_malformed_fixture_exits_2(tmp_path: Path) -> None:
    assert "missing.json: no such file" in _refused(BASE, tmp_path / "missing.json")
    said = _refused(BASE, FIXTURES / "malformed.json")
    assert re.search(r"malformed\.json: .*passed is true or false; got 'yes'", said)


def test_s025_14_budget_reached_fails_and_compares_nothing() -> None:
    code, lines = _compare(BASE, FIXTURES / "head-budget.json")
    assert code == 1
    assert lines == ["budget: 5 of 12"]


def test_s025_14_a_base_stopped_at_its_budget_is_never_compared() -> None:
    code, lines = _compare(FIXTURES / "head-budget.json", BASE)
    assert code == 1
    assert lines == ["budget: 5 of 12"]


def test_s025_14_the_planned_runs_are_each_cases_runs_per_case(tmp_path: Path) -> None:
    """The result names no planned run count; a case not reached yet still counts its runsPerCase"""
    head = _write(
        tmp_path,
        "head",
        [_case(PAD, [_run(True)], per_case=5), _case("a/b", [])],
        partial=True,
        partialReason="cost_ceiling",
    )
    code, lines = _compare(BASE, head)
    assert code == 1
    assert lines == ["budget: 1 of 8"]


def test_s025_14_a_changed_case_the_budget_left_unrun_still_names_the_budget(tmp_path: Path) -> None:
    """evals.yml passes --changed for every case the head lists; one stopped before its first run
    holds no runs, and the budget line, not a bad-input error, is what fails the gate"""
    head = _write(
        tmp_path,
        "head",
        [_case(PAD, [_run(True)], per_case=5), _case("a/b", [])],
        partial=True,
        partialReason="cost_ceiling",
    )
    code, lines = _compare(BASE, head, "--changed", "a/b")
    assert code == 1
    assert lines == ["budget: 1 of 8"]


@pytest.mark.parametrize("reason", [None, "interrupted"])
def test_s025_14_a_run_stopped_for_another_reason_is_never_compared(tmp_path: Path, reason: str | None) -> None:
    head = _write(tmp_path, "head", [_case(PAD, [_run(True)])], partial=True, partialReason=reason)
    why = f"({reason or 'no partialReason'}), not at its budget"
    assert f"head.json: partial: the run stopped early {why}" in _refused(BASE, head)


def test_s169_35_compare_prints_one_object_and_a_text_line_per_moved_case() -> None:
    """S-169-35: the rates with their share, each moved case with both rates; exit 1 as declared"""
    code, record = _record(BASE, HEAD)
    assert (code, record["ok"], record["command"], record["outcome"]) == (1, True, "evals compare", "worse")
    assert (record["base"], record["tolerance"]) == ({"passed": 7, "runs": 9, "share": 0.778}, 0.05)
    assert record["moved"][0] == {
        "move": "regressed",
        "case": "github-issue-triage/breaks",
        "base": {"passed": 3, "runs": 3, "share": 1.0},
        "head": {"passed": 1, "runs": 3, "share": 0.333},
    }
    done = ran(*_argv(BASE, HEAD), tty=True)
    assert done.code == 1
    assert [line.partition("  base: ")[0] for line in done.out.splitlines()[6:]] == [
        "move: regressed  case: github-issue-triage/breaks",
        "move: new failing  case: github-issue-resolve/added",
        "move: improved  case: github-pr-triage/heals",
        "move: removed  case: github-pr-triage/dropped",
    ]
