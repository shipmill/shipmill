"""`shipmill decision ask`: post a needs-decision question and its label"""

import datetime as dt
from collections.abc import Sequence
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, body_of, desk, item_number, item_repo
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.forge.head_hub import HeadHub
from shipmill.forge.move_hub import MoveHub
from shipmill.host.pull_ci import runs_pr_ci
from shipmill.ops.decision_ask import NAME, Ask, AskHub, AskRecorded, RelayRefused, ask

HELP = "post a needs-decision question from its parts, and add the needs-decision label"


def run(argv: Sequence[str], at: At[AskHub] = desk, now: dt.datetime | None = None) -> ops.Effect[AskRecorded]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    add = parser.add_argument
    add("number", nargs="?", type=item_number, help="the issue or pull request (or --new)")
    add("--new", metavar="TITLE", help="file a new issue whose body is the question, for one with no item")
    add("--label", action="append", default=[], help="with --new: another label for the issue (repeatable)")
    add("--to", required=True, metavar="LOGIN", help="the person the question waits on, mentioned bare")
    add("--question", help="the question, one sentence on one line")
    add("--option", action="append", default=[], help="an option, on one line (repeatable, two or more)")
    add("--recommended", type=int, default=1, help="the recommended option's number (default: 1); it is listed first")
    add("--zone", help="the zone the decision falls in; `unknown` when none fits")
    add("--asked-for", action="append", default=[], help="an `Asked for:` line (repeatable)")
    add("--details-file", metavar="FILE", type=Path, help="more text, after the options")
    add("--recheck", metavar="ID", help="a direction-recheck question on an id the direction dropped")
    add("--relay-refused", choices=tuple(RelayRefused), help="a question asked again after a relay that wasn't counted")
    add("--proposal-file", metavar="FILE", type=Path, help="a proposed verdict in place of a question")
    item_repo(parser)
    add("--dry-run", action="store_true", help="print the question; write nothing")
    args = parser.parse_args(argv)
    details, proposal = (
        None if path is None else body_of(path, "S-107-8", flag)
        for path, flag in ((args.details_file, "--details-file"), (args.proposal_file, "--proposal-file"))
    )
    given = Ask(
        to=args.to,
        number=args.number,
        new=args.new,
        labels=tuple(args.label),
        question=args.question,
        options=tuple(args.option),
        recommended=args.recommended,
        zone=args.zone,
        asked_for=tuple(args.asked_for),
        details=details or "",
        proposal=proposal,
        recheck=args.recheck,
        relay_refused=None if args.relay_refused is None else RelayRefused(args.relay_refused),
        dry_run=args.dry_run,
    )
    here = at(args.repo, NAME, write=not given.dry_run, repo=args.item_repo)
    settings = here.settings()
    zoned = settings is not None and settings.agents is not None
    labels, heads = MoveHub(here.writer), HeadHub(here.writer)

    def runs_ci() -> bool:
        if args.item_repo is not None:
            return True  # the checkout's workflows may not be that repo's
        try:
            return runs_pr_ci(str(here.top), "origin/HEAD")
        except GateError as error:
            raise ShipmillError(f"the workflows of origin/HEAD can't be read: {error}") from None

    def operate() -> ops.Effect[AskRecorded]:
        when = now or dt.datetime.now(dt.UTC)
        return ask(here.hub, labels, heads, here.maintainers(), given, zoned=zoned, runs_ci=runs_ci, now=when)

    return here.carry(operate)
