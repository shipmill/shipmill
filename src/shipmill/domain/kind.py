"""Spec 166 section 4: an item's kind (spec 153), lifted from `model.py`, which imports it
back.
"""

from enum import StrEnum


class Kind(StrEnum):
    ISSUE = "issue"
    PULL = "pull"
    GOAL = "goal"  # S-161-27: a goal of the repo's direction, an item of the cache (spec 161 section 8)
