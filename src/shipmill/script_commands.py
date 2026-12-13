"""Spec 148: each skill script as a command of the CLI, `shipmill state <name>` for the five state
readers and `shipmill script <name>` for every other script, its stem with - for _.

A command runs its script in process from the package's own skills/ (skills_dir()), as __main__,
with sys.argv its path and every argument after the name untouched, so its --help is the script's
usage, and returns the script's exit code. A script whose logic moved into the package (MOVED)
has its command call that module's main in process instead. The CLI hands a command here before
argparse reads a word of it."""

import importlib
import runpy
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from shipmill.bundle import skills_dir

STATE = "state"
SCRIPT = "script"

# Each command and its script under skills/ (S-148-1); a test holds it to skills/*/scripts/*.py
COMMANDS: Mapping[str, Mapping[str, Path]] = {
    STATE: {
        "triage": Path("github-issue-triage/scripts/triage_state.py"),
        "upstream": Path("github-issue-triage/scripts/upstream_state.py"),
        "watch": Path("github-ship-watch/scripts/watch_state.py"),
        "intake": Path("product-intake/scripts/intake_state.py"),
        "setup": Path("shipmill-setup/scripts/setup_state.py"),
    },
    SCRIPT: {
        "chains": Path("github-issue-triage/scripts/chains.py"),
        "decisions": Path("github-issue-triage/scripts/decisions.py"),
        "specs": Path("github-issue-triage/scripts/specs.py"),
        "suite-lock": Path("github-issue-triage/scripts/suite_lock.py"),
        "base-red": Path("github-pr-triage/scripts/base_red.py"),
        "changelog-guard": Path("github-pr-triage/scripts/changelog_guard.py"),
        "failed-tests": Path("github-pr-triage/scripts/failed_tests.py"),
        "landed": Path("github-pr-triage/scripts/landed.py"),
        "pr-gate": Path("github-pr-triage/scripts/pr_gate.py"),
        "release-ready": Path("github-pr-triage/scripts/release_ready.py"),
        "shipped": Path("github-pr-triage/scripts/shipped.py"),
        "test-proof": Path("github-pr-triage/scripts/test_proof.py"),
        "fleet": Path("github-ship-watch/scripts/fleet.py"),
        "gh-call": Path("github-ship-watch/scripts/gh_call.py"),
        "metrics": Path("github-ship-watch/scripts/metrics.py"),
        "precheck": Path("github-ship-watch/scripts/precheck.py"),
        "retro": Path("github-ship-watch/scripts/retro.py"),
        "trends": Path("github-ship-watch/scripts/trends.py"),
        "plans": Path("product-intake/scripts/plans.py"),
    },
}

# The commands whose script's logic moved into the package (spec 148, "Where the code goes"): each
# calls its module's main in process, with the words after its name, and loads no file
MOVED: Mapping[str, Mapping[str, str]] = {
    STATE: {
        "intake": "shipmill.state.intake",
        "triage": "shipmill.state.triage",
        "upstream": "shipmill.state.upstream",
        "setup": "shipmill.state.setup",
        "watch": "shipmill.state.watch",
    },
    SCRIPT: {
        "decisions": "shipmill.scripts.decisions",
        "gh-call": "shipmill.scripts.gh_call",
        "chains": "shipmill.scripts.chains",
        "metrics": "shipmill.scripts.metrics",
        "plans": "shipmill.scripts.plans",
        "precheck": "shipmill.scripts.precheck",
        "retro": "shipmill.scripts.retro",
        "suite-lock": "shipmill.scripts.suite_lock",
        "specs": "shipmill.scripts.specs",
        "trends": "shipmill.scripts.trends",
        # github-pr-triage's (S-148-9)
        "base-red": "shipmill.scripts.base_red",
        "changelog-guard": "shipmill.scripts.changelog_guard",
        "failed-tests": "shipmill.scripts.failed_tests",
        "landed": "shipmill.scripts.landed",
        "pr-gate": "shipmill.scripts.pr_gate",
        "release-ready": "shipmill.scripts.release_ready",
        "shipped": "shipmill.scripts.shipped",
        "test-proof": "shipmill.scripts.test_proof",
    },
}

HELP = {
    STATE: "run a skill's state reader: triage, upstream, watch, intake, or setup, with its arguments (spec 148)",
    SCRIPT: "run another skill script by its name, its file's stem with - for _, such as pr-gate or specs check,"
    " with its arguments (spec 148)",
}


def split(argv: Sequence[str]) -> tuple[str, list[str]] | None:
    """The group and the words after it when argv starts with `state` or `script`; else None, and
    argparse reads argv as it reads every other command"""
    if argv and argv[0] in COMMANDS:
        return argv[0], list(argv[1:])
    return None


def usage(group: str) -> str:
    return f"usage: shipmill {group} {{{','.join(COMMANDS[group])}}} [the script's arguments ...]\n\n{HELP[group]}"


def run(group: str, words: Sequence[str], skills: Path | None = None) -> int:
    """Run the script the first word names with the rest, in process, and return its exit code as
    the interpreter would: SystemExit's int, 0 for None, and 1 for any other value, printed to
    stderr; 0 when it returns. skills stands in for the package's skills/ folder"""
    named = COMMANDS[group]
    if not words or words[0] in ("-h", "--help"):
        print(usage(group), file=sys.stdout if words else sys.stderr)
        return 0 if words else 2
    name, *passed = words
    if name not in named:
        print(f"{usage(group)}\nshipmill {group}: no command {name!r}", file=sys.stderr)
        return 2
    if name in MOVED[group]:
        return moved(MOVED[group][name], passed)
    script = (skills_dir() if skills is None else skills) / named[name]
    argv, path = sys.argv, sys.path[:]
    # as `python <script>` runs it: its folder first on the path, where it imports its siblings
    sys.argv, sys.path[:0] = [str(script), *passed], [str(script.parent)]
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit as exc:
        return exit_code(exc.code)
    finally:
        sys.argv, sys.path[:] = argv, path
    return 0


def moved(module: str, passed: Sequence[str]) -> int:
    """A moved script's command: its module's main called with the words, and its exit code as
    run() returns a script's"""
    main: Callable[[Sequence[str]], int] = importlib.import_module(module).main
    try:
        return main(list(passed))
    except SystemExit as exc:
        return exit_code(exc.code)


def exit_code(code: object) -> int:
    """SystemExit's code as the interpreter exits with it"""
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    print(code, file=sys.stderr)
    return 1
