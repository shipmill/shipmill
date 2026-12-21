"""Spec 166 section 1: the stage a level is set for, lifted from `autonomy.py` with
`triage_states`, which names the stage of a state's step; `autonomy.py` imports it back.
"""

from enum import StrEnum


class StageKind(StrEnum):
    RELEASE = "release"
    DEPLOY = "deploy"
    ROLLBACK = "rollback"
    TRIAGE = "triage"
    FIX = "fix"
    LAND = "land"
