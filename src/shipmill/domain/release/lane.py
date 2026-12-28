"""The release lanes, lifted from `lanes.py` (spec 166 build 4), which imports the name back, so
that every section parser can name a lane without importing the policy that assembles them"""

from enum import StrEnum


class Lane(StrEnum):
    DEV = "dev"
    RC = "rc"
    STABLE = "stable"
    HOTFIX = "hotfix"

    @property
    def is_pre(self) -> bool:
        return self in (Lane.DEV, Lane.RC)


class Mode(StrEnum):
    """What a release run does: nothing, everything but the writes, or a release"""

    OFF = "off"
    DRY_RUN = "dry-run"
    RELEASE = "release"
