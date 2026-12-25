"""`shipmill readings show`: each text of an item owed a reading, with its reading or none"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, desk, item_number, item_repo
from shipmill.domain.reference import ItemRef
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.item_texts import TextHub
from shipmill.ops.readings import Owed, owing, said, stamped

NAME = "readings show"
HELP = "print each text of the item owed a reading, with its reading or unread"


@dataclass(frozen=True, slots=True)
class OwedText:
    """`of` and `edited` are what `readings record` takes for the text, and `reading` holds its keys,
    None while the text is unread"""

    of: str
    author: str
    edited: str
    state: Literal["read", "unread"]
    reading: Mapping[str, str | list[str]] | None

    @classmethod
    def from_owed(cls, one: Owed) -> OwedText:
        keys = None if one.reading is None else said(one.reading)
        state: Literal["read", "unread"] = "unread" if keys is None else "read"
        return cls(str(one.text.of), one.text.author.login, stamped(one.text.stamp), state, keys)


@dataclass(frozen=True, slots=True)
class Texts(ops.Result):
    item: ItemRef
    texts: tuple[OwedText, ...]


def run(argv: Sequence[str], at: At[ItemHub] = desk) -> Texts:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument("number", type=item_number, help="the issue or pull request")
    item_repo(parser)
    args = parser.parse_args(argv)
    here = at(args.repo, NAME, write=False, repo=args.item_repo)
    item = TextHub(here.writer).texts(args.number)
    return Texts(NAME, item.ref, tuple(OwedText.from_owed(one) for one in owing(item)))
