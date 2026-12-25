"""A release's tag as git tells it. Lifted from `gitrepo.py` (spec 173, D-237), so an operation takes
one without importing `host`"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.release.version import Version


@dataclass(frozen=True, slots=True)
class Tag:
    version: Version
    commit: str
    date: dt.datetime

    @property
    def name(self) -> str:
        return self.version.tag
