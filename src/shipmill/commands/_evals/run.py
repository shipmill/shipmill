"""One run of the agents' eval suite as the runner wrote it, `aggregate-result.json` (spec 025),
read from its text. Of a result (`schemaVersion` 1) only these keys are read, the rest ignored:

    {"schemaVersion": 1, "partial": false,
     "cases": [{"name": "feature-maintainer-filed",
                "dir": "evals/github-issue-triage/feature-maintainer-filed",
                "runsPerCase": 3,
                "arms": {"with": [{"error": null, "skippedPaidGraders": false,
                                   "graders": [{"name": "verdict", "passed": true},
                                               {"name": "note", "passed": false, "scored": false}]}]}}]}

A case is keyed by its `dir` relative to `evals/`, so two skills' cases of one `name` stay apart. A
run is one entry of `arms.with`; it fails when it carries an `error`, is `aborted`, or skipped its
paid graders, and otherwise passes only when every scored grader passed. A run stopped at its
budget sets `partial: true` with `partialReason: "cost_ceiling"`. A malformed result is a
ShipmillError naming the file and the fault"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from shipmill.commands._evals.suite import CasePath
from shipmill.domain.errors import ShipmillError

type Fail = Callable[[str], ShipmillError]
"""The error that names the file and the fault"""


@dataclass(frozen=True, slots=True)
class ListedCase:
    """A case of a result and its runs, as written"""

    path: CasePath
    runs: list[object]
    fields: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class RunnerResult:
    """A result's cases, and why it stopped early, None when it ran in full"""

    cases: tuple[ListedCase, ...]
    stopped: str | None


def failing(name: str) -> Fail:
    return lambda why: ShipmillError(f"{name}: {why}")


def parse(text: str, fail: Fail) -> RunnerResult:
    """A runner's aggregate-result.json: its cases, each run still as written"""
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise fail(f"not valid JSON: {exc}") from None
    if not isinstance(raw, dict):
        raise fail("the result is a JSON object")
    version = raw.get("schemaVersion")
    if version != 1 or isinstance(version, bool):
        raise fail(f"schemaVersion is 1, the runner format this reads; got {version!r}")
    partial = raw.get("partial")
    if not isinstance(partial, bool):
        raise fail(f"partial is true or false; got {partial!r}")
    reason = raw.get("partialReason")
    stopped = (reason if isinstance(reason, str) and reason else "no partialReason") if partial else None
    cases = raw.get("cases")
    if not isinstance(cases, list):
        raise fail(f"cases is a list of cases; got {cases!r}")
    read: dict[CasePath, ListedCase] = {}
    for number, case in enumerate(cases, 1):
        if not isinstance(case, dict):
            raise fail(f"case {number} is an object with a name, a dir, and its runs")
        name, folder = case.get("name"), case.get("dir")
        if not isinstance(name, str) or not name:
            raise fail(f"case {number}: name is a non-empty string; got {name!r}")
        try:
            path = CasePath.in_suite(folder)
        except ShipmillError:
            raise fail(
                f"case {name!r}: dir is the case's directory under evals/, such as evals/<skill>/<case>; got {folder!r}"
            ) from None
        if path in read:
            raise fail(f"case {name!r}: dir {folder!r} is listed twice")
        arms = case.get("arms")
        runs = arms.get("with") if isinstance(arms, dict) else None
        if not isinstance(runs, list):
            raise fail(f"{path}: arms.with is a list of runs; got {runs!r}")
        read[path] = ListedCase(path, runs, case)
    return RunnerResult(tuple(read.values()), stopped)


def run_passed(run: object, where: str, fail: Fail) -> bool:
    """Whether a run passed: every scored grader passed (S-025-9). A run that carries an `error`
    (an API error leaves no grader results), was `aborted`, or skipped its paid graders failed.
    A grader is scored unless it says `"scored": false`; a run with no scored grader is
    malformed, never a pass"""
    if not isinstance(run, dict):
        raise fail(f"{where} is an object with its grader results")
    for flag in ("aborted", "skippedPaidGraders"):
        if not isinstance(run.get(flag, False), bool):
            raise fail(f"{where}: {flag} is true or false; got {run[flag]!r}")
    if run.get("error") is not None or run.get("aborted", False) or run.get("skippedPaidGraders", False):
        return False
    graders = run.get("graders")
    if not isinstance(graders, list):
        raise fail(f"{where}: graders is a list of grader results; got {graders!r}")
    scored: list[bool] = []
    for number, grader in enumerate(graders, 1):
        at = f"{where}: grader {number}"
        if not isinstance(grader, dict):
            raise fail(f"{at} is an object with a name and passed")
        if not isinstance(grader.get("name"), str) or not grader["name"]:
            raise fail(f"{at}: name is a non-empty string; got {grader.get('name')!r}")
        passed = grader.get("passed")
        if not isinstance(passed, bool):
            raise fail(f"{at}: passed is true or false; got {passed!r}")
        counts = grader.get("scored", True)
        if not isinstance(counts, bool):
            raise fail(f"{at}: scored is true or false; got {counts!r}")
        if counts:
            scored.append(passed)
    if not scored:
        raise fail(f"{where}: no scored grader, so the run neither passed nor failed")
    return all(scored)
