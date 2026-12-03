"""What a fake gh does with --include (#2119, S-011-21): gh_call.py runs a single-page `gh api`
read with it and takes the status line and headers off stdout, so a fake that prints the body
alone answers as gh would with no header block. A fake drops the flag before it matches or
logs its arguments, so its answers and the calls a test reads stay as they were"""

from collections.abc import Sequence

INCLUDE = "--include"

# a fake gh script's arguments without --include, for the text of a Python fake that imports sys
ARGS = "[a for a in sys.argv[1:] if a != '--include']"

# the same for a sh fake, before it reads "$@"
SH_DROP = 'for a do shift; [ "$a" = --include ] || set -- "$@" "$a"; done\n'


def without_include(args: Sequence[str]) -> list[str]:
    """A recorded call's arguments without --include"""
    return [a for a in args if a != INCLUDE]
