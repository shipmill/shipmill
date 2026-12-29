"""`shipmill spec open`: open a spec's pull request, naming its feature issue"""

from collections.abc import Sequence
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, body_of, desk, item_number
from shipmill.forge.spec_hub import SpecHub
from shipmill.host.spec_tree import SpecTree
from shipmill.ops.spec_open import NAME, SpecOpen, SpecOpened, spec_open

HELP = "push spec/NNN-<slug>, open its pull request, and hold the feature issue on it"


def run(argv: Sequence[str], at: At[object] = desk) -> ops.Effect[SpecOpened]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    add = parser.add_argument
    add("path", metavar="docs/specs/NNN-<slug>.md", help="the spec file, relative to the repo's root")
    add("--issue", type=item_number, metavar="N", help="its feature issue: the maintainer's or an accepted opportunity")
    add(
        "--with",
        dest="with_paths",
        action="append",
        default=[],
        metavar="PATH",
        help="another file for the same commit, such as docs/decisions/D-7.md (repeatable)",
    )
    add("--body-file", type=Path, metavar="FILE", help="text for the body, after its `Spec for #N` line")
    add(
        "--session",
        metavar="UUID|none",
        help="outside a gate session, the pull request's origin (spec 119): your Claude Code session's id writes "
        "Shipmill-Origin: steered, none writes hand; required there, refused in a gate session",
    )
    args = parser.parse_args(argv)
    given = SpecOpen(
        path=args.path,
        issue=args.issue,
        session=args.session,
        with_paths=tuple(args.with_paths),
        body="" if args.body_file is None else body_of(args.body_file, "S-053-2"),
    )
    here = at(args.repo, NAME, write=True)
    return here.carry(lambda: spec_open(SpecHub(here.writer), SpecTree(here.top), given, here.writer.environ))
