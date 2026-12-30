"""An entry added to the decisions log, `script decisions add`: a rule the maintainers settled, or one an agent
set at the notify level, whose Zone line says until when it may be vetoed (spec 030, D-48). And a single-file log
split into a file for each entry, `script decisions split` (spec 177 section 4)"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import decision_log
from shipmill.domain.gate.decision_log import PREAMBLE, UNTIL, DecisionLog
from shipmill.domain.gate.reserved import Series
from shipmill.ops.ids import Numbers, Taken
from shipmill.policy.decide import ZONES, DecisionPolicy, Level, Zone


class LogFile(Protocol):
    """The decisions log a rule is added to, one file or a folder with a file for each entry"""

    path: Path
    folder: bool

    def log_or_none(self) -> DecisionLog | None:
        """The log as it is; None before the first entry"""
        ...

    def page(self) -> Path | None:
        """The page a folder still needs beside it"""
        ...

    def ready(self, *paths: str) -> None:
        """Refuse a log that can't be written, or one of its files"""
        ...

    def write(self, texts: Mapping[str, str]) -> None:
        """Write files of the log, by their paths, in order"""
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
    """Add the rule as the log's next entry and mark the one it supersedes; the number it took, once nothing
    else can refuse it. A folder with no entry yet gets its page too"""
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
    path = log.path.as_posix()
    now = log.log_or_none() or DecisionLog(path, {} if log.folder else {path: PREAMBLE}, folder=log.folder)
    entries = decision_log.addable(now, fields, tuple(ZONES))
    page = log.page() if log.folder else None
    log.ready(*(e.file for e in entries if f"D-{e.number}" == rule.supersedes), *([page.as_posix()] if page else []))
    taken = numbers.take(Series.DECISION, (entry.number for entry in entries))
    pages = {page.as_posix(): decision_log.page(log.path.name)} if page else {}
    log.write({**decision_log.appended(now, taken.id.number, rule.title, fields), **pages})
    return taken


def split(log: LogFile, into: LogFile) -> tuple[str, ...]:
    """Turn a single-file log into the folder `into`, each entry byte for byte in its own file, and leave the file
    with its text before the first entry, last, so a run that breaks off loses nothing. The ids moved, in the log's
    order"""
    if log.folder or into.log_or_none() is not None:
        raise ShipmillError(f"{into.path} holds the log already: each decision has a file of its own")
    now = log.log_or_none()
    if now is None:
        raise ShipmillError(f"no decisions log at {log.path}")
    problems = now.problems(tuple(ZONES))
    if problems:
        raise ShipmillError(f"the log must pass check before a split: {problems[0]}")
    head, entries = decision_log.pieces(now.files[now.path])
    if not entries:
        raise ShipmillError(f"{log.path} holds no entry to split")
    into.ready()
    log.ready()
    log.write({**{f"{into.path.as_posix()}/D-{n}.md": text for n, text in entries.items()}, now.path: head})
    return tuple(f"D-{n}" for n in entries)
