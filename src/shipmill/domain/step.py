"""Spec 166 section 4: the kind of step that clears a condition (spec 117), lifted from
`model.py`, which imports it back.
"""

from enum import StrEnum


class Step(StrEnum):
    """Spec 117: the kind of step that clears a condition, read from the code that prints the
    step and never from its text. A condition an event clears, or one the gate's record holds,
    has none"""

    DECIDE = "decide"  # the maintainer answers a question on the item or settles it
    ACCEPT = "accept"  # the maintainer accepts, declines or edits a proposal
    LAND = "land"  # a pull request moves to its merge, by the maintainer or a session
    BUILD = "build"  # the work itself, by an agent
    INTAKE = "intake"  # a product intake pass
    TRIAGE = "triage"  # a triage pass, the spec gate's included
    PERSON = "person"  # a person's step: an assignee's, the reporter's, a draft's author's
