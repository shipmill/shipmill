"""`shipmill script specs new`: the next spec's file, written from the folder's TEMPLATE.md or the built-in one
(spec 013), its number reserved on GitHub (spec 177)"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, desk
from shipmill.forge.id_refs import IdRefs
from shipmill.host.line_files import within
from shipmill.host.spec_folder import DEFAULT_DIR, SpecFolder
from shipmill.ops import spec_new
from shipmill.ops.ids import UNRESERVED, UNRESERVED_HELP, Counted, InUse, Places, Reserving

NAME = "script specs new"
HELP = "write the next spec from the template"


@dataclass(frozen=True, slots=True)
class Written(ops.Result):
    """The new spec's file, and whether its number is reserved on GitHub"""

    path: str
    reserved: bool


def run(argv: Sequence[str], at: At[object] = desk) -> Written:
    parser = arguments(NAME, f"{HELP.capitalize()}, and print its path.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="the specs folder (default: docs/specs)")
    parser.add_argument("--title", help="the spec's title (default: from the slug)")
    parser.add_argument("slug", metavar="SLUG")
    parser.add_argument(UNRESERVED, action="store_true", help=UNRESERVED_HELP)
    args = parser.parse_args(argv)

    def connect() -> InUse:
        here = at(args.repo, NAME, write=True)
        return InUse(
            IdRefs(here.top, here.writer, work=True), Places().beside(specs=(within(here.top, args.repo / args.dir),))
        )

    folder = SpecFolder(args.repo, args.dir)
    found = spec_new.new(folder, args.slug, args.title, Counted() if args.unreserved else Reserving(connect))
    return Written(NAME, str(found.path), found.reserved)
