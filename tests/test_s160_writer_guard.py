"""Spec 160 part 3d (D2): `shipmill gh` refuses a pair of a kind whose `model.MARKS` writers lack
the session (WRITER_BY_OPERATION, S-160-3): written by hand on a new text, opening or further down,
or added or changed by an edit against the body it replaces. Each operation's own route passes its
own kinds, on create and on its later edits, and only those: a hand pair of another kind in a text
it carries is refused all the same. GitHub is a fake and nothing reaches the network"""

from pathlib import Path

import pytest

from shipmill import cli, marker_text
from shipmill.agent_marker import marked
from shipmill.app_gh import ComposedPairs
from shipmill.domain.items.readings import bodies
from shipmill.domain.marks import review_marks
from shipmill.domain.marks.hand import OPERATION_WRITES
from shipmill.errors import ReleaseError
from shipmill.model import MARKS, Marker, MarkKind, Writer
from shipmill.operations import Code, Refused

from . import reviews
from .test_app import REPO
from .test_app_gh import Host, ItemReads, Runner, as_app_1484
from .test_progress_wait import Item, shipmill
from .test_progress_wait import as_app as as_app  # noqa: F401  (a fixture)
from .test_progress_wait import host as host  # noqa: F401  (a fixture)
from .test_s160_marker_text import _value
from .text_rules import checked, edit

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


def edit_of(body: str, path: str = "issues/comments/9") -> list[str]:
    return edit(body, path)


def code_of(raised: pytest.ExceptionInfo[Refused]) -> Code:
    return raised.value.refusals[0].code


# -- the mapping: every kind no session writes names its command ---------------------------------


def test_s160_3_every_kind_no_session_writes_names_the_command_that_writes_it() -> None:
    assert sorted(OPERATION_WRITES) == NOT_SESSION
    assert "withdrawn" not in NOT_SESSION  # needs-decision.md's template: a session takes its question back


def test_s160_3_a_route_composes_only_kinds_no_session_writes() -> None:
    with pytest.raises(ReleaseError, match="verdict is no kind an operation alone writes"):
        ComposedPairs.of("verdict")


BY_OPERATION = {  # a comment's records, each refused by its own operation's rule first
    "decided": Code.DECIDED_BY_OPERATION,
    "needs-decision": Code.QUESTION_BY_OPERATION,
    "relay": Code.RELAY_BY_OPERATION,
    "waits-on": Code.WAIT_BY_OPERATION,
}


# -- a hand pair on a new text, and on an edit ---------------------------------------------------


@pytest.mark.parametrize("kind", NOT_SESSION)
def test_s160_3_a_hand_pair_of_each_kind_no_session_writes_is_refused_on_create(kind: str) -> None:
    for body in (sample(kind), f"Some prose first.\n\n{sample(kind)}\n\nAnd after."):
        with pytest.raises(Refused) as raised:
            checked(comment(body))
        if code_of(raised) is not Code.WRITER_BY_OPERATION:
            assert code_of(raised) is BY_OPERATION[kind]
            continue
        assert f"a `{kind}` pair, which `" in raised.value.refusals[0].message
        assert OPERATION_WRITES[kind].split(" <", 1)[0] in (raised.value.refusals[0].fix or "")


@pytest.mark.parametrize("kind", NOT_SESSION)
def test_s160_3_an_edit_that_adds_a_pair_of_each_kind_no_session_writes_is_refused(kind: str) -> None:
    with pytest.raises(Refused) as raised:
        checked(edit_of(f"A note.\n\n{sample(kind)}"), was=marked("A note."))
    if kind == "waits-on":  # whose rule holds an edit too, the pair kept or not
        assert code_of(raised) is Code.WAIT_BY_OPERATION
        return
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    assert "adds or changes a pair" in raised.value.refusals[0].message
    checked(edit_of(f"A note, edited.\n\n{sample(kind)}"), was=marked(f"A note.\n\n{sample(kind)}"))


def test_s160_3_a_session_writes_its_own_kinds_and_quotes_others_without_their_marker_line() -> None:
    checked(comment(reviews.pair("writer", session="a").splitlines()[0]))
    for kind in ("still-waits", "verdict", "item", "withdrawn", "handoff"):
        checked(comment(f"Text.\n\n{sample(kind)}"))


# -- review, findings, writer: the review record's route and the hand routes around it ------------


REFUSED = reviews.body("refuse", (1, 0, 0))


def test_s160_3_a_review_record_by_hand_is_refused() -> None:
    assert review_marks.read(REFUSED) == review_marks.Record("refuse", review_marks.Counts(1, 0, 0), reviews.WRITER)
    posted = ["api", "-X", "POST", f"repos/{REPO}/pulls/41/reviews", "-f", "event=COMMENT", "-f", f"body={REFUSED}"]
    # pr review and a comment are written bodies too
    for args in (posted, ["pr", "review", "41", "--comment", "--body", REFUSED], comment(REFUSED)):
        with pytest.raises(Refused) as raised:
            checked(args)
        assert code_of(raised) is Code.WRITER_BY_OPERATION


def test_s160_3_a_review_edited_from_refuse_to_merge_is_refused_and_an_edit_keeping_it_passes() -> None:
    merge = REFUSED.replace("verdict: refuse", "verdict: merge").replace("verdict=refuse", "verdict=merge")
    assert review_marks.verdict(merge) == "merge"
    path = "pulls/41/reviews/9"
    with pytest.raises(Refused) as raised:
        checked(edit_of(merge, path), was=REFUSED)
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    checked(edit_of(REFUSED.replace(reviews.REPORT, "The report, edited."), path), was=REFUSED)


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


# -- every route passes its own kinds, on create and on its later edits ----------------------

ROUTES = {
    "pool": (cli.POOL_PAIRS, ("pool-review", "pool-run", "pool-state", "decided")),
    "revert": (cli.REVERT_PAIRS, ("reverted",)),
    "wait": (cli.WAIT_PAIRS, ("waits-on",)),
}


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_s160_3_each_route_passes_its_own_kinds_on_create_and_later_edits(route: str) -> None:
    composed, kinds = ROUTES[route]
    assert composed.kinds == frozenset(kinds)
    for kind in kinds:
        body = f"{sample(kind)}\n\nThe operation's text."
        checked(comment(body), composed, record=True)
        with pytest.raises(Refused):
            checked(comment(body))
        # its later edit, keeping the pair or changing it (a pool run's digests, a readings line)
        checked(edit_of(f"{body}\nEdited."), composed, record=True, was=marked(body))
        checked(edit_of(body), composed, record=True, was=marked("The comment before."))
    other = next(kind for kind in ("review", "decided") if kind not in kinds)
    with pytest.raises(Refused) as raised:  # a hand pair of another kind in a text the route carries
        checked(comment(f"{sample(kinds[0])}\n\nText.\n\n{sample(other)}"), composed, record=True)
    assert f"a `{other}` pair" in raised.value.refusals[0].message


def test_s160_3_a_readings_comment_written_or_changed_by_hand_is_refused() -> None:
    first = Marker.of("read", REPO, of="3141592653", edited="2026-12-15T09:12:44Z", v=1, holds=["#12"])
    second = Marker.of("read", REPO, of="3141592653", edited="2026-12-16T09:00:00Z", v=1)
    (created,), (patched,) = bodies([first], REPO), bodies([second], REPO)
    with pytest.raises(Refused):
        checked(["issue", "comment", "41", "--body", created])
    with pytest.raises(Refused):
        checked(edit_of(patched, f"repos/{REPO}/issues/comments/9"), was=created)


# -- the status comment: `--status` creates it and PATCHes it on every write ---------------------


def test_s160_3_a_hand_comment_patch_adding_a_pair_never_reaches_gh(
    tmp_path: Path, host: Host, as_app: tuple[Path, Path]
) -> None:
    root, key = as_app
    item = Item(comments=[(7, "shipmill-demo[bot]", marked("A note."))])
    patch = ["api", "-X", "PATCH", f"repos/{REPO}/issues/comments/7", "-f", f"body=A note.\n\n{sample('waits-on')}"]
    with pytest.raises(Refused) as raised:
        shipmill(root, host, item, ["gh", *patch], key)
    assert code_of(raised) is Code.WAIT_BY_OPERATION  # waits-on's own guard reads the pair first
    patch[-1] = f"body=A note.\n\n{sample('decided')}"
    with pytest.raises(Refused) as raised:
        shipmill(root, host, item, ["gh", *patch], key)
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    assert all(w[:2] != ["api", "-X"] for w in item.writes)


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
        checked(comment(body))
    assert code_of(raised) is Code.WAIT_BY_OPERATION
    if "item=" in body:
        checked(comment(body), cli.WAIT_PAIRS)  # `shipmill wait`'s own route
    with pytest.raises(Refused) as raised:
        checked(edit_of(body))
    assert code_of(raised) is Code.WAIT_BY_OPERATION


def test_s160_3_a_pending_reviews_submission_with_a_hand_pair_is_refused(tmp_path: Path) -> None:
    """A pending review created without a pair, then submitted with one in its body, is refused too"""
    route = f"repos/{REPO}/pulls/41/reviews/9/events"
    body = reviews.body("merge")
    file = tmp_path / "review.md"
    file.write_text(body, encoding="utf-8")
    for field in (["-f", f"body={body}"], ["-F", f"body=@{file}"]):
        with pytest.raises(Refused) as raised:
            checked(["api", "-X", "POST", route, "-f", "event=COMMENT", *field], read=read_file)
        assert code_of(raised) is Code.WRITER_BY_OPERATION
    plain = ["api", "-X", "POST", route, "-f", "event=COMMENT", "-f", "body=Looks right."]
    checked(plain)
    with pytest.raises(ReleaseError, match="reading its body from stdin is refused"):
        checked(["api", "-X", "POST", route, "-F", "body=@-"])
