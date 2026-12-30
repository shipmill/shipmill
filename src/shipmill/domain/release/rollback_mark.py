"""The deployment status `shipmill operate` leaves on a bad release's deployment before it starts a rollback whose
incident GitHub refused (#3814): the one record of that rollback until a later pass opens the incident"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.release.deployment import ROLLBACK_PREFIX
from shipmill.domain.release.release_marks import Cause

_AFTER = {Cause.HEALTH: "failed health checks", Cause.COMPARE: "answers that differ"}
_OPENS = f"{ROLLBACK_PREFIX} to "


@dataclass(frozen=True, slots=True)
class RollbackMark:
    """A rollback of the deployment to a tag or a commit, and why, marked while it had no incident"""

    deployment: int
    to: str
    cause: Cause
    at: dt.datetime


def _ends(cause: Cause) -> str:
    return f" after {_AFTER[cause]}, no incident yet"


def mark_text(to: str, cause: Cause) -> str:
    """The status description that marks a rollback to the tag or the commit"""
    return f"{_OPENS}{to}{_ends(cause)}"


def read_mark(deployment: int, description: str, at: dt.datetime) -> RollbackMark | None:
    """The mark a status of the deployment is; None for any other status"""
    for cause in _AFTER:
        if description.startswith(_OPENS) and description.endswith(_ends(cause)):
            to = description[len(_OPENS) : -len(_ends(cause))]
            return RollbackMark(deployment, to, cause, at) if to and " " not in to else None
    return None
