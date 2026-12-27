"""`shipmill notes`: a release's notes, read from its tag"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.release import changelog
from shipmill.domain.release.changelog import Changelog
from shipmill.domain.release.fragments import entries
from shipmill.domain.release.version import Version
from shipmill.host import checkout, fragments
from shipmill.host.git import Git
from shipmill.host.release_files import ReleaseFiles

NAME = "notes"
HELP = "print a release's notes, from its tag"
ERRORS_AS_LINES = True


@dataclass(frozen=True, slots=True)
class Notes(ops.Result):
    """`notes`: Markdown, as the GitHub release holds it"""

    notes: str


def read(root: Path, version: Version) -> Notes:
    """The notes of version's tag, in the checkout root is in: its CHANGELOG section, or for a pre-release
    what it holds beyond the last stable release before it"""
    top = checkout.top(root)
    policy = checkout.required(top)
    git = Git(top)
    log = Changelog(ReleaseFiles(git, policy).text_at(version.tag, policy.changelog), policy.style)
    since = max((t.version for t in git.tags() if t.version.is_stable and t.version < version), default=None)
    pending = [] if version.is_stable else entries(fragments.at_revision(git, policy, version.tag))
    return Notes(NAME, changelog.notes(log, version, since, pending))


def run(argv: Sequence[str]) -> Notes:
    parser = arguments(NAME, "Print a release's notes, from its tag. It writes nothing.")
    parser.add_argument("--version", required=True, type=Version.parse)
    args = parser.parse_args(argv)
    return read(args.repo, args.version)
