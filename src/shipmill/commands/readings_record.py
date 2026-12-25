"""`shipmill readings record`: write down once what a person's text says"""

from collections.abc import Sequence
from dataclasses import dataclass

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, desk, item_number, item_repo
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.item_texts import TextHub
from shipmill.ops.readings import TextReading, record

NAME = "readings record"
HELP = "record what a person's comment or body says, in the item's one readings comment"


@dataclass(frozen=True, slots=True, kw_only=True)
class ReadingRecorded(ops.Recorded):
    """`of` is the text that was read: a comment's id, or `body`. `replaced` is true when it had an
    earlier reading; `dropped` counts the readings of texts that are gone"""

    of: str
    replaced: bool
    dropped: int


def run(argv: Sequence[str], at: At[ItemHub] = desk) -> ops.Effect[ReadingRecorded]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}, in place of the text's earlier reading.")
    parser.add_argument("number", type=item_number, help="the issue or pull request")
    parser.add_argument("--of", required=True, metavar="ID", help="the comment's databaseId, or body for the item's")
    parser.add_argument(
        "--edited", required=True, metavar="TIME", help="the text's lastEditedAt, else createdAt: YYYY-MM-DDTHH:MM:SSZ"
    )
    parser.add_argument("keys", nargs="*", metavar="KEY=VALUE", help="what the text says that a reader acts on, if any")
    item_repo(parser)
    parser.add_argument("--dry-run", action="store_true", help="print the comments; write nothing")
    args = parser.parse_args(argv)
    given = TextReading(args.number, args.of, args.edited, tuple(args.keys), args.dry_run)
    here = at(args.repo, NAME, write=not given.dry_run, repo=args.item_repo)

    def operate() -> ops.Effect[ReadingRecorded]:
        kept = record(TextHub(here.writer), given)
        result = ReadingRecorded(
            NAME,
            item=kept.item,
            comment=kept.comment,
            dry_run=given.dry_run,
            already=kept.already,
            lines=kept.lines,
            of=given.of,
            replaced=kept.replaced,
            dropped=kept.dropped,
        )
        return ops.Effect(result, kept.done)

    return here.carry(operate)
