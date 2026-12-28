"""Spec 160 part 3d (#2960): the release kinds, `propose`, `tag` and `incident`, and intake's
`project-stopped` and `intake-held`, are written through `marker_text.render` and read through
`release_marks` alone, from the pairs that open shipmill's own text. A legacy text holds none
(D-199). The release writers post through the GitHub client, never `shipmill gh`, whose guard
refuses a hand pair of these kinds on create and on edit; the session's kinds pass it. GitHub is a
fake and nothing reaches the network"""

import pytest

from shipmill.commands import marker_render
from shipmill.commands._doctor.label_rows import incident_rows
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label_registry import PROPOSAL
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.marks import intake_marks
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.hand import held
from shipmill.domain.release import release_marks
from shipmill.domain.release.incident_issue import Incident, read_incident
from shipmill.domain.release.version import Version
from shipmill.ops.deploy_proposal import deploy_marker
from shipmill.ops.operate_approve import approve
from shipmill.ops.refusal import Code, Refused
from shipmill.ops.release_proposal import Outcome, close_released, marker, propose
from shipmill.policy import Lane

from . import releases
from .conftest import Repo, at_day
from .test_app import REPO
from .test_autonomy import proposed, set_autonomy
from .test_operate import FakeHttp, configure, fail_three_times, failing, incident, minutes, run, setup
from .text_rules import checked, edit

__all__ = ["failing", "setup"]  # test_operate's fixtures, used here by name

LEGACY_LANE = "<!-- shipmill:propose lane=rc -->\nshipmill would release **v9.0.0** on the rc lane now, but ...\n"
LEGACY_DEPLOY = "<!-- shipmill:propose deploy=production -->\n<!-- shipmill:tag=v1.1.0rc1 -->\nshipmill would deploy\n"


def unread(flag: str, path: str) -> str:
    raise AssertionError(f"no body file is read here: {flag} {path}")


def created(body: str) -> list[str]:
    return ["issue", "create", "-R", REPO, "--title", "Ready to", "--body", body]


def edit_of(body: str) -> list[str]:
    return edit(body, "issues/9")


# -- writers: the pairs, and the lookups' byte-identical marker line ------------------------------


@pytest.mark.parametrize("lane", list(Lane))
def test_s160_3d_the_lane_proposals_marker_line_is_the_one_its_lookup_searches_for(lane: Lane) -> None:
    # propose.upsert finds a proposal by a substring of its body: the pair's marker line must be
    # byte for byte the line it opened with before spec 160, or each run opens a duplicate
    assert marker(lane) == f"<!-- shipmill:propose lane={lane} -->"
    assert marker(lane) in releases.lane_proposal(str(lane), "v1.0.0").splitlines()
    assert deploy_marker("production") == "<!-- shipmill:propose deploy=production -->"
    assert deploy_marker("production") in releases.deploy_proposal("production", "v1.0.0").splitlines()


def test_s160_3d_a_lane_proposal_opens_with_its_propose_and_tag_pairs(repo: Repo) -> None:
    repo.merge(1, "Added", "Feature A")
    set_autonomy(repo, 'release = "propose"\n')
    rc, _ = propose(repo.files, repo.policy, repo.github, proposed(repo, at_day(1)).proposals)
    body = repo.github.issues[rc.issue].body
    assert body.startswith(release_marks.lane_pairs("rc", Version.parse("1.1.0rc1")) + "\n")
    assert held(body)[1] == []  # every pair it writes parses


def test_s160_3d_a_legacy_lane_proposal_is_found_and_rewritten_in_place(repo: Repo) -> None:
    repo.merge(1, "Added", "Feature A")
    set_autonomy(repo, 'release = "propose"\n')
    old = repo.github.create_issue("Ready to release v9.0.0 on rc", LEGACY_LANE, (PROPOSAL,))
    rc, _ = propose(repo.files, repo.policy, repo.github, proposed(repo, at_day(1)).proposals)
    assert (rc.issue, rc.outcome) == (old, Outcome.UPDATED)  # no duplicate
    assert release_marks.proposed_tag(repo.github.issues[old].body) == Version.parse("1.1.0rc1")


# -- readers: close_released and approve read the tag pair, never prose ---------------------------


def test_s160_d12_close_released_reads_the_tag_pair_not_the_prose(repo: Repo) -> None:
    set_autonomy(repo, 'release = "propose"\n')
    later = releases.lane_proposal("rc", "v1.2.0rc1", "shipmill would release **v1.0.0rc1** on the rc lane now.")
    number = repo.github.create_issue("Ready to release v1.2.0rc1 on rc", later, (PROPOSAL,))
    done = close_released(repo.policy, repo.github, Lane.RC, Version.parse("1.1.0rc1"), None)
    assert done == f"proposal #{number} names v1.2.0rc1, later than v1.1.0rc1: left open"


def test_s160_d12_a_legacy_lane_proposal_names_no_tag_and_closes_as_another_versions(repo: Repo) -> None:
    # behaviour change: its `would release **v9.0.0**` is prose no reader reads (D-199)
    set_autonomy(repo, 'release = "propose"\n')
    number = repo.github.create_issue("Ready to release v9.0.0 on rc", marked(LEGACY_LANE), (PROPOSAL,))
    close_released(repo.policy, repo.github, Lane.RC, Version.parse("1.1.0rc1"), None)
    assert repo.github.closed[number] == (
        "Released v1.1.0rc1 on the rc lane. This issue proposed another version; the lane released v1.1.0rc1,"
        " so it is closed too."
    )


def test_s160_3d_a_legacy_deploy_proposal_names_no_tag_until_operate_rewrites_it(
    setup: tuple[Repo, FakeHttp],
) -> None:
    # a deploy in flight across the release: `--approve` refuses the legacy proposal, and the next
    # operate run finds it by its marker line and rewrites it in place, so approving works again
    repo, http = setup
    configure(repo, 'deploy.production = "propose"\n')
    number = repo.github.create_issue("Ready to promote v1.1.0rc1 to production", LEGACY_DEPLOY, (PROPOSAL,))
    with pytest.raises(ShipmillError, match=f"proposal #{number} names no tag; the next operate run rewrites it"):
        approve(repo.policy, repo.github, "production", dry_run=False)
    run(repo, http, minutes(61))
    assert list(repo.github.issues) == [number]
    assert release_marks.proposed_tag(repo.github.issues[number].body) == Version.parse("1.1.0rc1")
    assert approve(repo.policy, repo.github, "production", dry_run=False).startswith("dispatched deploy.yml")


# -- incidents: the pair, its state moves, and a legacy incident ---------------------------------


def test_s160_d10_an_incident_moves_its_opening_pair_and_keeps_the_rest(failing: tuple[Repo, FakeHttp]) -> None:
    repo, http = failing
    configure(repo, 'rollback = "propose"\n')
    fail_three_times(repo, http)
    body = incident(repo).body
    assert release_marks.incident(body) == releases.mark("production", "proposed", tag="v1.1.0rc1", to="v1.0.0")
    assert held(body)[1] == []
    found = Incident.read(incident(repo))
    assert found is not None
    moved = found.moved(release_marks.IncidentState.ROLLED_BACK, found.to)
    assert moved.splitlines()[2:] == body.splitlines()[2:]  # the visible line and the marker line alone change
    assert release_marks.incident(moved) == releases.mark("production", "rolled-back", tag="v1.1.0rc1", to="v1.0.0")


def test_s160_d3_an_open_legacy_incident_is_unread_so_a_second_one_opens(failing: tuple[Repo, FakeHttp]) -> None:
    # behaviour change: an incident opened before spec 160 is not found, so operate opens another
    # and rolls back again; the release note says to close it first, and doctor and watch warn
    repo, http = failing
    legacy = "<!-- shipmill:incident env=production tag=v1.1.0rc1 to=v1.0.0 state=failing -->\n**production** failed."
    old = repo.github.create_issue("Incident: production fails its health checks on v1.1.0rc1", legacy, ("incident",))
    assert read_incident(repo.github.issues[old]) is None
    [check] = incident_rows(repo.policy, repo.github)
    assert (check.status, check.name) == ("WARN", "incidents") and f"#{old} is open" in check.detail
    found = fail_three_times(repo, http)
    assert len(repo.github.issues) == 2 and "opened incident" in found["production"].action
    assert [c.detail for c in incident_rows(repo.policy, repo.github)] == [check.detail]  # the new one is read


def test_s160_d3_doctor_checks_no_incident_without_environments(repo: Repo) -> None:
    repo.github.create_issue("Incident: by hand", "down", ("incident",))
    assert incident_rows(repo.policy, repo.github) == []
    assert incident_rows(repo.policy, None) == []


# -- the guard: a hand pair of a release kind is refused; the session's kinds pass ---------------


@pytest.mark.parametrize(
    "body",
    [
        releases.lane_proposal("stable", "v1.0.0"),
        releases.deploy_proposal("production", "v1.0.0"),
        releases.incident("production", "proposed", tag="v1.1.0", to="v1.0.0"),
        releases.incident("production", "proposed", commit="a" * 40, to_commit="b" * 40),
    ],
    ids=["lane proposal", "deploy proposal", "tag incident", "commit incident"],
)
def test_s160_3d_a_hand_written_release_pair_is_refused_on_create_and_on_edit(body: str) -> None:
    with pytest.raises(Refused) as raised:
        checked(created(body))
    assert raised.value.refusals[0].code is Code.WRITER_BY_OPERATION
    with pytest.raises(Refused) as raised:
        checked(edit_of(body), was=marked("A note."))
    assert raised.value.refusals[0].code is Code.WRITER_BY_OPERATION


def test_s160_3d_an_edit_of_an_incidents_state_by_hand_is_refused_and_one_keeping_it_passes() -> None:
    current = releases.incident("production", "failing", tag="v1.1.0", to="v1.0.0", text="Failing.")
    stopped = releases.incident("production", "stopped", tag="v1.1.0", to="v1.0.0", text="Failing.")
    with pytest.raises(Refused) as raised:
        checked(edit_of(stopped), was=current)  # operate moves the state, through the GitHub client
    assert raised.value.refusals[0].code is Code.WRITER_BY_OPERATION
    checked(edit_of(current.replace("Failing.", "Failing; a hotfix is on its way.")), was=current)


@pytest.mark.parametrize(("kind", "keys"), [("project-stopped", ["reason=out of budget"]), ("intake-held", [])])
def test_s160_d1_the_session_renders_and_posts_its_intake_pairs(kind: str, keys: list[str]) -> None:
    body = marked(f"{marker_render.render(kind, keys, REPO)}\nWhy, for people.")
    checked(created(body))
    checked(created(body))
    assert intake_marks.stop_reason(body) == "out of budget" if kind == "project-stopped" else intake_marks.held(body)


@pytest.mark.parametrize("line", ["<!-- shipmill:intake-held -->", "<!-- shipmill:project-stopped -->"])
def test_s160_3d_the_legacy_intake_spellings_are_refused_as_malformed(line: str) -> None:
    with pytest.raises(Refused) as raised:
        checked(created(f"{line}\nWaits for room."))
    assert raised.value.refusals[0].code is Code.MARKER_MALFORMED


@pytest.mark.parametrize("kind", ["propose", "tag", "incident"])
def test_s160_3d_marker_render_refuses_the_release_kinds(kind: str) -> None:
    with pytest.raises(Refused, match="never by a session"):
        marker_render.render(kind, [], REPO)


# -- reading: only the opening pair of shipmill's own text counts --------------------------------


def test_s160_3d_a_pair_further_down_or_in_a_persons_text_counts_for_nothing() -> None:
    pair = releases.incident("production", tag="v1.1.0")
    assert release_marks.incident(pair) is not None
    assert release_marks.incident(marked(f"A note first.\n\n{pair}")) is None  # quoted, not opening
    assert release_marks.incident(pair.replace(marked("x").splitlines()[-1], "")) is None  # no agent marker
    held = releases.held("Waits for room.")
    assert intake_marks.held(held) and not intake_marks.held(releases.stopped("moved"))
    assert release_marks.proposal(releases.incident("production", tag="v1.1.0")) is None
    assert read_incident(LabelledIssue(5, "t", releases.lane_proposal("rc", "v1.0.0"))) is None
