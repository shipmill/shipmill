"""`shipmill decision decide`: post the decided comment of a `notify` decision and its label"""

import datetime as dt
from collections.abc import Sequence

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, desk, item_number, item_repo
from shipmill.forge.head_hub import HeadHub
from shipmill.forge.move_hub import MoveHub
from shipmill.ops.composed import RecordHub
from shipmill.ops.decision_decide import NAME, Decide, DecideRecorded, decide

HELP = "post the decided comment of a notify decision, and add the decided label"
OWN_TEXT = True


def run(argv: Sequence[str], at: At[RecordHub] = desk, now: dt.datetime | None = None) -> ops.Effect[DecideRecorded]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.", own_text=True)
    add = parser.add_argument
    add("number", type=item_number, help="the issue or pull request")
    add("--to", required=True, metavar="LOGIN", help="the person who may veto, mentioned bare")
    add("--zone", required=True, help="the decision's zone, at notify on the default branch")
    add("--text", required=True, help="the decision, one sentence on one line")
    add("--why", required=True, help="why, naming the D-n or S-NNN-k it rests on")
    add("--not-taken", required=True, help="the other option, and what it would have meant for users")
    item_repo(parser)
    add("--dry-run", action="store_true", help="print the comment; write nothing")
    args = parser.parse_args(argv)
    given = Decide(
        number=args.number,
        to=args.to,
        zone=args.zone,
        text=args.text,
        why=args.why,
        not_taken=args.not_taken,
        dry_run=args.dry_run,
    )
    here = at(args.repo, NAME, write=not given.dry_run, repo=args.item_repo)
    settings, labels, heads = here.settings(), MoveHub(here.writer), HeadHub(here.writer)
    return here.carry(lambda: decide(here.hub, labels, heads, settings, given, now or dt.datetime.now(dt.UTC)))
