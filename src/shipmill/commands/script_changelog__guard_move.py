"""`shipmill script changelog-guard move`: the entries a rebase left in a released section, moved back"""

from collections.abc import Sequence
from pathlib import Path

from shipmill.commands import arguments
from shipmill.host.changelog_file import ChangelogFile
from shipmill.ops import changelog_guard
from shipmill.ops.changelog_guard import Guarded

NAME = "script changelog-guard move"
HELP = "move CHANGELOG entries added in a released section under Unreleased"
ERRORS_AS_LINES = True
ABOUT = (
    "Move entries added since REF that sit in a released section under Unreleased, each under its own ### heading,"
    " created in Keep a Changelog order if missing; an entry right under a ## heading goes under the nearest ###"
    " heading above it. Exit 1 with nothing to move, 2 on what must be moved by hand."
)


def run(argv: Sequence[str]) -> Guarded:
    parser = arguments(NAME, ABOUT, checkout=False)
    parser.add_argument("--base", required=True, metavar="REF", help="ref to compare with, e.g. origin/main")
    parser.add_argument("--file", default="CHANGELOG.md", type=Path, help="default CHANGELOG.md")
    args = parser.parse_args(argv)
    return changelog_guard.move(ChangelogFile.at(args.file), args.base)
