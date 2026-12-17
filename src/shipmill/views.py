"""Spec 161, D-201: the output model. One `View` per answer type of the data model
(`model.ItemAnswer`, `model.ListingAnswer`, `model.SummaryAnswer`) declares which of its fields
text shows by default, in their order. Every output declaration lives in this one file: no command
and no renderer holds a list of an answer's fields, and the data model declares no field order,
label or text selection (S-161-20).

`shipmill.present` prints an answer by its View and knows no field.
"""

import dataclasses
from dataclasses import dataclass

from shipmill import model


def fields_of(answer: type) -> tuple[str, ...]:
    """The names of an answer type's fields, in their order"""
    if not dataclasses.is_dataclass(answer):
        raise TypeError(f"{answer.__name__} is no answer type: a View presents a dataclass of the model")
    return tuple(f.name for f in dataclasses.fields(answer))


@dataclass(frozen=True, slots=True)
class View:
    """What text shows of one answer type: `text`, the fields it shows by default, in order; for a
    listing, `items`, the field that holds the answers it lists, `each`, the View they print by,
    and `group`, the field of each listed answer its lines are grouped under"""

    answer: type
    text: tuple[str, ...]
    items: str | None = None
    each: View | None = None
    group: str | None = None

    def __post_init__(self) -> None:
        named = fields_of(self.answer)
        unknown = [n for n in self.text if n not in named]
        if unknown:
            raise ValueError(f"{self.answer.__name__} has no field {', '.join(unknown)}")
        if len(set(self.text)) != len(self.text):
            raise ValueError(f"{self.answer.__name__}'s View names a field twice")
        if (self.items is None) != (self.each is None):
            raise ValueError(f"{self.answer.__name__}'s View names the field it lists and the View of each, or neither")
        if self.items is not None and self.items not in named:
            raise ValueError(f"{self.answer.__name__} has no field {self.items}")
        if self.group is not None and (self.each is None or self.group not in fields_of(self.each.answer)):
            raise ValueError(f"{self.answer.__name__}'s View groups by a field its listed answers lack")


# S-161-21: an item's text, what it is, who holds it, what is needed and by when
ITEM = View(model.ItemAnswer, text=("ref", "kind", "title", "state", "holder", "needs", "due"))
# every open item by ITEM, grouped under its holder as queue grouped them
LISTING = View(model.ListingAnswer, text=("repo", "view"), items="items", each=ITEM, group="holder")
SUMMARY = View(model.SummaryAnswer, text=("repo", "totals", "gate", "split"))
# S-161 section 6: the fields `--compare` sets beside the walk's listing (S-158-18)
COMPARED = View(model.ItemAnswer, text=("holder", "own", "chain", "root", "clears", "walk"))

VIEWS = (ITEM, LISTING, SUMMARY, COMPARED)  # S-161-20: every View the commands print by
