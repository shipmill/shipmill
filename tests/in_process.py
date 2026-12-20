"""A moved script's main, or the CLI's, called in this process and read as its process's run (#3141)"""

import functools
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from shipmill import cli, operations, script_commands, thread_output
from shipmill.errors import ReleaseError
from shipmill.leaks import LeakRefused
from shipmill.scripts import gh_call
from shipmill.state import triage, watch

# what a stand-in gh prints for its arguments, a newline after it as print writes one; a failure
# raises GhFailed
Answer = Callable[[list[str]], str]


def script_run(program: str, main: Callable[[list[str]], int], *words: str) -> subprocess.CompletedProcess[str]:
    """main on words, named program as its process was: its exit code, stdout and stderr as the
    process returned them, a SystemExit read as the interpreter exits with it (argparse's 2)"""
    return watch.main_in_process(program, main, list(words))


def cli_run(*argv: str) -> subprocess.CompletedProcess[str]:
    """`shipmill <argv>`: cli.main on argv, its refusals read as cli.run prints them and exits 2,
    a SystemExit as the interpreter exits with it; its exit code, stdout and stderr. The run()
    boundary itself stays a process in test_config::test_s003_2_a_bad_wait_key_exits_2"""
    with thread_output.captured() as (out, err):
        try:
            code = cli.main(list(argv))
        except LeakRefused as exc:
            print(exc, file=sys.stderr)
            code = 2
        except operations.Refused as exc:
            for line in exc.lines():
                print(f"shipmill: {line}", file=sys.stderr)
            code = 2
        except ReleaseError as exc:
            print(f"shipmill: {exc}", file=sys.stderr)
            code = 2
        except SystemExit as exc:
            code = script_commands.exit_code(exc.code)
    return subprocess.CompletedProcess(["shipmill", *argv], code, out.getvalue(), err.getvalue())


class GhFailed(Exception):
    """A stand-in gh's failure: its stderr, and gh's exit code 1"""


def gh_answering(answer: Answer) -> Callable[[list[str]], subprocess.CompletedProcess[str]]:
    """An execute whose gh answers by answer, as a stand-in gh on PATH printed it; any other
    program is not found, as on a PATH holding only that gh and /usr/bin and /bin"""

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[0] != "gh":
            raise FileNotFoundError(f"{cmd[0]} is not on PATH")
        try:
            out = answer(cmd[1:])
        except GhFailed as failed:
            return subprocess.CompletedProcess(cmd, 1, "", f"{failed}\n")
        return subprocess.CompletedProcess(cmd, 0, f"{out}\n", "")

    return execute


def watch_run(cwd: Path, env: Mapping[str, str], *words: str) -> subprocess.CompletedProcess[str]:
    """`watch_state.py <words>` started in cwd with env, its home env's HOME: watch.main in this
    process (#3136), every command it starts run with env and, without a folder of its own, in
    cwd; test_script_commands runs the script as a process"""
    main = functools.partial(watch.main, home=Path(env["HOME"]), cwd=cwd)
    with gh_call.environment(env):
        return script_run("watch_state.py", main, *words)


def triage_run(
    cwd: Path, execute: Callable[[list[str]], subprocess.CompletedProcess[str]], *words: str
) -> subprocess.CompletedProcess[str]:
    """`triage_state.py <words>` reading the checkout cwd, its gh and uvx run by execute: its main
    in this process (#3141); test_script_commands runs the script as a process"""
    return script_run("triage_state.py", functools.partial(triage.main, cwd=cwd, execute=execute), *words)
