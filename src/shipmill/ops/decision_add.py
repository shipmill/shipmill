"""An entry added to the decisions log, `script decisions add`: a rule the maintainers settled, or one an agent
set at the notify level, whose Zone line says until when it may be vetoed (spec 030, D-48)"""

import datetime as dt
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import decision_log
from shipmill.domain.gate.decision_log import PREAMBLE, UNTIL
from shipmill.domain.gate.reserved import Series
from shipmill.ops.ids import Numbers, Taken
from shipmill.policy.decide import ZONES, DecisionPolicy, Level, Zone


class LogFile(Protocol):
    """The decisions log a rule is added to"""

    def text_or_none(self) -> str | None:
        """Its text; None before the first entry"""
        ...

    def ready(self) -> None:
        """Refuse a log that can't be written"""
        ...

    def write(self, text: str) -> None:
        """Write the whole log"""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class Rule:
    """The rule to record; source is the item that decided it, `owner/repo#N`, and date the day"""

    title: str
    rule: str
    why: str
    applies: str
    enforced: str
    source: str
    date: str
    supersedes: str | None = None
    zone: str | None = None  # the Zone field's whole value


def zone_field(zone: str, policy: DecisionPolicy, where: str, decided: dt.datetime) -> str:
    """The Zone field of a rule set at notify: its veto window ends the policy's veto_hours after it was
    decided. where names the config the policy is read from"""
    if zone not in ZONES:
        raise ShipmillError(f"--zone {zone} is no zone id; zone ids: {', '.join(ZONES)}")
    level = policy.level(Zone(zone))
    if level is not Level.NOTIFY:
        raise ShipmillError(
            f"--zone {zone} is at {level} in {where}, not notify: only a rule an agent set at notify "
            "carries a Zone line; record a maintainer's answer without --zone"
        )
    until = decided.astimezone(dt.UTC).replace(microsecond=0) + dt.timedelta(hours=int(policy.veto_hours))
    return f"{zone} (notify, veto until {until.strftime(UNTIL)})"


def add(log: LogFile, rule: Rule, numbers: Numbers) -> Taken:
    """Append the rule as the log's next entry and mark the one it supersedes; the number it took, once
    nothing else can refuse it"""
    fields = {
        "Decided": f"{rule.date}, in {rule.source}",
        "Rule": rule.rule,
        "Why": rule.why,
        "Applies to": rule.applies,
        "Enforced by": rule.enforced,
        **({} if rule.zone is None else {"Zone": rule.zone}),
        **({} if rule.supersedes is None else {"Supersedes": rule.supersedes}),
    }
    log.ready()
    text = log.text_or_none() or PREAMBLE
    entries = decision_log.addable(text, fields, tuple(ZONES))
    taken = numbers.take(Series.DECISION, (entry.number for entry in entries))
    log.write(decision_log.appended(text, taken.id.number, rule.title, fields))
    return taken
