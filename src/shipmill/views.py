"""Spec 161, D-201: the output model. One `View` per answer type of the data model (today
`model.ItemAnswer`, `items show N`'s, D-205, and `model.ItemLine`, one item on a line of another's
answer) declares which of its fields text shows by default, in
their order. Every output declaration lives in this one file: no command and no renderer holds a
list of an answer's fields, and the data model declares no field order, label or text selection
(S-161-20).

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
    """What text shows of one answer type: `text`, the fields it shows by default, in order"""

    answer: type
    text: tuple[str, ...]

    def __post_init__(self) -> None:
        named = fields_of(self.answer)
        unknown = [n for n in self.text if n not in named]
        if unknown:
            raise ValueError(f"{self.answer.__name__} has no field {', '.join(unknown)}")
        if len(set(self.text)) != len(self.text):
            raise ValueError(f"{self.answer.__name__}'s View names a field twice")


# S-161-21: an item's text, what it is, who holds it, what is needed and by when; S-161-36, D-211:
# and how old the facts it answers from are
ITEM = View(model.ItemAnswer, text=("ref", "kind", "title", "state", "holder", "needs", "due", "cache"))

# S-161-30, S-161-31: one item on a line of another's answer (a sub-issue, a goal's plan or project)
LINE = View(model.ItemLine, text=("ref", "state", "holder", "clears", "title"))

# S-161-30: `items show G-n`'s answer, a goal of the direction
GOAL = View(model.GoalAnswer, text=("ref", "title", "state", "holder", "needs", "by", "plans", "projects", "cache"))

VIEWS = (ITEM, LINE, GOAL)  # S-161-20: every View a command prints by, and the View of a line
