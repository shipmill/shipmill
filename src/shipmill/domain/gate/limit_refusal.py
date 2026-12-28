"""A tick's GitHub call that GitHub's limit refused, read from the error it ended on (spec 155, S-155-12). shipmill's
own refusal names the budget and its reset; GitHub's per-minute limit, once its waits ran out, names no time"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.host_pause import refused_until
from shipmill.domain.grammar import GITHUB_LIMITED, GITHUB_SPENT


@dataclass(frozen=True, slots=True)
class Spent:
    """The budget that is spent, whose, and until when"""

    resource: str
    bucket: Bucket
    until: dt.datetime

    def reason(self) -> str:
        """The PAUSED of the tick it refused"""
        return refused_until(
            f"GitHub's {self.resource} budget of {self.bucket} refused a call of this tick", self.until
        )


@dataclass(frozen=True, slots=True)
class LimitRefusal:
    """spent: None when the refusal names no time"""

    spent: Spent | None = None


def limit_refusal(error: Exception) -> LimitRefusal | None:
    """What an error says of GitHub's limit; None for any other failure"""
    text = str(error)
    named = GITHUB_SPENT.search(text)
    if named is not None:
        return LimitRefusal(
            Spent(named["resource"], Bucket(named["bucket"]), dt.datetime.fromisoformat(named["until"]))
        )
    return LimitRefusal() if GITHUB_LIMITED.search(text) is not None else None
