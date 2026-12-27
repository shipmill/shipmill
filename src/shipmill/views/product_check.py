"""`product check`'s view: each broken rule on a line, or that there is none, and its exit"""

from shipmill.commands.product_check import ProductCheck
from shipmill.views.base import Exits, View


def lines(answer: ProductCheck, asked: tuple[str, ...]) -> list[str]:
    where = "" if answer.ref is None else f" at {answer.ref}"
    return list(answer.problems) or [f"{answer.file}{where}: well formed, {answer.items} items"]


VIEWS = (
    View(
        ProductCheck,
        text=("well_formed", "file", "ref", "items", "problems"),
        exception=lines,
        exits=Exits("well_formed", {True: 0, False: 1}),
    ),
)
