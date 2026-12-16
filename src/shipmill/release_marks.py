"""The release and intake kinds' markers as every reader reads them (#2960, spec 160 part 3d): the
`propose`, `tag`, `incident`, `project-stopped` and `intake-held` kinds of `model.MARKS`, read
through `marker_text.opening` and written through `marker_text.render`.

Each counts only as a pair that opens a text carrying the agent marker (D-62): the opening pairs
say what the text is, so a pair a text quotes further down counts for nothing, and a text whose
opening pair is malformed, or a legacy text whose first line is a marker with no visible line
above it, holds none (D-199). The prose under the pairs is for people; no reader reads it.

The writers:

- `propose` and `tag`: the release workflow, through the GitHub client, never `shipmill gh`: a
  lane proposal (`shipmill propose`) and a deploy proposal (`shipmill operate`) each open with
  their `propose` pair and the `tag` pair naming the tag they release (D12)
- `incident`: `shipmill operate`, through the GitHub client; it rewrites the opening pair in
  place on each state change (`moved`)
- `project-stopped` and `intake-held`: the product-intake session, each pair the one `shipmill
  marker render` prints, at the top of the comment it posts through `shipmill gh` (D1)

`shipmill gh` refuses a `propose`, `tag` or `incident` pair by hand (WRITER_BY_OPERATION); the
release writers never pass through it.
"""

from dataclasses import dataclass
from enum import StrEnum

from shipmill import marker_text
from shipmill.errors import ReleaseError
from shipmill.model import Marker, Token
from shipmill.version import Version

PROPOSE = "propose"
TAG = "tag"
INCIDENT_KIND = "incident"
STOPPED = "project-stopped"
HELD = "intake-held"
KINDS = (PROPOSE, TAG, INCIDENT_KIND, STOPPED, HELD)
# These kinds hold no item ref, so no repo shows in their pairs; the codec asks for one all the
# same, and the writers and the readers give it this one
REPO = "shipmill/shipmill"


def _pair(kind: str, **keys: object) -> str:
    visible, line = marker_text.render(Marker.of(kind, REPO, **keys))
    return f"{visible}\n{line}"


def _opening(body: str) -> list[Marker]:
    """The well-formed markers among the pairs that open body, up to the first malformed one"""
    found: list[Marker] = []
    for marker in marker_text.opening(body, REPO):
        if not isinstance(marker, Marker):
            break
        found.append(marker)
    return found


def _first(body: str, kind: str) -> Marker | None:
    """The pair that opens body, when it is of kind"""
    found = _opening(body)
    return found[0] if found and found[0].kind == kind else None


def _text(marker: Marker, key: str) -> str | None:
    value = marker.values.get(key)
    if value is None:
        return None
    if not isinstance(value, Token):
        raise ReleaseError(f"{marker.kind}'s key {key} holds no token: {value!r}")
    return value.text


# -- proposals: propose and tag ------------------------------------------------------------------


def lane_mark(lane: str) -> str:
    """The marker line of a lane proposal's `propose` pair, which `propose.upsert` finds the
    proposal by (a substring of its body): byte for byte the line it opened with before spec 160,
    `<!-- shipmill:propose lane=<lane> -->`, so an open proposal is found and rewritten"""
    return marker_text.render(Marker.of(PROPOSE, REPO, lane=lane))[1]


def deploy_mark(env: str) -> str:
    """The marker line of a deploy proposal's `propose` pair, found as `lane_mark` is"""
    return marker_text.render(Marker.of(PROPOSE, REPO, deploy=env))[1]


def lane_pairs(lane: str, tag: Version) -> str:
    """The pairs a lane proposal opens with: what it proposes, and the tag it releases (D12)"""
    return f"{_pair(PROPOSE, lane=lane)}\n{_pair(TAG, name=tag.tag)}"


def deploy_pairs(env: str, tag: Version) -> str:
    """The pairs a deploy proposal opens with: what it proposes, and the tag it deploys"""
    return f"{_pair(PROPOSE, deploy=env)}\n{_pair(TAG, name=tag.tag)}"


@dataclass(frozen=True, slots=True)
class Proposed:
    """What a proposal's opening pairs say: its lane or its environment, exactly one, and the tag
    it releases as written (a Token: a reader that needs a version reads it as one)"""

    lane: str | None
    deploy: str | None
    tag: Token | None

    def __post_init__(self) -> None:
        if (self.lane is None) == (self.deploy is None):
            raise ReleaseError(f"a proposal names a lane or an environment, exactly one: {self!r}")


def proposal(body: str) -> Proposed | None:
    """The proposal a body is: its `propose` pair opens it, the first `tag` pair among its opening
    pairs naming the tag; None for no proposal, or a `propose` pair naming neither or both"""
    found = _opening(body)
    if not found or found[0].kind != PROPOSE:
        return None
    lane, deploy = _text(found[0], "lane"), _text(found[0], "deploy")
    if (lane is None) == (deploy is None):
        return None
    tag = next((m for m in found[1:] if m.kind == TAG), None)
    named = None if tag is None else tag.values["name"]
    if named is not None and not isinstance(named, Token):
        raise ReleaseError(f"tag's key name holds no token: {named!r}")
    return Proposed(lane, deploy, named)


def proposed_tag(body: str) -> Version | None:
    """The tag a proposal releases, as a version; None when it names none"""
    found = proposal(body)
    return None if found is None or found.tag is None else Version.of_tag(found.tag.text)


# -- incidents ----------------------------------------------------------------------------------


class IncidentState(StrEnum):
    FAILING = "failing"  # no rollback made: none to make, or rollback autonomy is observe
    PROPOSED = "proposed"  # a rollback waits on --approve-rollback
    ROLLED_BACK = "rolled-back"  # shipmill started the rollback
    STOPPED = "stopped"  # the rollback's tag fails its checks too: no second rollback
    HEALTHY = "healthy"  # healthy again, on the bad tag or the rollback's


class Cause(StrEnum):
    """What opened an incident: its pair's optional `cause`"""

    HEALTH = "health"  # failed health checks: a pair without cause reads as one
    COMPARE = "compare"  # answers that differ from the previous release's (spec 084)


@dataclass(frozen=True, slots=True)
class IncidentMark:
    """What an incident's pair says: its environment, its bad tag or a push environment's bad
    commit (exactly one), the tag or commit it rolls back to (none when there is none), its
    state, and its cause"""

    env: str
    state: IncidentState
    tag: Version | None = None
    commit: str | None = None
    to: Version | None = None
    to_commit: str | None = None
    cause: Cause = Cause.HEALTH

    def __post_init__(self) -> None:
        if (self.tag is None) == (self.commit is None):
            raise ReleaseError(f"an incident names a tag or a commit, exactly one: {self!r}")
        if (self.tag is None and self.to is not None) or (self.commit is None and self.to_commit is not None):
            raise ReleaseError(f"a tag's incident rolls back to a tag, a commit's to a commit: {self!r}")

    def pair(self) -> str:
        """The incident's pair, its visible line over its marker line; a health incident's
        carries no cause"""
        keys: dict[str, object] = {"env": self.env, "state": str(self.state)}
        if self.tag is not None:
            keys["tag"] = self.tag.tag
        if self.commit is not None:
            keys["commit"] = self.commit
        if self.to is not None:
            keys["to"] = self.to.tag
        if self.to_commit is not None:
            keys["to_commit"] = self.to_commit
        if self.cause is not Cause.HEALTH:
            keys["cause"] = str(self.cause)
        return _pair(INCIDENT_KIND, **keys)


def incident(body: str) -> IncidentMark | None:
    """The incident a body is: its `incident` pair opens it; None for no incident"""
    found = _first(body, INCIDENT_KIND)
    if found is None:
        return None
    env, state, cause = _text(found, "env"), _text(found, "state"), _text(found, "cause")
    tag, to = _text(found, "tag"), _text(found, "to")
    if env is None or state is None:
        raise ReleaseError(f"an incident pair misses its env or state: {dict(found.values)!r}")
    return IncidentMark(
        env,
        IncidentState(state),
        None if tag is None else Version.of_tag(tag),
        _text(found, "commit"),
        None if to is None else Version.of_tag(to),
        _text(found, "to_commit"),
        Cause.HEALTH if cause is None else Cause(cause),
    )


def moved(body: str, mark: IncidentMark) -> str:
    """body with the incident pair that opens it rewritten to mark, the rest kept as it is"""
    if incident(body) is None:
        raise ReleaseError("no incident pair opens the body, so none can be rewritten")
    lines = body.splitlines(keepends=True)
    first = next(n for n, line in enumerate(lines) if line.strip())
    ending = "\n" if lines[first + 1].endswith("\n") else ""
    return "".join([*lines[:first], mark.pair() + ending, *lines[first + 2 :]])


# -- intake: project-stopped and intake-held -------------------------------------------------------


def stopped_pair(reason: str) -> str:
    """A stop record's pair, as `shipmill marker render project-stopped reason=<reason>` prints it"""
    return _pair(STOPPED, reason=reason)


def stop_reason(body: str) -> str | None:
    """The reason of the stop record a comment is: its `project-stopped` pair opens it; None for
    no stop record"""
    found = _first(body, STOPPED)
    return None if found is None else _text(found, "reason")


def held_pair() -> str:
    """Intake's held comment's pair, as `shipmill marker render intake-held` prints it"""
    return _pair(HELD)


def held(body: str) -> bool:
    """Whether a comment is intake's held comment: its `intake-held` pair opens it"""
    return _first(body, HELD) is not None
