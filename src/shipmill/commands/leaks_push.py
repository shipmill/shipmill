"""`shipmill leaks push` (S-081-9, S-081-10): what a `git push` would send that it may not, its new
commits each read by itself and its destination ref names. The delivery hook runs it before each
push. It reads no config: the private file, the checkout's .env files and the push alone (D-94)"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.commands import arguments
from shipmill.commands.leaks_check import Here, LeaksCheck
from shipmill.domain.errors import ShipmillError
from shipmill.domain.leaks import blanked
from shipmill.forge.push import PUSH_FIX, Push, outgoing
from shipmill.forge.vet import Vet
from shipmill.forge.visibility import HostVisibility
from shipmill.gitrepo import Git
from shipmill.ops.leak_check import withheld
from shipmill.policy.private_file import Private

NAME = "leaks push"
HELP = "exit 2 naming each finding in what a `git push` would send: its new commits and ref names"


@dataclass(frozen=True, slots=True)
class LeaksPush(LeaksCheck):
    """What the push would send holds, in `leaks check`'s fields"""


def read(root: Path, push: Push, here: Here) -> LeaksPush:
    """What push, run in root's checkout, would send that is refused: a term only when the remote's
    repo is public. A check that can't finish is refused too, so no push goes unchecked"""
    git = Git(root)
    private = Private.load(here.home)
    visibility = HostVisibility(here.environ, here.capture)
    vet = Vet(private, Path(git.run("rev-parse", "--show-toplevel").strip()), visibility, here.environ)
    try:
        sent = outgoing(git, push)
        vetted = vet.read(f"shipmill {NAME}", sent.texts, sent.repo, sent.placed)
        unread = [blanked(line, vet.known()) for line in visibility.failed]
    except ShipmillError as exc:
        raise withheld(exc, vet.known()) from None
    return LeaksPush.of(NAME, vetted.destination, vetted.findings, vetted.warnings, PUSH_FIX, unread)


def run(argv: Sequence[str], here: Here | None = None) -> LeaksPush:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument(
        "--all", "--branches", dest="all_branches", action="store_true", help="the push pushes all branches"
    )
    parser.add_argument("--tags", action="store_true", help="the push pushes all tags")
    parser.add_argument("--mirror", action="store_true", help="the push mirrors every ref")
    parser.add_argument("remote", nargs="?", help="the push's remote or URL (default: git's for the current branch)")
    parser.add_argument("refspec", nargs="*", help="the push's refspecs (default: the current branch)")
    try:
        args = parser.parse_args(argv)
        push = Push(
            args.remote, tuple(args.refspec), all_branches=args.all_branches, tags=args.tags, mirror=args.mirror
        )
        return read(args.repo, push, Here.now() if here is None else here)
    except ShipmillError as exc:
        raise withheld(exc) from None
