"""`shipmill product ids` (spec 024): the id and text of every item of the checkout's own direction"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.product_show import ItemShown
from shipmill.policy.agents import ProductConfig
from shipmill.policy.direction import Direction
from shipmill.store import checkout

NAME = "product ids"
HELP = "every item of the direction, one `<id>: <text>` per line (spec 024)"


@dataclass(frozen=True, slots=True)
class ProductIds(ops.Result):
    """The items in the file's order, and the same as the lines the text prints"""

    items: tuple[ItemShown, ...]
    lines: str


def read(found: Direction) -> ProductIds:
    items = found.all_items()
    return ProductIds(
        NAME, tuple(ItemShown(str(item.id), item.text) for item in items), "".join(f"{item}\n" for item in items)
    )


def run(argv: Sequence[str]) -> ProductIds:
    root: Path = arguments(NAME, f"Print {HELP}.").parse_args(argv).repo

    def product() -> ProductConfig | None:
        found = checkout.settings(root)
        return None if found is None else found.product

    return read(checkout.own_direction(root, product))
