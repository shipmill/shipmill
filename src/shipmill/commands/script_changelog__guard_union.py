"""`shipmill script changelog-guard union`: a conflicted list, both sides kept"""

from collections.abc import Sequence
from pathlib import Path

from shipmill.commands import arguments
from shipmill.host.changelog_file import ChangelogFile
from shipmill.ops import changelog_guard
from shipmill.ops.changelog_guard import Guarded

NAME = "script changelog-guard union"
HELP = "resolve a file's conflict blocks by keeping both sides"
ERRORS_AS_LINES = True
ABOUT = (
    "Resolve conflict blocks by keeping both sides, ours first, with a blank line between a heading and the other"
    " side. Exit 1 with no conflict block, 2 on malformed markers."
)


def run(argv: Sequence[str]) -> Guarded:
    parser = arguments(NAME, ABOUT, checkout=False)
    parser.add_argument("file", type=Path, help="the conflicted file")
    return changelog_guard.union(ChangelogFile.at(parser.parse_args(argv).file))
