"""An operation's result, lifted from `operations.py` into v2's `ops` (spec 166 section 5, O-3):
`Done` holds what the operation wrote on and its writes, and nothing else. Each operation's
result type declares the fields it prints and wraps its `Done` (4.2); until then the old tree's
`operations.Done` is a subclass of it that keeps the old fields"""

from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import CHANGES, Change
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True, kw_only=True)
class Done:
    """What an operation wrote: touched names every item it wrote on, none on a dry run
    (S-158-23); wrote names each write as a `domain.Change`, in the order made (spec 158 section
    11). Both stay out of an operation's JSON object"""

    touched: tuple[ItemRef, ...]
    wrote: tuple[Change, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.touched, tuple) or not all(isinstance(ref, ItemRef) for ref in self.touched):
            raise ShipmillError(f"Done.touched holds ItemRefs alone, not {self.touched!r}")
        checked(self.wrote, "Done.wrote")


def checked(wrote: object, what: str) -> tuple[Change, ...]:
    """wrote, when it is a tuple of `domain.Change`s; else a ShipmillError naming what holds it"""
    if not isinstance(wrote, tuple) or not all(isinstance(change, CHANGES) for change in wrote):
        raise ShipmillError(f"{what} holds model.Changes alone, not {wrote!r}")
    return wrote


NOTHING = Done(touched=())
"""What an operation that wrote nothing did"""
