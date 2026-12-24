"""`product show`'s view: the direction as Markdown, a moved section inline, then the product's goals and
non-goals in a component"""

from collections.abc import Sequence

from shipmill.commands.product_show import GoalShown, HomeShown, ItemShown, ProductShow
from shipmill.views.base import View


def item_lines(items: Sequence[ItemShown | GoalShown]) -> list[str]:
    """Each item as docs/product.md writes it, a goal's measure and serves lines under it"""
    lines = []
    for item in items:
        lines.append(f"- {item.id}: {item.text}")
        if isinstance(item, GoalShown) and item.measure is not None:
            lines.append(f"  measure: {item.measure.text}")
        if isinstance(item, GoalShown) and item.serves:
            lines.append(f"  serves: {', '.join(item.serves)}")
    return lines


def block(heading: str, body: Sequence[str]) -> list[str]:
    return [heading, "", *body] if body else [heading]


def home_blocks(product: HomeShown) -> list[list[str]]:
    listed = (("goals", product.goals), ("non-goals", product.non_goals))
    return [
        block(f"## Product {name} ({product.home})", [f"- {product.home} {item.id}: {item.text}" for item in items])
        for name, items in listed
        if items is not None
    ]


def lines(answer: ProductShow, asked: tuple[str, ...]) -> list[str]:
    blocks = [] if answer.name is None else [[f"# {answer.name}"]]
    if answer.mission is not None:
        blocks.append(block("## Mission", answer.mission.split("\n")))
    sections = (
        ("Users", answer.users),
        ("Goals", answer.goals),
        ("Non-goals", answer.non_goals),
        ("Quality bar", answer.quality),
    )
    blocks += [block(f"## {name}", item_lines(items)) for name, items in sections if items is not None]
    if answer.product is not None:
        blocks += home_blocks(answer.product)
    return [line for index, found in enumerate(blocks) for line in ([""] if index else []) + found]


VIEWS = (View(ProductShow, ("name", "mission", "users", "goals", "non_goals", "quality", "product"), lines),)
