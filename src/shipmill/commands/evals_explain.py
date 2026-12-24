"""`shipmill evals explain` (D-72, S-025-31, S-169-35): why each case of one eval run did not pass, as
Markdown for a job summary, from the run's own files and with no model call. Of each run it
reads, beside what `run_passed` reads, `turns`, `costUsd`, `durationSeconds`, `tracePath`, and each
grader's `explanation`. A trace is the session's JSON lines; its last assistant text is a line
`{"type": "assistant", "message": {"content": [{"type": "text", "text": ...}]}}`. With a traces
directory, run n of a case's trace is `<traces>/<case>/run-<n>.jsonl` and the case's
`.eval/gh.jsonl` logs, one per workspace, are `<traces>/<case>/gh-*.jsonl`, as the evals workflow
copies them; without one, a run's trace is its `tracePath` and no log is read. Of each case with a
failed run it reads, from the suite in the checkout that ran, the case's max_turns and its
graders' files"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from pathlib import Path, PurePosixPath

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._evals.run import Fail, failing, parse, run_passed
from shipmill.commands._evals.suite import CasePath, Settings, Unread
from shipmill.commands.evals_check import CaseFolder
from shipmill.commands.evals_compare import ResultFile
from shipmill.domain.errors import ShipmillError

NAME = "evals explain"
HELP = "why each case of an eval run did not pass, as Markdown, with no model call (D-72)"

NO_MISS = "no-miss"  # the shared grader that fails a run on a `miss` in .eval/gh.jsonl
GH_LOG = PurePosixPath(".eval/gh.jsonl")  # the offline gh's log in a workspace, a grader's usual target
# A run that took at most a quarter of its case's max_turns stopped early: a triage or a
# resolve session can't do its work in so few turns, and #954's failed runs ended after 3 to 5
# of 30 or 40. With no gh write and none of its graders' files written, it stopped on
# something at the start, such as a denied tool or a skill that didn't load: the harness
EARLY_STOP = Fraction(1, 4)
SHOWN = 300  # the characters of an error, an explanation, or a message a line shows
# "pattern not found in file <f>" is the runner's regex grader on a file it read, so no harness
_UNREAD_TARGET = re.compile(
    r"no such file|(?<!pattern )not found|does not exist|ENOENT|could not read|cannot read|can't read|unreadable",
    re.I,
)
_API_ERROR = re.compile(r"\bAPI error\b|\boverloaded|\brate.?limit", re.I)
_SCAFFOLD = re.compile(r"scaffold|fixture", re.I)


@dataclass(frozen=True, slots=True)
class EvalsExplain(ops.Result):
    """The Markdown section: one entry per case with a failed run"""

    markdown: str


class Verdict(StrEnum):
    HARNESS = "harness"
    AGENT = "agent"


@dataclass(frozen=True, slots=True)
class Grade:
    name: str
    passed: bool
    scored: bool
    explanation: str


@dataclass(frozen=True, slots=True)
class Run:
    """One run of a case, as `explain` reads it"""

    number: int  # from 1, its place in arms.with
    passed: bool
    error: str | None
    aborted: bool
    skipped_paid: bool
    turns: float | None
    cost: float | None
    seconds: float | None
    trace: str | None  # tracePath, as written
    grades: tuple[Grade, ...]

    @property
    def failed_grades(self) -> tuple[Grade, ...]:
        return tuple(g for g in self.grades if not g.passed)

    def verdict(self, stopped_early: bool) -> tuple[Verdict, str]:
        """Harness or agent, and why: the first rule that holds, in this order. A failed run
        no harness rule places reads agent, with the reason it fell through. stopped_early:
        the run ended well under its case's max_turns and wrote nothing a grader reads"""
        error = self.error or ""
        failed = [g for g in self.failed_grades if g.scored]
        if _API_ERROR.search(error):
            return Verdict.HARNESS, "an API error"
        if _SCAFFOLD.search(error):
            return Verdict.HARNESS, "the scaffold or the case's fixture failed"
        if error and not self.turns:
            return Verdict.HARNESS, "the session never took a turn"
        if any(g.name == NO_MISS for g in failed):
            return Verdict.HARNESS, "a gh read with no recording (a miss in .eval/gh.jsonl)"
        unread = [g.name for g in failed if _UNREAD_TARGET.search(g.explanation)]
        if unread:
            return Verdict.HARNESS, f"a grader can't read its target: {', '.join(unread)}"
        if self.skipped_paid:
            return Verdict.HARNESS, "its paid graders were skipped"
        if stopped_early and self.turns is not None:
            return Verdict.HARNESS, f"the session stopped early after {self.turns:g} turns"
        if error:
            return Verdict.AGENT, f"the session ran and stopped: {_line(error)}"
        if failed:
            return Verdict.AGENT, f"the session ran and graders failed: {', '.join(g.name for g in failed)}"
        why = "aborted, with no error and no failed grader" if self.aborted else "no error and no failed grader"
        return Verdict.AGENT, f"it fell through every harness rule: {why}"


@dataclass(frozen=True, slots=True)
class CaseRuns:
    path: CasePath
    runs: tuple[Run, ...]

    @property
    def failed(self) -> tuple[Run, ...]:
        return tuple(r for r in self.runs if not r.passed)


@dataclass(frozen=True, slots=True)
class Explained:
    """One runner result, every case's runs; `stopped` is the partialReason of a run stopped early"""

    cases: tuple[CaseRuns, ...]
    stopped: str | None


def settings_of(root: Path, path: CasePath) -> Settings:
    """The case's turn limit and its graders' files, from the suite under root; ShipmillError when
    the suite holds no such case or can't read it, since explain then can't tell an early stop"""
    case = CaseFolder(root, path)
    if not case.exists:
        raise ShipmillError(
            f"{path.folder}: no case in the suite at {root}; explain a run in the checkout whose evals/ ran it"
        )
    try:
        return case.settings()
    except Unread as exc:
        raise ShipmillError(f"{path.folder}: {exc}") from None


def runs_of(file: ResultFile) -> Explained:
    """A runner's aggregate-result.json: every case and run, a partial one's too; ShipmillError
    naming the file and the fault when it is missing or malformed"""
    fail = failing(str(file.path))
    result = parse(file.text(), fail)
    cases = tuple(
        CaseRuns(case.path, tuple(_run(run, n, f"{case.path}: run {n}", fail) for n, run in enumerate(case.runs, 1)))
        for case in result.cases
    )
    return Explained(cases, result.stopped)


def _run(raw: object, number: int, where: str, fail: Fail) -> Run:
    if not isinstance(raw, dict):
        raise fail(f"{where} is an object with its grader results")
    error = raw.get("error")
    if error is not None and not isinstance(error, str):
        raise fail(f"{where}: error is text or null; got {error!r}")
    trace = raw.get("tracePath")
    if trace is not None and not isinstance(trace, str):
        raise fail(f"{where}: tracePath is a path or null; got {trace!r}")
    numbers: dict[str, float | None] = {}
    for key in ("turns", "costUsd", "durationSeconds"):
        value = raw.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int | float) or value < 0):
            raise fail(f"{where}: {key} is a number from 0; got {value!r}")
        numbers[key] = None if value is None else float(value)
    grades: list[Grade] = []
    listed = raw.get("graders", [])
    if not isinstance(listed, list):
        raise fail(f"{where}: graders is a list of grader results; got {listed!r}")
    for n, grader in enumerate(listed, 1):
        at = f"{where}: grader {n}"
        if not isinstance(grader, dict) or not isinstance(grader.get("name"), str) or not grader["name"]:
            raise fail(f"{at} is an object with a non-empty name")
        passed, scored = grader.get("passed"), grader.get("scored", True)
        if not isinstance(passed, bool) or not isinstance(scored, bool):
            raise fail(f"{at}: passed and scored are true or false; got {passed!r}, {scored!r}")
        explanation = grader.get("explanation")
        if explanation is not None and not isinstance(explanation, str):
            raise fail(f"{at}: explanation is text; got {explanation!r}")
        grades.append(Grade(grader["name"], passed, scored, explanation or ""))
    # an errored, aborted, or half-graded run fails before its graders are read (S-025-9)
    errored = error is not None or raw.get("aborted") is True or raw.get("skippedPaidGraders") is True
    passed_run = False if errored else run_passed(raw, where, fail)
    return Run(
        number,
        passed_run,
        error,
        raw.get("aborted") is True,
        raw.get("skippedPaidGraders") is True,
        numbers["turns"],
        numbers["costUsd"],
        numbers["durationSeconds"],
        trace,
        tuple(grades),
    )


def markdown_of(result: Explained, traces: Path | None, root: Path) -> str:
    """The Markdown section for the job summary: one entry per case with a failed run, each
    failed run's verdict and why, its error, failed graders, turns, cost, duration, and the
    last assistant message of its trace; a missing or unreadable trace is said on its line.
    Each failed case's facts come from the suite under root (ShipmillError without the case)"""
    ran = [c for c in result.cases if c.runs]
    failing = [c for c in ran if c.failed]
    lines: list[str] = []
    if not failing:
        lines.append(f"### evals: every case passed ({len(ran)} of {len(ran)})")
    else:
        lines += [
            f"### evals: why {len(failing)} of {len(ran)} cases did not pass",
            "",
            "Each verdict is read from the run's own files, with no model call: **harness** when the harness"
            " failed the run, **agent** when the session ran and did the wrong thing.",
        ]
    for case in failing:
        facts = settings_of(root, case.path)
        case_traces = traces / case.path.text if traces is not None else None
        logs = _gh_logs(case_traces) if case_traces is not None else None
        read = [_trace(run, case_traces) for run in case.failed]
        verdicts = [run.verdict(_stopped_early(run, facts, logs, t)) for run, t in zip(case.failed, read, strict=True)]
        harness = any(v is Verdict.HARNESS for v, _ in verdicts) or bool(logs and logs.misses)
        passed = len(case.runs) - len(case.failed)
        lines += [
            "",
            f"#### {case.path}: {Verdict.HARNESS if harness else Verdict.AGENT}, {passed}/{len(case.runs)} runs passed",
            "",
        ]
        for run, (verdict, why), trace in zip(case.failed, verdicts, read, strict=True):
            lines.append(f"- Run {run.number}: **{verdict}**, {why}. {_spent(run)}")
            if run.error:
                lines.append(f"  - error: {_line(run.error)}")
            for grade in run.failed_grades:
                scored = "" if grade.scored else " (not scored)"
                lines.append(f"  - grader {grade.name} failed{scored}: {_line(grade.explanation) or 'no explanation'}")
            lines.append("  - " + trace.said)
        if logs is not None:
            lines.append(f"- gh.jsonl: {logs}")
    not_run = [c for c in result.cases if not c.runs]
    if not_run:
        lines += ["", f"Not run, the run stopped first ({result.stopped}): {', '.join(str(c.path) for c in not_run)}"]
    return "\n".join(lines) + "\n"


def _spent(run: Run) -> str:
    turns = "turns unknown" if run.turns is None else f"{run.turns:g} turns"
    cost = "cost unknown" if run.cost is None else f"{run.cost:.2f} USD"
    seconds = "duration unknown" if run.seconds is None else f"{run.seconds:g} s"
    return f"{turns}, {cost}, {seconds}"


def _line(text: str) -> str:
    """Text on one line, cut to SHOWN characters"""
    flat = " ".join(text.split())
    return flat if len(flat) <= SHOWN else flat[: SHOWN - 1] + "…"


@dataclass(frozen=True, slots=True)
class _Trace:
    """A run's trace as explain reads it: its entries, or None when there is no readable one,
    and the line it shows: the last assistant text, or why there is none"""

    entries: tuple[object, ...] | None
    said: str


def _trace(run: Run, case_traces: Path | None) -> _Trace:
    if case_traces is not None:
        trace = case_traces / f"run-{run.number}.jsonl"
        if not trace.is_file():
            return _Trace(None, "trace: none in --traces for this run")
    elif run.trace is None:
        return _Trace(None, "trace: the run names no tracePath")
    else:
        trace = Path(run.trace)
        if not trace.is_file():
            return _Trace(None, f"trace: {trace} is missing")
    try:
        text = trace.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return _Trace(None, f"trace: {trace.name} is not UTF-8")
    entries: list[object] = []
    last: str | None = None
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            return _Trace(None, f"trace: line {number} of {trace.name} is not JSON")
        entries.append(entry)
        said = _assistant_text(entry)
        if said:
            last = said
    if last is None:
        return _Trace(tuple(entries), f"trace: {trace.name} holds no assistant text")
    return _Trace(tuple(entries), f"last message: {_line(last)}")


def _stopped_early(run: Run, facts: Settings, logs: _GhLogs | None, trace: _Trace) -> bool:
    """Whether the run ended within EARLY_STOP of its case's max_turns having written nothing
    a grader reads: its case's gh logs, each one readable, hold no write, and its trace names no
    other file its graders read. Without the logs or, for such a file, the trace, a write can't
    be ruled out, so it didn't stop early. The logs are the case's, one per workspace, so a
    write in any of them counts for every run"""
    if run.turns is None or Fraction(run.turns) > facts.max_turns * EARLY_STOP:
        return False
    if logs is None or not logs.logs or logs.writes or logs.unread:
        return False
    others = facts.targets - {GH_LOG}
    if not others:
        return True
    if trace.entries is None:
        return False
    return not any(_names(entry, target) for entry in trace.entries for target in others)


def _names(entry: object, target: PurePosixPath) -> bool:
    """Whether an assistant entry calls a tool whose input names the file"""
    if not isinstance(entry, dict) or entry.get("type") != "assistant":
        return False
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return False
    return any(
        isinstance(b, dict) and b.get("type") == "tool_use" and target.as_posix() in json.dumps(b.get("input"))
        for b in content
    )


def _assistant_text(entry: object) -> str:
    if not isinstance(entry, dict) or entry.get("type") != "assistant":
        return ""
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    texts = [
        b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
    ]
    return "\n".join(texts)


@dataclass(frozen=True, slots=True)
class _GhLogs:
    logs: int
    misses: int
    writes: int
    first: str | None  # the first miss's call
    unread: tuple[str, ...]  # a log's line that isn't a JSON object

    def __str__(self) -> str:
        if not self.logs:
            return "no log in --traces"
        plural = "log" if self.logs == 1 else "logs"
        said = f"{self.misses} miss{'' if self.misses == 1 else 'es'} in {self.logs} {plural}"
        if self.first is not None:
            said += f", the first `{self.first}`"
        if self.unread:
            said += f"; unreadable: {', '.join(self.unread)}"
        return said


def _gh_logs(case_traces: Path) -> _GhLogs:
    files = sorted(case_traces.glob("gh-*.jsonl")) if case_traces.is_dir() else []
    misses = writes = 0
    first: str | None = None
    unread: list[str] = []
    for file in files:
        try:
            text = file.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            unread.append(f"{file.name} is not UTF-8")
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                unread.append(f"{file.name} line {number}")
                continue
            if not isinstance(entry, dict):
                unread.append(f"{file.name} line {number}")
                continue
            if entry.get("kind") == "write":
                writes += 1
            if entry.get("kind") == "miss":
                misses += 1
                args = entry.get("args")
                if first is None and isinstance(args, list):
                    first = _line("gh " + " ".join(str(a) for a in args)).replace("`", "'")
    return _GhLogs(len(files), misses, writes, first, tuple(unread))


def read(result: Path, traces: Path | None, root: Path) -> EvalsExplain:
    if traces is not None and not traces.is_dir():
        raise ShipmillError(f"--traces {traces}: no such directory")
    return EvalsExplain(NAME, markdown_of(runs_of(ResultFile(result)), traces, root))


def run(argv: Sequence[str]) -> EvalsExplain:
    parser = arguments(NAME, f"Print {HELP}. It prints the Markdown itself unless --json is given.")
    parser.add_argument("--result", type=Path, required=True, help="the run's aggregate-result.json")
    parser.add_argument(
        "--traces",
        type=Path,
        help="the run's traces as the evals workflow copies them, <case>/run-<n>.jsonl and <case>/gh-*.jsonl"
        " (default: each run's tracePath, and no gh.jsonl)",
    )
    args = parser.parse_args(argv)
    return read(args.result, args.traces, args.repo)
