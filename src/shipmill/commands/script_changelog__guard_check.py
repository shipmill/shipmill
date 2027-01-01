"""`shipmill script changelog-guard check`: whether every line added to the CHANGELOG since a base sits
under Unreleased, and with [changelog] fragments set (spec 013) in a fragment that reads"""

from collections.abc import Sequence
from pathlib import Path

from shipmill.commands import arguments
from shipmill.host.changelog_file import ChangelogFile
from shipmill.ops import changelog_guard
from shipmill.ops.changelog_guard import Guarded

NAME = "script changelog-guard check"
HELP = "exit 1 naming each CHANGELOG line or fragment that is in the wrong place or doesn't read"
ERRORS_AS_LINES = True
ABOUT = (
    "Exit 1 if lines added or removed since REF fall outside Unreleased, or if Unreleased has a bullet with no"
    " ### heading or the same ### heading twice. When .github/shipmill.toml sets [changelog] fragments, also on a"
    " line added under Unreleased (the entry goes in a fragment) and on a fragment added or changed since REF that"
    " fails to read, and on a test file added or changed since REF that names a fragment in the tree, since the"
    ' stable release folds the fragments before its CI runs. When [bump] from = "headings" sets a major list,'
    " also on an entry whose text starts with Breaking under a ### heading major doesn't list. Exit 2 on bad input."
)


def run(argv: Sequence[str]) -> Guarded:
    parser = arguments(NAME, ABOUT, checkout=False)
    parser.add_argument("--base", required=True, metavar="REF", help="ref to compare with, e.g. origin/main")
    parser.add_argument("--file", default="CHANGELOG.md", type=Path, help="default CHANGELOG.md")
    parser.add_argument("--allow-released-edits", action="store_true", help="allow removed lines in released sections")
    args = parser.parse_args(argv)
    return changelog_guard.check(ChangelogFile.at(args.file), args.base, allow_released_edits=args.allow_released_edits)
