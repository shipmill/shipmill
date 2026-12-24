"""Spec 148: each skill script as a command of the CLI, `shipmill state <name>` for the five state
readers and `shipmill script <name>` for every other script, its stem with - for _.

Every script's logic is a package module since spec 148's slice 7 (S-148-9, MOVED): a command
calls that module's main in process with every argument after the name untouched, so its --help
is the script's usage, and returns its exit code as the interpreter would; it loads and runs no
file. The CLI hands a command here before argparse reads a word of it."""

import importlib
import json
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

STATE = "state"
SCRIPT = "script"

# Each command and its script under skills/ (S-148-1), but the ones that moved to shipmill.commands
# (spec 169); a test holds both to skills/*/scripts/*.py
COMMANDS: Mapping[str, Mapping[str, Path]] = {
    STATE: {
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
        "test-proof": Path("github-pr-triage/scripts/test_proof.py"),
        "fleet": Path("github-ship-watch/scripts/fleet.py"),
        "gh-call": Path("github-ship-watch/scripts/gh_call.py"),
        "precheck": Path("github-ship-watch/scripts/precheck.py"),
    },
}

# Each command's package module, which its script's logic moved into (spec 148, "Where the code
# goes"): the command calls its main in process, with the words after its name, and loads no
# file; a test holds its names to COMMANDS' (S-148-9)
MOVED: Mapping[str, Mapping[str, str]] = {
    STATE: {
        "setup": "shipmill.state.setup",
    },
    SCRIPT: {
        "decisions": "shipmill.scripts.decisions",
        "gh-call": "shipmill.scripts.gh_call",
        "fleet": "shipmill.scripts.fleet",
        "chains": "shipmill.scripts.chains",
        "precheck": "shipmill.scripts.precheck",
        "suite-lock": "shipmill.scripts.suite_lock",
        "specs": "shipmill.scripts.specs",
        # github-pr-triage's (S-148-9)
        "base-red": "shipmill.scripts.base_red",
        "changelog-guard": "shipmill.scripts.changelog_guard",
        "failed-tests": "shipmill.scripts.failed_tests",
        "landed": "shipmill.scripts.landed",
        "pr-gate": "shipmill.scripts.pr_gate",
        "release-ready": "shipmill.scripts.release_ready",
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


def run(group: str, words: Sequence[str]) -> int:
    """Run the module of the script the first word names with the rest, in process, and return
    its exit code as the interpreter would: SystemExit's int, 0 for None, and 1 for any other
    value, printed to stderr"""
    named = COMMANDS[group]
    if not words or words[0] in ("-h", "--help"):
        print(usage(group), file=sys.stdout if words else sys.stderr)
        return 0 if words else 2
    name, *passed = words
    if name not in named:
        print(f"{usage(group)}\nshipmill {group}: no command {name!r}", file=sys.stderr)
        return 2
    return moved(MOVED[group][name], passed)


# A command run in a child process that imports the package this one is in (S-148-9), for a
# caller whose read runs in another folder or environment, as the script ran as a child before:
# no path to a script, the package's own folder first, and -P so the child's folder shadows no module
CHILD_BOOT = (
    "import sys; sys.path.insert(0, sys.argv.pop(1)); sys.argv[0] = 'shipmill'; "  # its caller in the call ledger
    "from shipmill import script_commands; "
    "sys.exit(script_commands.run_child(sys.argv[1:]))"
)
PACKAGE_ROOT = str(Path(__file__).resolve().parents[1])  # the folder holding the shipmill package


def child(group: str, name: str) -> tuple[str, ...]:
    """`shipmill <group> <name>` in a child of this interpreter, its arguments to follow"""
    return (sys.executable, "-P", "-c", CHILD_BOOT, PACKAGE_ROOT, group, name)


def run_child(argv: Sequence[str]) -> int:
    """What a child runs: a command that moved to shipmill.commands by its own runner, without the
    old CLI, and any other as `run` does"""
    from shipmill import commands  # here: a caller that starts no child never loads the parser

    found = commands.find(argv)
    if found is None:
        return run(argv[0], argv[1:])
    from shipmill.commands import entry

    return entry.execute(found, sys.stdout, sys.stderr)


def child_failure(ran: subprocess.CompletedProcess[str]) -> str:
    """Why a child failed: a moved command's refusals, which it prints as JSON on stdout (O-2), each
    with its fix, else what the child wrote on stderr, or for refusals of another shape its stdout"""
    try:
        answer = json.loads(ran.stdout)
    except ValueError:
        answer = None
    refusals = answer.get("refusals") if isinstance(answer, dict) else None
    if not refusals:
        return (ran.stderr or "").strip()
    if not isinstance(refusals, list) or not all(isinstance(r, dict) and r.get("message") for r in refusals):
        return ((ran.stderr or "").strip() or ran.stdout.strip())[-500:]
    return "; ".join(str(text) for refusal in refusals for text in (refusal["message"], refusal.get("fix")) if text)


def watched(ran: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """`shipmill state watch --json`'s run (spec 169, S-169-30) as its readers take one: stdout a JSON line per
    row, stderr the notes and what the child wrote there; a run that gave no result, or an answer of another
    shape, exits 2 (an unexpected failure's 1 is no answer), why on the last line of its stderr"""
    try:
        answer = json.loads(ran.stdout)
    except ValueError:
        answer = None
    if ran.returncode not in (0, 1) or not isinstance(answer, dict) or not whole_watch(answer):
        printed = f"it printed {ran.stdout[:200]!r}, not its result" if ran.stdout.strip() else "it printed no result"
        said = gave_no_result(ran) or not ran.stderr.strip()
        why = f"error: {child_failure(ran) if gave_no_result(ran) else printed}\n" if said else ""
        return subprocess.CompletedProcess(ran.args, max(ran.returncode, 2), "", ran.stderr + why)
    out = "".join(f"{json.dumps(row)}\n" for row in answer["rows"])
    notes = "".join(f"{note}\n" for note in answer["notes"])
    return subprocess.CompletedProcess(ran.args, ran.returncode, out, notes + ran.stderr)


def whole_watch(answer: Mapping[str, object]) -> bool:
    """Whether the object is the watch's result, so another is refused, never read as nothing found"""
    rows, notes = answer.get("rows"), answer.get("notes")
    return (
        answer.get("ok") is True
        and isinstance(rows, list)
        and all(isinstance(row, dict) and {"state", "subject", "detail", "agent"} <= set(row) for row in rows)
        and isinstance(notes, list)
    )


def gave_no_result(ran: subprocess.CompletedProcess[str]) -> bool:
    """Whether a child printed a moved command's failure, one object whose `ok` is false (O-1): an
    unexpected failure exits 1, as a report with an action row does, so its stdout is no answer.
    Any other output, a script's JSON line per row among it, says nothing of the kind"""
    try:
        answer = json.loads(ran.stdout)
    except ValueError:
        return False
    return isinstance(answer, dict) and answer.get("ok") is False


def moved(module: str, passed: Sequence[str]) -> int:
    """A moved script's command: its module's main called with the words, and its exit code as
    run() returns a script's"""
    main: Callable[[Sequence[str]], int] = importlib.import_module(module).main
    try:
        return main(list(passed))
    except SystemExit as exc:
        return exit_code(exc.code)


TRENDS_SCRIPT = Path("github-ship-watch/scripts/trends.py")
"""`script trends`' script under skills/, which a DRIFT row's fix names for a person to run"""


def exit_code(code: object) -> int:
    """SystemExit's code as the interpreter exits with it"""
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    print(code, file=sys.stderr)
    return 1
