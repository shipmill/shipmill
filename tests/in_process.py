"""A moved script's main called in this process, read as its process's run (#3141)"""

import subprocess
from collections.abc import Callable, Sequence

from shipmill.state import watch


def script_run(program: str, main: Callable[[list[str]], int], *words: str) -> subprocess.CompletedProcess[str]:
    """main on words, named program as its process was: its exit code, stdout and stderr as the
    process returned them, a SystemExit read as the interpreter exits with it (argparse's 2)"""
    return watch.main_in_process(program, main, list(words))


def words(args: Sequence[object]) -> list[str]:
    """args as the command line's words"""
    return [str(arg) for arg in args]
