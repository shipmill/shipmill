"""`shipmill triage verdict`: post an **implement** verdict or a proposed plan with its allowed files"""

from collections.abc import Sequence
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, Desk, body_of, desk, item_number, item_repo
from shipmill.forge.move_hub import MoveHub
from shipmill.ops.composed import RecordHub
from shipmill.ops.triage_verdict import NAME, Verdict, VerdictRecorded, Word, verdict
from shipmill.policy.direction import Section
from shipmill.store import checkout

HELP = "post an implement verdict or a proposed plan, with its allowed files"


def goals_of(here: Desk[RecordHub]) -> frozenset[str]:
    """The goals and measures the direction lists, met and dropped ones too"""
    settings = here.settings()
    product = None if settings is None else settings.product
    listed = checkout.newest_direction(here.top, lambda: product).items(Section.GOALS)
    return frozenset(str(item.id) for item in listed)


def run(argv: Sequence[str], at: At[RecordHub] = desk) -> ops.Effect[VerdictRecorded]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    add = parser.add_argument
    add("number", type=item_number, help="the issue")
    add("verdict", choices=tuple(Word), help="implement, or plan (a proposed plan, fix=propose)")
    add("--plan-file", required=True, metavar="FILE", type=Path, help="the plan's text, without its `Files:` line")
    files = "the allowed files, relative to the root, a folder with its slash"
    add("--files", nargs="+", action="extend", default=[], metavar="PATH", help=files)
    add("--to", metavar="LOGIN", help="with plan: the person whose `apply` builds it, mentioned bare")
    add("--serves", action="append", default=[], metavar="G-N", help="a goal it serves (repeatable)")
    add("--waits", action="store_true", help="with implement: `Waits on your decision below.`")
    add("--when", help="with implement: `for the next release candidate` or `after rcN`")
    item_repo(parser)
    add("--dry-run", action="store_true", help="print the verdict; write nothing")
    args = parser.parse_args(argv)
    given = Verdict(
        number=args.number,
        word=Word(args.verdict),
        plan=body_of(args.plan_file, "S-107-8", "--plan-file"),
        files=tuple(args.files),
        to=args.to,
        serves=tuple(args.serves),
        waits=args.waits,
        when=args.when,
        dry_run=args.dry_run,
    )
    here = at(args.repo, NAME, write=not given.dry_run, repo=args.item_repo)

    def is_folder(path: str) -> bool:  # another repo's tree isn't in this checkout
        return (checkout.origin(here.top) or "").lower() == here.repo.lower() and checkout.has_folder(here.top, path)

    labels = MoveHub(here.writer)
    return here.carry(lambda: verdict(here.hub, labels, given, lambda: goals_of(here), is_folder))
