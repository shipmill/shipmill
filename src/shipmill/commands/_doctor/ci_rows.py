"""The rows of the checks a pull request gets, and of the test command a headless session may run"""

import shlex
from collections.abc import Callable, Sequence
from pathlib import Path

from shipmill.commands._doctor.row import Row, Status
from shipmill.commands._doctor.texts import RUNS_ITSELF
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release import command_kind, required_check
from shipmill.domain.release.workflow_file import SUFFIXES, WORKFLOWS_DIR, events
from shipmill.policy.agents import Mode
from shipmill.policy.requires import FILE as CONFIG_FILE
from shipmill.policy.settings import Settings

# What a headless gate session's `uv run` starts by itself (D-82), besides [hooks] uv_run, a .py
# file, and the checkout's [project.scripts]: hooks/delivery.py's UV_RUN_PROGRAMS, which the
# package can't import; a test keeps the two equal (#2346)
UV_RUN_PROGRAMS = frozenset({"python", "python3", "pytest", "ruff", "mypy"})


_UV_RUN = ("uv", "run")


# A test runner merge_checks' table can't name, as it reads a program's arguments without options
_OPTION_RUNNERS = frozenset({("node", "--test")})


def test_words(command: command_kind.Command) -> tuple[list[str], list[str]] | None:
    """A command's words as its step writes them, and those of what it runs: the same, but for a
    package manager's script, whose command reads `<part>: <a part of the script's command>`;
    None when shlex can't split them"""
    head, sep, inner = command.text.partition(": ")
    if sep:
        words = command_kind.words_of(head)
        if words is not None and command_kind.script_of(command_kind.program_of(words)[0]) is not None:
            runs = command_kind.words_of(inner)
            return None if runs is None else (words, runs)
    words = command_kind.words_of(command.text)
    return None if words is None else (words, words)


def runs_tests(command: command_kind.Command, runs: list[str]) -> bool:
    """Whether merge_checks reads the command as tests, or it runs a runner chosen by an option"""
    if command.kind is command_kind.Kind.TESTS:
        return True
    rest = command_kind.program_of(runs)[0]
    return any(tuple(rest[:1]) == (program,) and option in rest[1:] for program, option in _OPTION_RUNNERS)


def proof_program(words: list[str]) -> str | None:
    """The program a session's `test_proof.py -- uv run <command>` asks uv run to start: the
    command's own program, or the one after its `uv run`; None for a command the headless
    allowlist runs as a call of its own (uvx, a uv command other than run)"""
    rest = list(words)
    while rest and command_kind.ASSIGNMENT.match(rest[0]):
        rest = rest[1:]
    if not rest:
        return None
    if tuple(rest[:2]) == _UV_RUN:
        after = command_kind.past_options(rest[2:], command_kind.WRAPPERS[_UV_RUN])
        return after[0] if after else None
    return None if rest[0] in RUNS_ITSELF else rest[0]


# #2712: the ci row's cause and fix, which status --item reads a parked pull request by too
NO_PR_CI = f"no workflow under {WORKFLOWS_DIR}/ runs on pull_request, pull_request_target, or merge_group"


ADD_PR_CI = "add a workflow that runs the repo's tests, type check, or lint on pull_request"


def pr_ci_row(root: Path) -> Row:
    """#2269, Q-3: a FAIL in a repo with [agents] (the caller's D-9) when no workflow under
    .github/workflows/ runs on pull_request, pull_request_target, or merge_group, since the
    merge gate reads a pull request with no checks as PENDING and agents can't land it; a
    reusable-only workflow (workflow_call) doesn't count. It reads no visibility (the leaks
    block's S-081-15 reads it only when needed), so its fix names a self-hosted runner for a
    private repo either way"""
    folder = root / WORKFLOWS_DIR
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix in SUFFIXES) if folder.is_dir() else []
    running: list[str] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            return Row(
                Status.FAIL, "ci", f"{WORKFLOWS_DIR}/{path.name} is not UTF-8 ({exc}), so its triggers can't be read"
            )
        if found := sorted(events(text) & required_check.PULL_REQUEST_EVENTS):
            running.append(f"{path.name} ({', '.join(found)})")
    if running:
        return Row(Status.PASS, "ci", f"pull-request CI: {', '.join(running)}")
    detail = (
        f"{NO_PR_CI}, so an agent's pull request gets no checks and its merge is refused (no checks: none ran"
        f" on <sha7>): {ADD_PR_CI}, on a self-hosted runner (runs-on: [self-hosted, ...]) if the repo is private"
    )
    return Row(Status.FAIL, "ci", detail)


def runner_rows(settings: Settings, jobs: Callable[[], Sequence[required_check.Reporter]]) -> list[Row]:
    """#2346: a WARN when the test command of a job that runs on pull requests, as merge_checks
    reads the workflows, runs a program a headless gate session's uv run won't start (D-82), so
    the hook refuses the session's test_proof.py call; it names the [hooks] uv_run line to add.
    Only with [agents] in headless mode, the only sessions the rule holds (D-9); a checkout
    whose workflows can't be read is a WARN naming the file"""
    agents = settings.agents
    if agents is None or agents.mode is not Mode.HEADLESS:
        return []
    try:
        found = jobs()
    except ShipmillError as exc:
        return [Row(Status.WARN, "hooks", f"uv-run can't read the test command: {exc}")]
    listed = settings.hooks.uv_run
    refused: dict[str, list[str]] = {}
    for job in found:
        for command in job.reading.commands:
            split = test_words(command)
            if split is None or not runs_tests(command, split[1]):
                continue
            program = proof_program(split[0])
            if program is None or program in UV_RUN_PROGRAMS or program in listed or program.endswith(".py"):
                continue
            shown = f"`{shlex.join(split[0])}` ({job})"
            if shown not in refused.setdefault(program, []):
                refused[program].append(shown)
    if not refused:
        return []
    commands = ", ".join(shown for shows in refused.values() for shown in shows)
    line = "uv_run = [" + ", ".join(f'"{name}"' for name in (*listed, *refused)) + "]"
    first = next(iter(refused))
    detail = (
        f"uv-run: the test command {commands} runs {', '.join(refused)}, which a headless gate session's uv run"
        f" won't start (D-82), so the hook refuses its test_proof.py -- uv run {first} ...: add {line} under"
        f" [hooks] in {CONFIG_FILE}"
    )
    return [Row(Status.WARN, "hooks", detail)]
