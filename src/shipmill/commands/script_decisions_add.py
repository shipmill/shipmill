"""`shipmill script decisions add`: a rule the maintainers settled, added to the decisions log, which its first
entry creates as a folder with a file for each entry. With --zone it is a rule an agent set at the notify level
(spec 030, D-48), whose Zone line says until when it may be vetoed. Its number is reserved on GitHub (spec 177)"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, desk
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision_log import FOLDER, LOGS
from shipmill.forge.id_refs import IdRefs
from shipmill.host.decision_file import LOG_HELP, DecisionFile, folder_of
from shipmill.host.line_files import within
from shipmill.ops import decision_add
from shipmill.ops.ids import UNRESERVED, UNRESERVED_HELP, Counted, InUse, Places, Reserving
from shipmill.policy.decide import DecisionPolicy
from shipmill.policy.table import CONFIG_PATH, Table, raw

NAME = "script decisions add"
HELP = "add a rule to the decisions log, and mark the one it supersedes"


@dataclass(frozen=True, slots=True)
class Added(ops.Result):
    """The new entry's id, and whether its number is reserved on GitHub"""

    decision: str
    reserved: bool


def policy(path: Path, shown: Path) -> DecisionPolicy:
    """The [decisions] table of the config at path, every zone at its default without the file or the table"""
    if not path.is_file():
        return DecisionPolicy()
    config = Table(raw(path.read_text(encoding="utf-8"), str(shown)), str(shown))
    return DecisionPolicy.parse(config.table("decisions", optional=True))


def moment(given: str) -> dt.datetime:
    """--decided-at, an ISO 8601 time with its zone"""
    try:
        found = dt.datetime.fromisoformat(given)
    except ValueError:
        found = None
    if found is None or found.tzinfo is None:
        raise ShipmillError(
            f"--decided-at {given} must be an ISO 8601 time with its zone, such as 2026-10-03T14:00:00Z"
        )
    return found


def run(argv: Sequence[str], now: dt.datetime | None = None, at: At[object] = desk) -> Added:
    parser = arguments(NAME, f"{HELP.capitalize()}; print its id.")
    parser.add_argument("--file", type=Path, help=LOG_HELP)
    for flag in ("title", "rule", "why", "applies", "enforced"):
        parser.add_argument(f"--{flag}", required=True)
    parser.add_argument("--source", required=True, help="the item that decided it, owner/repo#N")
    parser.add_argument("--supersedes", metavar="D-N")
    parser.add_argument("--date", metavar="YYYY-MM-DD", help="when it was decided (default: today)")
    parser.add_argument("--zone", help="the zone of a rule set at notify (spec 030); writes its Zone line")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH, help="with --zone: the config holding [decisions]")
    parser.add_argument("--decided-at", help="with --zone: when it was decided, ISO 8601 with its zone (default: now)")
    parser.add_argument(UNRESERVED, action="store_true", help=UNRESERVED_HELP)
    args = parser.parse_args(argv)
    today = now or dt.datetime.now().astimezone()
    zone = None
    if args.zone is not None:
        decided = today if args.decided_at is None else moment(args.decided_at)
        levels = policy(args.repo / args.config, args.config)
        zone = decision_add.zone_field(args.zone, levels, str(args.config), decided)
    rule = decision_add.Rule(
        title=args.title,
        rule=args.rule,
        why=args.why,
        applies=args.applies,
        enforced=args.enforced,
        source=args.source,
        date=args.date or today.date().isoformat(),
        supersedes=args.supersedes,
        zone=zone,
    )

    def connect() -> InUse:
        here = at(args.repo, NAME, write=True)
        logs = (*LOGS, FOLDER) if args.file is None else (args.file, folder_of(args.file))
        places = Places().beside(logs=tuple(within(here.top, args.repo / log) for log in logs))
        return InUse(IdRefs(here.top, here.writer, work=True), places)

    taken = decision_add.add(
        DecisionFile.to_add(args.repo, args.file), rule, Counted() if args.unreserved else Reserving(connect)
    )
    return Added(NAME, str(taken.id), taken.reserved)
