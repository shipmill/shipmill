"""`shipmill sync`: a stable release made off main brought into the checkout of main, by hand. `land` does
the same itself; this finishes a release whose sync did not reach main"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.release.version import Version
from shipmill.host import checkout
from shipmill.host.git import Git
from shipmill.host.release_files import ReleaseFiles
from shipmill.ops import stamp

NAME = "sync"
HELP = "bring a stable release made off main into the checkout of main"
ERRORS_AS_LINES = True


@dataclass(frozen=True, slots=True)
class Synced(ops.Result):
    """`changed`: the files it wrote or deleted. It commits nothing"""

    changed: tuple[str, ...]


def run(argv: Sequence[str]) -> Synced:
    parser = arguments(NAME, "Bring a stable release made off main into the checkout of main. It commits nothing.")
    parser.add_argument("--version", required=True, type=Version.parse)
    parser.add_argument("--date", type=dt.date.fromisoformat, help="YYYY-MM-DD (default: today, UTC)")
    args = parser.parse_args(argv)
    top = checkout.top(args.repo)
    policy = checkout.required(top)
    git = Git(top)
    files = ReleaseFiles(git, policy)
    released = files.text_at(args.version.tag, policy.changelog)
    newest = all(t.version <= args.version for t in git.tags() if t.version.is_stable)
    date = args.date or dt.datetime.now(dt.UTC).date()
    return Synced(NAME, tuple(stamp.sync(files, policy, args.version, released, date, newest)))
