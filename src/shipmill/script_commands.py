"""Spec 148: each skill script as a command of the CLI, `shipmill script <name>`, its stem with - for _. The
state readers, `shipmill state <name>`, are commands of `shipmill.commands` (spec 169, spec 175).

Every script's logic is a package module since spec 148's slice 7 (S-148-9, MOVED): a command
calls that module's main in process with every argument after the name untouched, so its --help
is the script's usage, and returns its exit code as the interpreter would; it loads and runs no
file. The CLI hands a command here before argparse reads a word of it."""

import importlib
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

SCRIPT = "script"

# Each command and its script under skills/ (S-148-1), but the ones that moved to shipmill.commands
# (spec 169); a test holds both to skills/*/scripts/*.py
COMMANDS: Mapping[str, Mapping[str, Path]] = {
    SCRIPT: {
        "gh-call": Path("github-ship-watch/scripts/gh_call.py"),
    },
}

# Each command's package module, which its script's logic moved into (spec 148, "Where the code
# goes"): the command calls its main in process, with the words after its name, and loads no
# file; a test holds its names to COMMANDS' (S-148-9)
MOVED: Mapping[str, Mapping[str, str]] = {
    SCRIPT: {
        "gh-call": "shipmill.scripts.gh_call",
    },
}

HELP = {
    SCRIPT: "run another skill script by its name, its file's stem with - for _, such as chains or specs check,"
    " with its arguments (spec 148)",
}


def split(argv: Sequence[str]) -> tuple[str, list[str]] | None:
    """The group and the words after it when argv starts with `script`; else None, and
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
