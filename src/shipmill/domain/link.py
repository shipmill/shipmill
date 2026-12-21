"""Spec 166 section 4: the relations between items (spec 158), lifted from `model.py`, which
imports them back.
"""

from enum import StrEnum


class LinkKind(StrEnum):
    """S-158-25: the relations between items, each one relation field of `ItemFacts`, whatever
    form GitHub holds it in (the first part of the inventory's Part 5 step 6, Wait)"""

    WAITS_ON = "waits_on"  # the items it waits on: a blocked-by relation, a Depends on line, a hold
    PARENT = "parent"  # its sub-issue parent
    CHILD = "child"  # its sub-issues, the reverse of a child's parent
    CLOSES = "closes"  # the pull requests that close an issue
