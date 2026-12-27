"""`shipmill script specs new`: the next spec's file, written from the folder's TEMPLATE.md or the built-in one
(spec 013)"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.host.spec_folder import DEFAULT_DIR, SpecFolder
from shipmill.ops import spec_new

NAME = "script specs new"
HELP = "write the next spec from the template"


@dataclass(frozen=True, slots=True)
class Written(ops.Result):
    """The new spec's file"""

    path: str


def run(argv: Sequence[str]) -> Written:
    parser = arguments(NAME, f"{HELP.capitalize()}, and print its path.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="the specs folder (default: docs/specs)")
    parser.add_argument("--title", help="the spec's title (default: from the slug)")
    parser.add_argument("slug", metavar="SLUG")
    args = parser.parse_args(argv)
    return Written(NAME, str(spec_new.new(SpecFolder(args.repo, args.dir), args.slug, args.title)))
