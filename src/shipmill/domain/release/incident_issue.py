"""An incident issue `shipmill operate` opened, read from the `incident` pair its body opens with: a release tag's,
or a push environment's commit's (spec 125)"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from shipmill.domain.release import release_marks
from shipmill.domain.release.release_marks import Cause, IncidentMark, IncidentState
from shipmill.domain.release.version import Version


class IncidentIssue(Protocol):
    """An issue with the incident label, open or closed; closed_at is None while it is open"""

    @property
    def number(self) -> int: ...

    @property
    def title(self) -> str: ...

    @property
    def body(self) -> str: ...

    @property
    def closed_at(self) -> dt.datetime | None: ...

    @property
    def closed(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class RewrittenIssue:
    """An incident issue as shipmill's last write of it left it"""

    number: int
    title: str
    body: str
    closed_at: dt.datetime | None

    @property
    def closed(self) -> bool:
        return self.closed_at is not None

    @classmethod
    def of(cls, issue: IncidentIssue, body: str) -> RewrittenIssue:
        return cls(issue.number, issue.title, body, issue.closed_at)


ROLLBACK_START = "**Rollback**: "  # opens the paragraph of an incident's body on its rollback
ROLLBACK_STARTING = "starting "  # opens its sentence from before the rollback starts until its result is recorded
HOLDS_START = "While this issue is open, "  # opens the paragraph after it, on the lanes it holds


def rollback_lines(text: str, how: Sequence[str]) -> list[str]:
    """What an incident says of its rollback: a sentence, then how to approve it when a person must"""
    return [f"{ROLLBACK_START}{text}.", *(("", *how) if how else ())]


def with_rollback(body: str, text: str, how: Sequence[str]) -> str:
    """The body with its paragraph on the rollback rewritten; a body without one is left as it is"""
    lines = body.splitlines()
    start = next((n for n, line in enumerate(lines) if line.startswith(ROLLBACK_START)), None)
    end = next((n for n, line in enumerate(lines) if line.startswith(HOLDS_START)), None)
    if start is None or end is None or end < start:
        return body
    return "\n".join([*lines[:start], *rollback_lines(text, how), "", *lines[end:]]) + "\n"


@dataclass(frozen=True, slots=True)
class Incident:
    """An incident issue shipmill opened: the environment, its bad tag, the rollback's tag"""

    issue: IncidentIssue
    env: str
    tag: Version
    to: Version | None
    state: IncidentState
    cause: Cause = Cause.HEALTH

    @classmethod
    def read(cls, issue: IncidentIssue) -> Incident | None:
        """None for an issue with the label that holds no incident pair (shipmill didn't open it,
        or opened it before spec 160, D-199), or one a push environment's commit opened
        (read_incident reads both)"""
        found = release_marks.incident(issue.body)
        if found is None or found.tag is None:
            return None
        return cls(issue, found.env, found.tag, found.to, found.state, found.cause)

    @property
    def number(self) -> int:
        return self.issue.number

    def moved(self, state: IncidentState, to: Version | None, cause: Cause | None = None) -> str:
        """The issue's body with its incident pair in the new state; its cause kept unless given"""
        mark = IncidentMark(self.env, state, tag=self.tag, to=to, cause=self.cause if cause is None else cause)
        return release_marks.moved(self.issue.body, mark)

    def healed(self) -> str:
        """The issue's body marked healthy, its rollback's tag kept"""
        return self.moved(IncidentState.HEALTHY, self.to)

    def says(self, start: str) -> bool:
        """Whether its body's paragraph on the rollback starts so"""
        return any(line.startswith(ROLLBACK_START + start) for line in self.issue.body.splitlines())

    def told(self, state: IncidentState, text: str, how: Sequence[str] = ()) -> Incident:
        """The incident in the new state, its body saying this of its rollback"""
        body = with_rollback(self.moved(state, self.to), text, how)
        return replace(self, issue=RewrittenIssue.of(self.issue, body), state=state)


@dataclass(frozen=True, slots=True)
class CommitIncident:
    """A push environment's incident (spec 125): the environment, its bad commit, and the
    rollback's commit; it names no release, so the area record raises nothing from it"""

    issue: IncidentIssue
    env: str
    commit: str
    to: str | None
    state: IncidentState

    @classmethod
    def read(cls, issue: IncidentIssue) -> CommitIncident | None:
        found = release_marks.incident(issue.body)
        if found is None or found.commit is None:
            return None
        return cls(issue, found.env, found.commit, found.to_commit, found.state)

    @property
    def number(self) -> int:
        return self.issue.number

    def moved(self, state: IncidentState, to: str | None) -> str:
        """The issue's body with its incident pair in the new state"""
        return release_marks.moved(self.issue.body, IncidentMark(self.env, state, commit=self.commit, to_commit=to))

    def healed(self) -> str:
        """The issue's body marked healthy, its rollback's commit kept"""
        return self.moved(IncidentState.HEALTHY, self.to)

    def says(self, start: str) -> bool:
        """Whether its body's paragraph on the rollback starts so"""
        return any(line.startswith(ROLLBACK_START + start) for line in self.issue.body.splitlines())

    def told(self, state: IncidentState, text: str, how: Sequence[str] = ()) -> CommitIncident:
        """The incident in the new state, its body saying this of its rollback"""
        body = with_rollback(self.moved(state, self.to), text, how)
        return replace(self, issue=RewrittenIssue.of(self.issue, body), state=state)


def read_incident(issue: IncidentIssue) -> Incident | CommitIncident | None:
    """A tag's incident, or a push environment's commit incident (spec 125), read from the
    incident pair its body opens with; None for an issue with the label that holds none"""
    return Incident.read(issue) or CommitIncident.read(issue)


def incident_title(env: str, tag: Version) -> str:
    return f"Incident: {env} fails its health checks on {tag.tag}"


def commit_incident_title(env: str, commit: str) -> str:
    return f"Incident: {env} fails its health checks on {commit[:7]}"


def compare_incident_title(env: str, tag: Version, previous: Version) -> str:
    return f"Incident: {env} answers differently on {tag.tag} than {previous.tag}"
