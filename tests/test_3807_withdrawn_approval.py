"""S-055-14, amended by #3807: a person's later Request changes withdraws that person's own approval at the
merge gate's review step"""

import pytest

from shipmill.domain.gate.review_facts import GivenReview, PullCommit
from shipmill.domain.marks import agent_marker
from shipmill.ops.gate_review import HeadReview

from .test_pr_gate import BOT, WRITER, recorded

HEAD, OLDER = "a" * 40, "b" * 40
WHY = f"no review of {HEAD[:7]} on record; review it, then record it with shipmill review record"


def by(login: str, state: str, commit: str | None = HEAD, body: str = "") -> GivenReview:
    return GivenReview(state, login, False, "OWNER", body, commit, "2026-12-29T10:00:00Z")


def missing(*reviews: GivenReview) -> str:
    commits = (PullCommit(HEAD, frozenset({"another-session"}), 1),)
    return HeadReview(7, HEAD, BOT, lambda commit: False, lambda: commits).missing(reviews)


APPROVED, REFUSED = by("amy", "APPROVED"), by("amy", "CHANGES_REQUESTED")


@pytest.mark.parametrize(
    "reviews",
    [
        pytest.param([APPROVED, REFUSED], id="at the head"),
        pytest.param([APPROVED, by("Amy", "CHANGES_REQUESTED")], id="logins ignore case"),
        pytest.param([APPROVED, by("amy", "CHANGES_REQUESTED", OLDER)], id="on an older commit"),
        pytest.param([APPROVED, by("amy", "CHANGES_REQUESTED", None)], id="on no commit"),
        pytest.param([APPROVED, APPROVED, REFUSED], id="after two approvals"),
        pytest.param([APPROVED, REFUSED, by("amy", "COMMENTED")], id="a comment restores nothing"),
        pytest.param([APPROVED, REFUSED, by("amy", "APPROVED", OLDER)], id="a new approval of another head"),
    ],
)
def test_s055_14_a_persons_later_request_for_changes_withdraws_their_approval(reviews: list[GivenReview]) -> None:
    assert missing(*reviews) == WHY


@pytest.mark.parametrize(
    "reviews",
    [
        pytest.param([REFUSED, APPROVED], id="the approval is the later one"),
        pytest.param([APPROVED, REFUSED, APPROVED], id="a new approval after it"),
        pytest.param([by("bob", "APPROVED"), APPROVED, REFUSED], id="another person's approval before"),
        pytest.param([APPROVED, REFUSED, by("bob", "APPROVED")], id="another person's approval after"),
        pytest.param([APPROVED, by("bob", "CHANGES_REQUESTED")], id="another person's request for changes"),
        pytest.param([APPROVED, by("amy", "COMMENTED")], id="a later comment"),
        pytest.param(
            [APPROVED, by("amy", "CHANGES_REQUESTED", body=agent_marker.MARKER)], id="an agent's is no person's (D-62)"
        ),
    ],
)
def test_s055_14_an_approval_nobody_withdrew_covers_the_head(reviews: list[GivenReview]) -> None:
    assert missing(*reviews) == ""


def test_s055_14_a_request_for_changes_leaves_the_apps_merge_record_as_it_was() -> None:
    record = recorded("merge", HEAD, WRITER)
    given = GivenReview(record["state"], BOT, True, "NONE", record["body"], HEAD, None)
    assert missing(given, REFUSED) == ""
