"""`shipmill evals compare` (S-025-8, S-025-9, S-025-14, S-169-35): a pull request's eval run judged
against the default branch's, from the per-run grader results of the two runner results alone"""

from argparse import ArgumentTypeError
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._evals.run import failing, parse, run_passed
from shipmill.commands._evals.suite import CasePath
from shipmill.domain.errors import ShipmillError

NAME = "evals compare"
HELP = "a pull request's eval run judged against the default branch's (spec 025)"

TOLERANCE = Fraction(1, 20)  # the suite's pass rate may drop by 0.05, no more
BUDGET_STOP = "cost_ceiling"  # the partialReason of a run stopped at --max-cost-usd
REGRESSED_AT = Fraction(1, 3)  # a case that passed every base run regresses at 1 of 3 or fewer
OWN_PASS = Fraction(2, 3)  # a new or changed case passes 2 of 3 runs on its own


@dataclass(frozen=True, slots=True)
class ResultFile:
    """A runner's aggregate-result.json on disk"""

    path: Path

    def text(self) -> str:
        fail = failing(str(self.path))
        try:
            return self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise fail("no such file") from None
        except IsADirectoryError:
            raise fail("a directory, not a runner's aggregate-result.json") from None
        except UnicodeDecodeError as exc:
            raise fail(f"not valid JSON: {exc}") from None


@dataclass(frozen=True, slots=True)
class Rate:
    """Passing runs over runs, and their share, None with no run"""

    passed: int
    runs: int
    share: float | None

    @classmethod
    def of(cls, passed: int, runs: int) -> Rate:
        return cls(passed, runs, round(passed / runs, 3) if runs else None)

    @property
    def value(self) -> Fraction:
        return Fraction(self.passed, self.runs)

    @property
    def perfect(self) -> bool:
        return self.passed == self.runs


@dataclass(frozen=True, slots=True)
class Budget:
    """A run stopped at its budget: the runs it made of those planned"""

    done: int
    planned: int


@dataclass(frozen=True, slots=True)
class Judged:
    """One runner result: each case's passing runs, and its budget when it stopped there"""

    cases: Mapping[CasePath, Rate]
    stopped: Budget | None


class Move(StrEnum):
    REGRESSED = "regressed"
    NEW_FAILING = "new failing"
    IMPROVED = "improved"
    REMOVED = "removed"


@dataclass(frozen=True, slots=True)
class Moved:
    """A case that moved between the base and the head"""

    move: Move
    case: CasePath
    base: Rate | None
    head: Rate | None


class Outcome(StrEnum):
    PASSED = "passed"
    WORSE = "worse"
    """A case regressed, a new or changed one fails, or the suite's pass rate dropped"""
    BUDGET_REACHED = "budget reached"
    """A run stopped at its budget, so nothing is compared (S-025-14)"""


@dataclass(frozen=True, slots=True)
class EvalsCompare(ops.Result):
    """The verdict; the suite's pass rates over the cases both hold that the head didn't change,
    and whether the head's is more than `tolerance` below the base's; each case that moved. With a
    `budget`, the stopped run's, the rates are None and no case is listed"""

    outcome: Outcome
    base: Rate | None
    head: Rate | None
    tolerance: float
    suite_worse: bool
    budget: Budget | None
    moved: tuple[Moved, ...]


def read(
    base_file: Path, head_file: Path, changed: frozenset[CasePath] = frozenset(), tolerance: Fraction = TOLERANCE
) -> EvalsCompare:
    """The head judged against the base (S-025-8). A case the head changed, or the base lacks,
    is judged on its own; the suite's pass rates count the other cases both hold"""
    base, head = judged(ResultFile(base_file)), judged(ResultFile(head_file))
    # the budget first: a run it stopped compares nothing, and a changed case it never
    # reached holds no runs, so naming that case would hide the budget (S-025-14)
    stopped = head.stopped or base.stopped
    if stopped is not None:
        return EvalsCompare(NAME, Outcome.BUDGET_REACHED, None, None, float(tolerance), False, stopped, ())
    unknown = sorted(changed - set(head.cases))
    if unknown:
        raise ShipmillError(f"--changed {', '.join(map(str, unknown))}: {head_file} holds no such case")
    moved: list[Moved] = []
    base_passed = base_runs = head_passed = head_runs = 0
    for path in sorted(head.cases):
        now = head.cases[path]
        before = base.cases.get(path)
        if before is None or path in changed:
            if now.value < OWN_PASS:
                moved.append(Moved(Move.NEW_FAILING, path, before, now))
            continue
        base_passed, base_runs = base_passed + before.passed, base_runs + before.runs
        head_passed, head_runs = head_passed + now.passed, head_runs + now.runs
        if before.perfect and now.value <= REGRESSED_AT:
            moved.append(Moved(Move.REGRESSED, path, before, now))
        elif before.value <= REGRESSED_AT and now.perfect:
            moved.append(Moved(Move.IMPROVED, path, before, now))
    moved.extend(Moved(Move.REMOVED, p, base.cases[p], None) for p in sorted(set(base.cases) - set(head.cases)))
    order = list(Move)
    moved.sort(key=lambda m: order.index(m.move))  # stable: by path within each move
    old, new = Rate.of(base_passed, base_runs), Rate.of(head_passed, head_runs)
    worse = bool(old.runs and new.runs) and new.value < old.value - tolerance
    failed = worse or any(m.move in (Move.REGRESSED, Move.NEW_FAILING) for m in moved)
    outcome = Outcome.WORSE if failed else Outcome.PASSED
    return EvalsCompare(NAME, outcome, old, new, float(tolerance), worse, None, tuple(moved))


def judged(file: ResultFile) -> Judged:
    """The file's cases with their passing runs; ShipmillError naming the file and the fault when
    it is missing or malformed, or stopped early for another reason than its budget. The file
    names no planned run count, so a budget's is each case's runsPerCase, summed"""
    fail = failing(str(file.path))
    result = parse(file.text(), fail)
    if result.stopped not in (None, BUDGET_STOP):
        raise fail(f"partial: the run stopped early ({result.stopped}), not at its budget, so it is never compared")
    rates: dict[CasePath, Rate] = {}
    planned = 0
    for case in result.cases:
        per_case = case.fields.get("runsPerCase")
        if not isinstance(per_case, int) or isinstance(per_case, bool) or per_case < 1:
            raise fail(f"{case.path}: runsPerCase is a whole number from 1; got {per_case!r}")
        planned += per_case
        if case.runs:
            passed = sum(run_passed(run, f"{case.path}: run {n}", fail) for n, run in enumerate(case.runs, 1))
            rates[case.path] = Rate.of(passed, len(case.runs))
        elif result.stopped is None:
            raise fail(f"{case.path}: arms.with is a list of at least one run; got []")
    if result.stopped is not None:
        return Judged(rates, Budget(sum(rate.runs for rate in rates.values()), planned))
    if not rates:
        raise fail("cases holds no case, so there is nothing to compare")
    return Judged(rates, None)


def tolerance_of(text: str) -> Fraction:
    """`--tolerance`: a decimal from 0 to 1, such as 0.05"""
    whole, point, part = text.partition(".")
    if text.isascii() and whole in ("0", "1") and (not point or part.isdigit()):
        found = Fraction(text)
        if found <= 1:
            return found
    raise ArgumentTypeError(f"a number from 0 to 1, such as 0.05; got {text!r}")


def case_of(text: str) -> CasePath:
    """`--changed`: a case's path"""
    try:
        return CasePath(text)
    except ShipmillError as exc:
        raise ArgumentTypeError(str(exc)) from None


def run(argv: Sequence[str]) -> EvalsCompare:
    parser = arguments(NAME, f"Print {HELP}. Exits 1 when the head is worse, or a run stopped at its budget.")
    parser.add_argument("--base", type=Path, required=True, help="the default branch run's aggregate-result.json")
    parser.add_argument("--head", type=Path, required=True, help="the pull request run's aggregate-result.json")
    parser.add_argument(
        "--tolerance",
        type=tolerance_of,
        default=TOLERANCE,
        help="how far the suite's pass rate may drop, from 0 to 1 (default: 0.05); a dispatched run's only",
    )
    parser.add_argument(
        "--changed",
        type=case_of,
        action="append",
        default=[],
        metavar="CASE",
        help="a case whose directory the pull request changed, relative to evals/; judged on its own (repeatable)",
    )
    args = parser.parse_args(argv)
    return read(args.base, args.head, frozenset(args.changed), args.tolerance)
