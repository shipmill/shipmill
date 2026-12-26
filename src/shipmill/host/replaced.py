"""This process replaced by another program: a gate that runs on as the plugin's version (D-164)"""

import os
import sys


def replace_process(argv: list[str], env: dict[str, str]) -> None:
    """This process becomes argv under env, its output flushed first"""
    sys.stdout.flush()
    sys.stderr.flush()
    os.execvpe(argv[0], argv, env)
