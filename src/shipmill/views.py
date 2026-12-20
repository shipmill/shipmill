"""Spec 163 (D-214): the views of `items show`'s graph. Each is a pure function of
`src/shipmill/present.py`, `present.view_<name>`, from a `model.ItemGraph` to a `model.ItemGraph`;
this module declares which exist, and nothing else"""

from enum import StrEnum


class GraphView(StrEnum):
    """S-163-1: the `--view` names of `items show N` and `items show G-n`, in this order; `tree`,
    the whole graph, is the default"""

    TREE = "tree"
    TAKE = "take"
    WAITS = "waits"
    WAITED_BY = "waited-by"
    MEMBERS = "members"
