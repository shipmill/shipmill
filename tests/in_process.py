"""A moved script's main, or the CLI's, called in this process and read as its process's run (#3141)"""

import datetime as dt
import re
import subprocess
import sys
import traceback
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from shipmill import cli, script_commands
from shipmill.commands import state_triage
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_rules
from shipmill.domain.leaks import LeakRefused
from shipmill.forge import gh_call as forge_gh_call
from shipmill.forge import triage_ahead, triage_facts
from shipmill.host import thread_output
from shipmill.ops import refusal

from .triage_out import triage_lines

# what a stand-in gh prints for its arguments, a newline after it as print writes one; a failure
# raises GhFailed
Answer = Callable[[list[str]], str]


def script_run(program: str, main: Callable[[list[str]], int], *words: str) -> subprocess.CompletedProcess[str]:
    """main on words, named program as its process was: its exit code, stdout and stderr as the
    process returned them, a SystemExit read as the interpreter exits with it (argparse's 2)"""
    return main_in_process(program, main, list(words))


def main_in_process(
    program: str, main: Callable[[list[str]], int], words: list[str]
) -> subprocess.CompletedProcess[str]:
    """script_run on a list of words; any other exception is its traceback on stderr with exit 1, as the
    child died with it. Only this thread's output is taken"""
    with thread_output.captured() as (out, err):
        try:
            code = main(words)
        except SystemExit as exc:
            code = script_commands.exit_code(exc.code)
        except Exception:  # noqa: BLE001 - the child's uncaught error: its traceback and exit 1
            traceback.print_exc()
            code = 1
    return subprocess.CompletedProcess([program, *words], code, out.getvalue(), err.getvalue())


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
        except refusal.Refused as exc:
            for line in exc.lines():
                print(f"shipmill: {line}", file=sys.stderr)
            code = 2
        except ShipmillError as exc:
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


def triage_run(
    cwd: Path | None, execute: Callable[[list[str]], subprocess.CompletedProcess[str]] | None, *words: str
) -> subprocess.CompletedProcess[str]:
    """`shipmill state triage <words>` reading the checkout cwd, its gh and uvx run by execute, in this
    process (#3141), as its old readers take it: a JSON line per row and the notes on stderr;
    test_script_commands runs the script as a process"""
    with forge_gh_call.executing(execute):
        return triage_lines(cwd, words)


def triage_main(
    words: Sequence[str],
    cwd: Path | None = None,
    execute: Callable[[list[str]], subprocess.CompletedProcess[str]] | None = None,
) -> int:
    """triage_run with its output printed, for a test that captures it: its exit code"""
    ran = triage_run(cwd, execute, *words)
    sys.stdout.write(ran.stdout)
    sys.stderr.write(ran.stderr)
    return ran.returncode


def keep_facts(
    nodes: Sequence[dict[str, Any]],
    repo: tuple[str, str],
    now: dt.datetime,
    checkout: Path,
    bot_login: str | None = None,
) -> None:
    """The issues' facts written to the checkout's item cache at now, as the triage read writes those
    of the issues it read in full"""
    asked = state_triage.Asked("/".join(repo), item_rules.Setup("Triage:", "postponed", bot_login), re.compile("v"))
    facts = {n["number"]: triage_facts.readable_facts(n, repo, bot_login) for n in nodes}
    with ThreadPoolExecutor(max_workers=1) as pool:
        run = state_triage.Run(asked, checkout, now, triage_ahead.Ahead(forge_gh_call.run, pool))
        run.keep_facts(nodes, facts)
    assert run.notes == []
