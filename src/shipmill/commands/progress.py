"""`shipmill progress`: write an item's one status comment"""

import datetime as dt
import functools
from collections.abc import Callable, Sequence
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, Desk, desk, item_number
from shipmill.commands.items_show import Host, ReadSettings, Sources, live
from shipmill.domain.items.graph import ItemGraph
from shipmill.domain.reference import ItemRef
from shipmill.ops.progress import NAME, Progress, ProgressHub, StatusRecorded, progress

HELP = "write an item's one status comment, creating it once and editing it after"
OWN_TEXT = True

type Holds = Callable[[Desk[ProgressHub], int], ItemGraph]


def held_by(here: Desk[ProgressHub], number: int) -> ItemGraph:
    """The item's graph read from GitHub now, by the settings of `origin/HEAD`"""
    found = here.settings()
    settings = ReadSettings() if found is None else ReadSettings.of(found)
    return live(Sources.of(Host.now()), settings, here.top, ItemRef(here.repo, number), None)


def run(argv: Sequence[str], at: At[ProgressHub] = desk, holds: Holds = held_by) -> ops.Effect[StatusRecorded]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.", own_text=True)
    parser.add_argument("number", type=item_number, help="the issue or pull request")
    text = parser.add_mutually_exclusive_group(required=True)
    text.add_argument("--body-file", metavar="FILE", type=Path, help="the progress text, read from FILE")
    text.add_argument("--text", help="the progress text")
    parser.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
    parser.add_argument(
        "--holds",
        action="store_true",
        help="end with what still holds the item, each with its state, holder and needs, read live from GitHub",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the comment; write nothing")
    args = parser.parse_args(argv)
    given = args.text if args.body_file is None else body_of(args.body_file)
    here = at(args.repo, NAME, write=not args.dry_run, repo=args.item_repo)
    read = functools.partial(holds, here, args.number) if args.holds else None
    wanted = Progress(number=args.number, text=given, holds=read, dry_run=args.dry_run)
    return here.carry(lambda: progress(here.hub, wanted, dt.datetime.now(dt.UTC)))


def body_of(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"--body-file {path} can't be read: {exc}", rule="S-147-2") from None
