"""The production record (spec 083): which areas a failed release raised, and how many clean releases
have touched each since.

A failed release is an issue with the [operate] incident_label whose body opens with the `incident`
pair `shipmill operate` writes, opened by a bot or an OWNER, MEMBER or COLLABORATOR (D-16). Anyone
else's body is never parsed, a pair that is malformed holds none (D-199), and a push environment's
incident names a commit and no release, so it raises nothing (spec 125). A tag's incident raises the
areas its diff touches, from the tag the pair's `to` names or the tag before it. A clean release is a
later tag deployed with success to the same environment, that no counted incident names.

Every read finishes before anything is returned, so a read that fails is an error, never a partial
record (S-083-6)"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain import author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SHA
from shipmill.domain.release.area_record import Area, AreaState, Record
from shipmill.domain.release.release_marks import incident as incident_pair
from shipmill.domain.release.tag import Tag
from shipmill.domain.release.version import PATTERN, TAG_PREFIX, Version
from shipmill.github import AuthoredIssue, Deployment, DeploymentState, DeploymentStatus
from shipmill.policy.decide import CleanReleases


class RecordReads(Protocol):
    """What the record reads of GitHub"""

    def authored_issues(self, label: str) -> list[AuthoredIssue]:
        """Every issue with the label, open and closed, with who opened it"""
        ...

    def deployments(self, environment: str) -> list[Deployment]:
        """The environment's deployments, newest first"""
        ...

    def deployment_statuses(self, deployment: int) -> list[DeploymentStatus]: ...


class Tree(Protocol):
    """What the record reads of the checkout, as `host.release_tree` gives it"""

    tags: list[Tag]

    def before(self, version: Version) -> Version | None: ...

    def touched(self, since: Version | None, version: Version) -> frozenset[str]: ...


@dataclass(frozen=True, slots=True)
class Failed:
    """A failed release, as its incident's pair names it"""

    number: int
    env: str
    tag: Version
    to: Version | None


def counted(authored: Sequence[AuthoredIssue]) -> list[Failed]:
    """The incidents that count: a trusted author's issues opening with a tag's incident pair"""
    trusted = (a.issue for a in authored if a.bot or author.trusted(a.association, a.login))
    pairs = ((issue.number, incident_pair(issue.body)) for issue in trusted)
    return [Failed(n, pair.env, pair.tag, pair.to) for n, pair in pairs if pair is not None and pair.tag is not None]


def tag_of(deployment: Deployment, tags: Sequence[Tag]) -> Version | None:
    """The release a deployment runs: its ref when that is a release tag, else the newest release tag on
    its ref when the ref is a SHA. `operate` keeps its own until it moves (4.4)"""
    ref = deployment.ref.removeprefix("refs/tags/")
    if ref.startswith(TAG_PREFIX) and PATTERN.fullmatch(ref[len(TAG_PREFIX) :]):
        return Version.of_tag(ref)
    return max((t.version for t in tags if t.commit == ref), default=None) if SHA.fullmatch(ref) else None


def read(tree: Tree, reads: RecordReads, label: str, clean_releases: CleanReleases) -> Record:
    """Each area by its newest failed release in version order, with the clean releases since"""
    needed = int(clean_releases)
    try:
        incidents = counted(reads.authored_issues(label))
    except ShipmillError as exc:
        raise ShipmillError(f"the issues labelled {label!r} can't be read: {exc}") from None
    if not incidents:
        return Record(needed, ())
    known = frozenset(t.version for t in tree.tags)
    newest: dict[str, Failed] = {}
    for incident in incidents:
        for version in (incident.tag, incident.to):
            if version is not None and version not in known:
                raise ShipmillError(
                    f"incident #{incident.number} names {version.tag}, which the checkout lacks: `git fetch --tags` it"
                )
        since = incident.to if incident.to is not None else tree.before(incident.tag)
        for area in tree.touched(since, incident.tag):
            held = newest.get(area)
            if held is None or (incident.tag, incident.number) > (held.tag, held.number):
                newest[area] = incident
    failed = frozenset(i.tag for i in incidents)
    succeeded = {env: _succeeded(reads, tree, env, since, failed) for env, since in _oldest(newest.values()).items()}
    diffs: dict[Version, frozenset[str]] = {}

    def touched(version: Version) -> frozenset[str]:
        if version not in diffs:
            diffs[version] = tree.touched(tree.before(version), version)
        return diffs[version]

    found = []
    for area, incident in newest.items():
        later = sorted(v for v in succeeded[incident.env] if v > incident.tag)
        clean = tuple(v for v in later if area in touched(v))[:needed]
        found.append(Area(area, incident.number, incident.env, incident.tag, clean, needed))
    return Record(needed, tuple(sorted(found, key=lambda a: (a.state is not AreaState.RAISED, a.area))))


def _oldest(incidents: Iterable[Failed]) -> dict[str, Version]:
    """Per environment, the oldest failed tag: the tags after it are the candidates"""
    oldest: dict[str, Version] = {}
    for incident in incidents:
        oldest[incident.env] = min(incident.tag, oldest.get(incident.env, incident.tag))
    return oldest


def _succeeded(
    reads: RecordReads, tree: Tree, env: str, since: Version, failed: frozenset[Version]
) -> frozenset[Version]:
    """The tags after since whose deployment to env reached success, less those an incident names"""
    hits: set[Version] = set()
    try:
        for deployment in reads.deployments(env):
            version = tag_of(deployment, tree.tags)
            if version is None or version <= since or version in failed or version in hits:
                continue
            if any(s.state is DeploymentState.SUCCESS for s in reads.deployment_statuses(deployment.id)):
                hits.add(version)
    except ShipmillError as exc:
        raise ShipmillError(f"the deployments to {env} can't be read: {exc}") from None
    return frozenset(hits)
