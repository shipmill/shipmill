"""`shipmill project check`: file a project head's check issue and make it the head's sub-issue"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, Desk, desk, item_number
from shipmill.commands.state_intake import Asked
from shipmill.commands.state_intake import read as intake
from shipmill.domain.items.intake_shown import HeadShown
from shipmill.domain.items.relations import CheckHub
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.relation import Reach, Relations
from shipmill.ops.project_check import NAME, Check, Checked, project_check

HELP = "file a head's check issue and link it as its sub-issue (spec 108)"

type Hub = Callable[[Reach, str | None], CheckHub]
type ReadHeads = Callable[[Desk[ItemHub], CheckHub], Mapping[int, HeadShown]]


def heads_of(here: Desk[ItemHub], hub: CheckHub) -> Mapping[int, HeadShown]:
    """The repo's project heads read from GitHub now, by the settings of `origin/HEAD`"""
    asked = Asked(here.repo, bot_login=hub.viewer(), maintainers=here.maintainers(), projects=True)
    found = intake(asked, here.top, dt.datetime.now(dt.UTC), here.settings())
    return {head.number: head for head in found.heads or ()}


def run(
    argv: Sequence[str], at: At[ItemHub] = desk, hub: Hub = Relations, heads: ReadHeads = heads_of
) -> ops.Effect[Checked]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("number", type=item_number, help="the project's head issue")
    parser.add_argument("--title", required=True, help="what will be true; the issue is titled `Check: <title>`")
    parser.add_argument("--check-file", type=Path, required=True, help="the check a person other than the builder runs")
    parser.add_argument("--cleanup-file", type=Path, help="the cleanup the check issue lists, as - [ ] lines")
    parser.add_argument("--dry-run", action="store_true", help="print the issue and the link step; write nothing")
    args = parser.parse_args(argv)
    given = Check(
        number=args.number,
        title=args.title,
        check=_text("--check-file", args.check_file),
        cleanup=None if args.cleanup_file is None else _text("--cleanup-file", args.cleanup_file),
        dry_run=args.dry_run,
    )
    here = at(args.repo, NAME, write=not args.dry_run)
    found = hub(Reach(here.writer), None)
    return here.carry(lambda: project_check(found, given, lambda: heads(here, found)))


def _text(flag: str, path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"{flag} {path} can't be read: {exc}", rule="S-108-6") from None
