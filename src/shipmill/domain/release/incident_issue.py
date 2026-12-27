"""An incident issue `shipmill operate` opened, read from the `incident` pair its body opens with: a release tag's,
or a push environment's commit's (spec 125)"""

import datetime as dt
from dataclasses import dataclass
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
