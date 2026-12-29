"""Release and intake texts as shipmill writes them, for tests (spec 160 part 3d): an incident
issue's body opening with its `incident` pair, a lane or deploy proposal's body opening with its
`propose` and `tag` pairs, and intake's stop record and held comment opening with theirs. Each pair
is the one `release_marks` renders, and each text is marked as shipmill posts it, so a reader counts
it (D-62). A test that checks a marker's grammar itself keeps its own text"""

from shipmill.domain.marks import codec, intake_marks
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.codec import Marker
from shipmill.domain.release import release_marks
from shipmill.domain.release.release_marks import Cause, IncidentMark, IncidentState
from shipmill.domain.release.version import Version


def _text(pairs: str, text: str) -> str:
    return marked(f"{pairs}\n{text}" if text else pairs)


def mark(
    env: str,
    state: str = "failing",
    *,
    tag: str | None = None,
    commit: str | None = None,
    to: str | None = None,
    to_commit: str | None = None,
    cause: str = "health",
) -> IncidentMark:
    """An incident's pair as written: a tag's (tag, to) or a commit's (commit, to_commit)"""
    return IncidentMark(
        env,
        IncidentState(state),
        None if tag is None else Version.of_tag(tag),
        commit,
        None if to is None else Version.of_tag(to),
        to_commit,
        Cause(cause),
    )


def incident(
    env: str,
    state: str = "failing",
    *,
    tag: str | None = None,
    commit: str | None = None,
    to: str | None = None,
    to_commit: str | None = None,
    cause: str = "health",
    text: str = "",
) -> str:
    """An incident issue's body: its pair, then text"""
    found = mark(env, state, tag=tag, commit=commit, to=to, to_commit=to_commit, cause=cause)
    return _text(found.pair(), text)


def lane_proposal(lane: str, tag: str, text: str = "") -> str:
    """A lane proposal's body: its `propose lane=` and `tag` pairs, then text"""
    return _text(release_marks.lane_pairs(lane, Version.of_tag(tag)), text)


def deploy_proposal(env: str, tag: str | None, text: str = "") -> str:
    """A deploy proposal's body: its `propose deploy=` and `tag` pairs, then text; with no tag,
    the `propose` pair alone, as a proposal that names none"""
    if tag is None:
        visible, line = codec.render(Marker.of(release_marks.PROPOSE, release_marks.REPO, deploy=env))
        return _text(f"{visible}\n{line}", text)
    return _text(release_marks.deploy_pairs(env, Version.of_tag(tag)), text)


def stopped(reason: str, text: str = "") -> str:
    """Intake's stop record on a project's head: its `project-stopped` pair, then text"""
    return _text(intake_marks.stopped_pair(reason), text)


def held(text: str = "") -> str:
    """Intake's held comment on a request: its `intake-held` pair, then text"""
    return _text(intake_marks.held_pair(), text)
