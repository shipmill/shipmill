"""Spec 166 section 4 (M-4): the start predicate's clause (spec 130), lifted from `start.py`, which
imports it from here, so the model names it without importing the start predicate.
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
    FOUND = "found"  # spec 165: an issue the App found itself, held until the maintainer's +1 (S-165-6)
