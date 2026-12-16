"""Spec 160 part 3d (D2): `shipmill gh` refuses a pair of a kind whose `model.MARKS` writers lack
the session (WRITER_BY_OPERATION, S-160-3): written by hand on a new text, opening or further down,
or added or changed by an edit against the body it replaces. Each operation's own route passes its
own kinds, on create and on its later edits, and only those: a hand pair of another kind in a text
it carries is refused all the same. GitHub is a fake and nothing reaches the network"""

from pathlib import Path

import pytest

from shipmill import cli, marker_text, review_marks
from shipmill.agent_marker import marked
from shipmill.app_gh import (
    NO_PAIRS,
    OPERATION_WRITES,
    STATUS_PAIRS,
    BodyEdit,
    ComposedPairs,
    hold_edit_by_operation,
    hold_wait_by_operation,
    hold_writer_by_operation,
)
from shipmill.errors import ReleaseError
from shipmill.model import MARKS, Marker, MarkKind, Writer
from shipmill.operations import Code, Refused
from shipmill.readings import bodies
from shipmill.review_record import Request, Verdict, record

from . import reviews
from .test_app import REPO
from .test_app_gh import Host, ItemReads, Runner, as_app_1484
from .test_review_record import HEAD, FakeHub, available, clean, report
from .test_s160_marker_text import _value
from .test_status_comment import COMMENTS, Thread, as_app, host, run

__all__ = ["as_app", "host"]  # the status tests' fixtures, used here by name

NOT_SESSION = sorted(name for name, kind in MARKS.items() if Writer.SESSION not in kind.writers)


def sample(name: str) -> str:
    """A well-formed pair of kind name, its visible line over its marker line, as a session could
    copy it by hand: its required keys, and the first of its one_of keys"""
    kind: MarkKind = MARKS[name]
    values = {key.name: _value(key, 0) for key in kind.keys if key.required}
    if kind.one_of:
        first = kind.key(kind.one_of[0])
        assert first is not None
        values[first.name] = _value(first, 0)
    visible, line = marker_text.render(Marker(name, values, REPO))
    return f"{visible}\n{line}"


def unread(flag: str, path: str) -> str:
    raise AssertionError(f"no body file is read here: {flag} {path}")


def read_file(flag: str, path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def comment(body: str) -> list[str]:
    return ["issue", "comment", "41", "-R", REPO, "--body", marked(body)]


def edit_of(body: str, path: str = "issues/comments/9") -> BodyEdit:
    return BodyEdit("gh api", REPO, path, marked(body), (), (), (), True, True)


def code_of(raised: pytest.ExceptionInfo[Refused]) -> Code:
    return raised.value.refusals[0].code


# -- the mapping: every kind no session writes names its command ---------------------------------


def test_s160_3_every_kind_no_session_writes_names_the_command_that_writes_it() -> None:
    assert sorted(OPERATION_WRITES) == NOT_SESSION
    assert "withdrawn" not in NOT_SESSION  # needs-decision.md's template: a session takes its question back


def test_s160_3_a_route_composes_only_kinds_no_session_writes() -> None:
    with pytest.raises(ReleaseError, match="verdict is no kind an operation alone writes"):
        ComposedPairs.of("verdict")


# -- a hand pair on a new text, and on an edit ---------------------------------------------------


@pytest.mark.parametrize("kind", NOT_SESSION)
def test_s160_3_a_hand_pair_of_each_kind_no_session_writes_is_refused_on_create(kind: str) -> None:
    for body in (sample(kind), f"Some prose first.\n\n{sample(kind)}\n\nAnd after."):
        with pytest.raises(Refused) as raised:
            hold_writer_by_operation(comment(body), NO_PAIRS, unread)
        assert code_of(raised) is Code.WRITER_BY_OPERATION
        assert f"a `{kind}` pair, which `" in raised.value.refusals[0].message
        assert OPERATION_WRITES[kind].split(" <", 1)[0] in (raised.value.refusals[0].fix or "")


@pytest.mark.parametrize("kind", NOT_SESSION)
def test_s160_3_an_edit_that_adds_a_pair_of_each_kind_no_session_writes_is_refused(kind: str) -> None:
    with pytest.raises(Refused) as raised:
        hold_edit_by_operation(edit_of(f"A note.\n\n{sample(kind)}"), marked("A note."))
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    assert "adds or changes a pair" in raised.value.refusals[0].message
    hold_edit_by_operation(edit_of(f"A note, edited.\n\n{sample(kind)}"), marked(f"A note.\n\n{sample(kind)}"))


def test_s160_3_a_session_writes_its_own_kinds_and_quotes_others_without_their_marker_line() -> None:
    hold_writer_by_operation(comment(reviews.pair("writer", session="a").splitlines()[0]), NO_PAIRS, unread)
    for kind in ("still-waits", "verdict", "item", "withdrawn", "handoff"):
        hold_writer_by_operation(comment(f"Text.\n\n{sample(kind)}"), NO_PAIRS, unread)


# -- review, findings, writer: the review record's route and the hand routes around it ------------


def recorded(tmp_path: Path, verdict: Verdict, findings: str | None = None) -> str:
    hub = FakeHub()
    record(Request(41, HEAD, verdict, report(tmp_path), reviews.WRITER, findings), hub, available, clean)
    hub_args = ["api", "-X", "POST", f"repos/{REPO}/pulls/41/reviews", "-f", "event=COMMENT"]
    body = hub.posts[0][2]
    hold_writer_by_operation([*hub_args, "-f", f"body={marked(body)}"], cli.REVIEW_PAIRS, unread)  # its own route
    with pytest.raises(Refused) as raised:  # the same body by hand
        hold_writer_by_operation([*hub_args, "-f", f"body={marked(body)}"], NO_PAIRS, unread)
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    return marked(body)


def test_s160_3_review_record_passes_and_the_same_review_by_hand_is_refused(tmp_path: Path) -> None:
    body = recorded(tmp_path, Verdict.REFUSE, "confirmed=1,rejected=0,minor=0")
    assert review_marks.read(body) == review_marks.Record("refuse", review_marks.Counts(1, 0, 0), reviews.WRITER)
    # pr review and a comment are written bodies too
    for args in (["pr", "review", "41", "--comment", "--body", body], comment(body)):
        with pytest.raises(Refused) as raised:
            hold_writer_by_operation(args, NO_PAIRS, unread)
        assert code_of(raised) is Code.WRITER_BY_OPERATION


def test_s160_3_a_review_edited_from_refuse_to_merge_is_refused_and_an_edit_keeping_it_passes(tmp_path: Path) -> None:
    refused = recorded(tmp_path, Verdict.REFUSE, "confirmed=1,rejected=0,minor=0")
    merge = refused.replace("verdict: refuse", "verdict: merge").replace("verdict=refuse", "verdict=merge")
    assert review_marks.verdict(merge) == "merge"
    path = "pulls/41/reviews/9"
    with pytest.raises(Refused) as raised:
        hold_edit_by_operation(edit_of(merge, path), refused)
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    hold_edit_by_operation(edit_of(refused.replace("No findings.", "No findings, edited."), path), refused)
    hold_edit_by_operation(edit_of(merge, path), refused, composed=cli.REVIEW_PAIRS)  # its own route


def test_s160_3_a_hand_review_pair_posted_through_shipmill_gh_never_reaches_gh(tmp_path: Path, host: Host) -> None:
    body = reviews.body("merge")
    args = ["api", "-X", "POST", f"repos/{REPO}/pulls/41/reviews", "-f", "event=COMMENT", "-f", f"body={body}"]
    runner = Runner()
    with pytest.raises(Refused) as raised:
        as_app_1484(tmp_path, host, args, ItemReads([]), runner=runner)
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    assert "a `review` pair, which `" in raised.value.refusals[0].message
    assert (raised.value.refusals[0].fix or "").endswith("review record")
    assert runner.calls == []


def test_s160_3_a_hand_pair_in_a_review_report_is_refused_on_review_records_route(tmp_path: Path) -> None:
    hub = FakeHub()
    report(tmp_path, f"Verdict: MERGE\n\n{sample('decided')}\n")
    record(Request(41, HEAD, Verdict.MERGE, tmp_path / "report.md", reviews.WRITER), hub, available, clean)
    args = ["api", "-X", "POST", f"repos/{REPO}/pulls/41/reviews", "-f", f"body={marked(hub.posts[0][2])}"]
    with pytest.raises(Refused) as raised:
        hold_writer_by_operation(args, cli.REVIEW_PAIRS, unread)
    assert "a `decided` pair" in raised.value.refusals[0].message


# -- every other route passes its own kinds, on create and on its later edits ----------------------

ROUTES = {
    "pool": (cli.POOL_PAIRS, ("pool-review", "pool-run", "pool-state", "decided")),
    "relay": (cli.RELAY_PAIRS, ("relay", "decision-note")),
    "asking": (cli.ASKING_PAIRS, ("needs-decision", "relay-refused", "decided")),
    "revert": (cli.REVERT_PAIRS, ("reverted",)),
    "readings": (cli.READINGS_PAIRS, ("readings", "read")),
    "wait": (cli.WAIT_PAIRS, ("waits-on",)),
    "review": (cli.REVIEW_PAIRS, ("review", "findings", "writer")),
    "status": (STATUS_PAIRS, ("status",)),
}


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_s160_3_each_route_passes_its_own_kinds_on_create_and_later_edits(route: str) -> None:
    composed, kinds = ROUTES[route]
    assert composed.kinds == frozenset(kinds)
    for kind in kinds:
        body = f"{sample(kind)}\n\nThe operation's text."
        hold_writer_by_operation(comment(body), composed, unread)
        with pytest.raises(Refused):
            hold_writer_by_operation(comment(body), NO_PAIRS, unread)
        # its later edit, keeping the pair or changing it (a pool run's digests, a readings line)
        hold_edit_by_operation(edit_of(f"{body}\nEdited."), marked(body), composed=composed)
        hold_edit_by_operation(edit_of(body), marked("The comment before."), composed=composed)
    other = next(kind for kind in ("review", "decided") if kind not in kinds)
    with pytest.raises(Refused) as raised:  # a hand pair of another kind in a text the route carries
        hold_writer_by_operation(comment(f"{sample(kinds[0])}\n\nText.\n\n{sample(other)}"), composed, unread)
    assert f"a `{other}` pair" in raised.value.refusals[0].message


def test_s160_3_readings_records_own_comments_pass_on_create_and_on_their_patch() -> None:
    first = Marker.of("read", REPO, of="3141592653", edited="2026-12-15T09:12:44Z", v=1, holds=["#12"])
    second = Marker.of("read", REPO, of="3141592653", edited="2026-12-16T09:00:00Z", v=1)
    (created,), (patched,) = bodies([first], REPO), bodies([second], REPO)
    hold_writer_by_operation(["issue", "comment", "41", "--body", created], cli.READINGS_PAIRS, unread)
    route = f"repos/{REPO}/issues/comments/9"
    hold_edit_by_operation(edit_of(patched, route), created, composed=cli.READINGS_PAIRS)
    with pytest.raises(Refused):  # the same reading changed by hand
        hold_edit_by_operation(edit_of(patched, route), created)


# -- the status comment: `--status` creates it and PATCHes it on every write ---------------------


def test_s160_3_status_creates_then_patches_its_comment_through_the_guard(
    tmp_path: Path, host: Host, as_app: tuple[Path, Path]
) -> None:
    root, key = as_app
    thread = Thread(comments=[(1, "amy", "A first comment")])
    for step in ("Rebased on main", "CI pending", "Done"):
        assert run(root, host, thread, ["issue", "comment", "5", "--status", "--body", step], app=key)[0] == 0
    assert thread.writes[0][:2] == ["api", COMMENTS]
    assert [w[:3] for w in thread.writes[1:]] == [["api", "-X", "PATCH"]] * 2


def test_s160_3_a_status_text_holding_a_hand_pair_is_refused(
    tmp_path: Path, host: Host, as_app: tuple[Path, Path]
) -> None:
    root, key = as_app
    thread = Thread(comments=[(1, "amy", "A first comment")])
    with pytest.raises(Refused) as raised:
        run(
            root, host, thread, ["issue", "comment", "5", "--status", "--body", f"Done.\n\n{sample('review')}"], app=key
        )
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    assert thread.writes == []


def test_s160_3_the_status_route_passes_its_grammar_pair_on_create_and_patch() -> None:
    # status moves to the grammar in 3d-7 (D5); its route passes the pair it composes already
    body = f"{sample('status')}\n\nRebased on main."
    hold_writer_by_operation(comment(body), STATUS_PAIRS, unread)
    hold_edit_by_operation(edit_of(f"{sample('status')}\n\nCI pending."), marked(body))  # a PATCH keeps the pair


def test_s160_3_a_hand_comment_patch_adding_a_pair_never_reaches_gh(
    tmp_path: Path, host: Host, as_app: tuple[Path, Path]
) -> None:
    root, key = as_app
    thread = Thread(comments=[(7, "shipmill-demo[bot]", marked("A note."))])
    patch = ["api", "-X", "PATCH", f"repos/{REPO}/issues/comments/7", "-f", f"body=A note.\n\n{sample('waits-on')}"]
    with pytest.raises(Refused) as raised:
        run(root, host, thread, patch, app=key)
    assert code_of(raised) is Code.WAIT_BY_OPERATION  # waits-on's own guard reads the pair first
    patch[-1] = f"body=A note.\n\n{sample('decided')}"
    with pytest.raises(Refused) as raised:
        run(root, host, thread, patch, app=key)
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    assert all(w[:2] != ["api", "-X"] for w in thread.writes)


# -- waits-on: its guard reads any line, not the first alone -------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "<!-- shipmill:waits-on #12 -->\nOn hold: waits on #12",
        "On hold: waits on #12\n<!-- shipmill:waits-on #12 -->",
        "Waits on acme/widgets#12.\n<!-- shipmill:waits-on item=acme/widgets#12 -->",
        "Prose first.\n\nWaits on acme/widgets#12.\n<!-- shipmill:waits-on item=acme/widgets#12 -->",
    ],
)
def test_s160_3_a_waits_on_pair_anywhere_in_a_comment_is_refused(body: str) -> None:
    with pytest.raises(Refused) as raised:
        hold_wait_by_operation(comment(body), False)
    assert code_of(raised) is Code.WAIT_BY_OPERATION
    hold_wait_by_operation(comment(body), True)  # `shipmill wait`'s own route
    with pytest.raises(Refused) as raised:
        hold_wait_by_operation([], False, edit_of(body))
    assert code_of(raised) is Code.WAIT_BY_OPERATION


def test_s160_3_a_pending_reviews_submission_with_a_hand_pair_is_refused(tmp_path: Path) -> None:
    """A pending review created without a pair, then submitted with one in its body, is refused too"""
    route = f"repos/{REPO}/pulls/41/reviews/9/events"
    body = reviews.body("merge")
    file = tmp_path / "review.md"
    file.write_text(body, encoding="utf-8")
    for field in (["-f", f"body={body}"], ["-F", f"body=@{file}"]):
        with pytest.raises(Refused) as raised:
            hold_writer_by_operation(["api", "-X", "POST", route, "-f", "event=COMMENT", *field], NO_PAIRS, read_file)
        assert code_of(raised) is Code.WRITER_BY_OPERATION
    plain = ["api", "-X", "POST", route, "-f", "event=COMMENT", "-f", "body=Looks right."]
    hold_writer_by_operation(plain, NO_PAIRS, unread)
    with pytest.raises(ReleaseError, match="reading its body from stdin is refused"):
        hold_writer_by_operation(["api", "-X", "POST", route, "-F", "body=@-"], NO_PAIRS, unread)
