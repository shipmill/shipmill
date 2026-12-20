"""A moved script's main, or the CLI's, called in this process and read as its process's run (#3141)"""

import subprocess
import sys
from collections.abc import Callable

from shipmill import cli, operations, script_commands, thread_output
from shipmill.errors import ReleaseError
from shipmill.leaks import LeakRefused
from shipmill.state import watch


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
