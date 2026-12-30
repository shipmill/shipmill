"""Spec 166 section 4 (M-4): the words of the start predicate (`domain.gate.start`, spec 130): its
clauses, and a start record's hold kinds, hold states and unheld states. The item's rules write a
record in them, the graph and the predicate read it, and none of the three imports another.
"""

from enum import StrEnum


class Clause(StrEnum):
    """A clause of the start predicate, in the order holds returns them (S-130-1)"""

    BLOCKER = "blocker"
    SPEC = "spec"
    REVERT = "revert"
    VETO = "veto"
    STACK = "stack"
    CLAIM = "claim"
    WIP = "wip"
    QUESTIONS = "questions"
    HOLD = "hold"  # spec 161: an open shipmill-hold issue (D-15), read live by `items show`
    FOUND = "found"  # spec 165: an issue the App found itself, held until the maintainer accepts it (S-165-6)


class Kind(StrEnum):
    """A start record's hold kind, as triage_state.py --json gives it (S-130-11)"""

    BLOCKER = "blocker"
    SPEC = "spec"
    REVERT = "revert"
    VETO = "veto"
    FOUND = "found"  # spec 165: a self-found issue's hold on itself, until the maintainer accepts it (S-165-6)


class HoldState(StrEnum):
    """The state of the item a hold is on (S-130-11)"""

    OPEN = "open"
    CLOSED = "closed"
    MERGED = "merged"


UNHELD = frozenset({"NEEDS_PR", "UNBLOCKED"})  # the states a candidate reads without its holds
