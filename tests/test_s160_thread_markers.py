"""Spec 160 part 3d (#2960, slice 3d-6): the session's thread kinds, `handoff`, `still-waits`,
`verified`, `close-confirmed`, `check` and `veto-handled`, written as the pair `marker render`
prints (D1) or, for the App's verified close, through `marker_text.render`, and read through
`thread_marks` alone (S-160-7). A check-after names its time or is malformed (D7); a person's
hand-typed pair counts for nothing (D18); a legacy spelling is unread (D-199). Each kind passes
`shipmill gh`'s guards on create and on a later edit (S-160-3)"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill import item_rules, marker_text, thread_marks
from shipmill.agent_marker import marked
from shipmill.app import OPTIONAL_PERMISSIONS
from shipmill.app_gh import (
    NO_PAIRS,
    body_edit,
    hold_edit_by_operation,
    hold_malformed_markers,
    hold_writer_by_operation,
)
from shipmill.commands.marker_render import render
from shipmill.domain.measures import thread_answers
from shipmill.model import ItemRef, Malformed, Marker
from shipmill.operations import Code, Refused
from shipmill.permission_notice import verified
from shipmill.thread_marks import CheckKind, CheckMark, HandOffMark

from . import threads

REPO = "acme/web"
BOT = "shipmill-acme[bot]"
AT = dt.datetime(2026, 9, 20, 6, 16, tzinfo=dt.UTC)
# each kind's keys as `marker render` takes them, and the pair it prints
RENDERED = {
    "handoff": (["check=yes", "step=Merge #97", "waits=#9,acme/api#4"], "Hand-off with a check: Merge #97;"),
    "still-waits": ([], "Still waits."),
    "verified": ([], "Verified."),
    "close-confirmed": ([], "Close confirmed."),
    "check": (["state=after", "after=2026-09-20T06:16:00Z"], "Check after"),
    "veto-handled": (["zone=triage-verdict"], "Veto handled"),
}
LEGACY = (
    "<!-- shipmill:handoff -->\n> Merge #97",
    "<!-- shipmill:verified -->\nChecked.",
    "<!-- shipmill:still-waits -->\nIt waits.",
    "<!-- shipmill:close-confirmed -->\nThe close is right.",
    "<!-- shipmill:check-failed -->\nIt failed.",
    "<!-- shipmill:check-waiting -->\n`@bob` runs it.",
    "<!-- shipmill:check-after 2026-09-20T06:16:00Z -->\nThe deploy lands then.",
    "<!-- shipmill:veto-handled zone=triage-verdict -->\nReverted.",
)


def read_file(flag: str, path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def code_of(raised: pytest.ExceptionInfo[Refused]) -> Code:
    return raised.value.refusals[0].code


def by(body: str, login: str = BOT, association: str = "NONE", at: str = "2026-10-20T10:00:00Z") -> dict[str, object]:
    kind = "Bot" if login.endswith("[bot]") else "User"
    return {
        "body": body,
        "createdAt": at,
        "author": {"__typename": kind, "login": login.removesuffix("[bot]")},
        "authorAssociation": association,
    }


# -- the writers write the grammar (S-160-7, D1) ------------------------------------------------


@pytest.mark.parametrize("kind", thread_marks.KINDS)
def test_s160_3_marker_render_prints_each_thread_kind_and_it_reads_back(kind: str) -> None:
    keys, visible = RENDERED[kind]
    printed = render(kind, keys, REPO)
    assert printed.startswith(visible) and f"<!-- shipmill:{kind}" in printed.splitlines()[1]
    assert thread_marks.kind(marked(f"{printed}\nWhat the session did.")) == kind


def test_s160_7_the_readers_read_each_pairs_keys() -> None:
    handoff = marked(render("handoff", RENDERED["handoff"][0], REPO))
    assert thread_marks.handoff_of(thread_marks.opening(handoff, REPO)) == HandOffMark(
        "Merge #97", (ItemRef(REPO, 9), ItemRef("acme/api", 4)), check=True
    )
    after = marked(render("check", RENDERED["check"][0], REPO))
    assert thread_marks.check(after) == CheckMark(CheckKind.AFTER, after=AT)
    waiting = marked(render("check", ["state=waiting", "who=bob"], REPO))
    assert thread_marks.check(waiting) == CheckMark(CheckKind.WAITING, who="bob")
    assert waiting.startswith("Check waiting on `@bob`.\n")  # a code span, no email (D-61)
    assert thread_marks.check(marked(render("check", ["state=failed"], REPO))) == CheckMark(CheckKind.FAILED)
    handled = marked(render("veto-handled", ["zone=security"], REPO))
    assert thread_marks.veto_handled(handled) == "security"
    assert thread_answers.marker(handled) == ("vetoes", "security", False)  # the retro counts vetoes by its zone (D6)


def test_s160_7_the_apps_verified_close_opens_with_the_pair() -> None:
    comment = verified(OPTIONAL_PERMISSIONS[0])
    assert comment.startswith(thread_marks.pair(thread_marks.VERIFIED) + "\n")
    assert thread_marks.opens(marked(comment), thread_marks.VERIFIED)


def test_s160_7_only_the_opening_pair_counts() -> None:
    quoted = marked(f"Thanks.\n\n{thread_marks.pair(thread_marks.VERIFIED)}")
    assert thread_marks.kind(quoted) is None
    after_another = marked(f"{render('base-red', ['branch=main'], REPO)}\n{thread_marks.pair(thread_marks.VERIFIED)}")
    assert thread_marks.kind(after_another) is None


# -- D7: a check-after names its time --------------------------------------------------------------


def test_s160_3_render_refuses_a_check_after_without_its_time_or_a_who_beside_another_state() -> None:
    for keys in (["state=after"], ["state=failed", "who=bob"], ["state=waiting", "after=nope"]):
        with pytest.raises(Refused) as raised:
            render("check", keys, REPO)
        assert code_of(raised) is Code.BAD_ARGUMENTS, keys


def test_s160_1_a_check_after_without_its_time_parses_malformed_and_reads_no_check() -> None:
    hand = marked("Check after.\n<!-- shipmill:check state=after -->\nThe deploy lands then.")
    found = marker_text.opening(hand, REPO)
    assert len(found) == 1 and isinstance(found[0], Malformed)
    assert thread_marks.check(hand) is None and thread_marks.kind(hand) is None


def test_s160_7_an_after_beside_another_state_is_not_read() -> None:
    """The registry's rules leave `after` free beside failed or waiting; the reader reads it only
    for a check-after, so the CheckMark never holds a time it can't use"""
    body = marked("Check failed 2026-09-20T06:16:00Z.\n<!-- shipmill:check state=failed after=2026-09-20T06:16:00Z -->")
    found = marker_text.opening(body, REPO)
    if found and isinstance(found[0], Marker):
        assert thread_marks.check(body) == CheckMark(CheckKind.FAILED)
    else:
        assert thread_marks.check(body) is None


# -- D18: a person's hand-typed pair counts for nothing ----------------------------------------


def test_s160_6_a_hand_typed_pair_counts_for_nothing_in_triage() -> None:
    since = dt.datetime(2026, 10, 19, tzinfo=dt.UTC)
    typed = by(threads.still_waits("Still on `@ana`.", signed=False), "romamo", "OWNER")
    signed = by(threads.still_waits("Still on `@ana`."), "romamo", "OWNER")
    assert not item_rules.still_waits([typed], BOT, since) and item_rules.still_waits([signed], BOT, since)
    seen = item_rules.check_seen([by(threads.verified("Checked.", signed=False), "romamo", "OWNER")], BOT)
    assert [(s.verified, s.check) for s in seen] == [(False, None)]
    seen = item_rules.check_seen([by(threads.check_failed("Broken.", signed=False), "romamo", "OWNER")], BOT)
    assert [(s.verified, s.check) for s in seen] == [(False, None)]


def test_s160_6_a_hand_typed_veto_handled_leaves_the_veto_open() -> None:
    from . import questions

    decided = questions.decided("triage-verdict", dt.datetime(2026, 10, 21, 10, tzinfo=dt.UTC), to="amy")
    veto = item_rules.Comment("amy", "COLLABORATOR", "Veto: keep it open", threads.read_of(veto=True))
    typed = item_rules.Comment(BOT, "NONE", threads.veto_handled("triage-verdict", "Reopened it.", signed=False))
    signed = item_rules.Comment(BOT, "NONE", threads.veto_handled("triage-verdict", "Reopened it."))
    asked = item_rules.Comment(BOT, "NONE", decided)
    assert item_rules.unhandled_veto([asked, veto, typed], BOT, frozenset()) == 1
    assert item_rules.unhandled_veto([asked, veto, signed], BOT, frozenset()) is None


# -- D-199: a legacy spelling is unread ------------------------------------------------------------


@pytest.mark.parametrize("text", LEGACY)
def test_s160_7_a_legacy_spelling_is_read_as_no_thread_kind(text: str) -> None:
    body = marked(text)
    assert thread_marks.kind(body) is None
    assert thread_marks.check(body) is None and thread_marks.handoff_of(thread_marks.opening(body, REPO)) is None
    assert thread_marks.veto_handled(body) is None and thread_answers.marker(body) is None


def test_s160_7_a_legacy_hand_off_veto_or_check_reads_as_never_written() -> None:
    """An item mid-handoff, mid-check or vetoed on a legacy comment reads as if none were written"""
    since = dt.datetime(2026, 10, 19, tzinfo=dt.UTC)
    assert not item_rules.still_waits([by(marked(LEGACY[2]))], BOT, since)
    assert [s.check for s in item_rules.check_seen([by(marked(LEGACY[6]))], BOT)] == [None]
    from . import questions

    decided = questions.decided("triage-verdict", dt.datetime(2026, 10, 21, 10, tzinfo=dt.UTC), to="amy")
    veto = item_rules.Comment("amy", "COLLABORATOR", "Veto: keep it open", threads.read_of(veto=True))
    legacy = item_rules.Comment(BOT, "NONE", marked(LEGACY[7]))
    assert item_rules.unhandled_veto([item_rules.Comment(BOT, "NONE", decided), veto, legacy], BOT, frozenset()) == 1


# -- the guard: each kind passes `shipmill gh` on create and on a later edit (S-160-3) ---------


@pytest.mark.parametrize("kind", thread_marks.KINDS)
def test_s160_3_a_session_writes_each_thread_kind_through_shipmill_gh(kind: str) -> None:
    body = marked(f"{render(kind, RENDERED[kind][0], REPO)}\nWhat the session did.")
    args = ["issue", "comment", "41", "-R", REPO, "--body", body]
    hold_writer_by_operation(args, NO_PAIRS, read_file)
    hold_malformed_markers(args)
    route = f"repos/{REPO}/issues/comments/9"
    edit = body_edit(["api", "-X", "PATCH", route, "-f", f"body={body}"], read_file)
    assert edit is not None
    hold_malformed_markers(["api", "-X", "PATCH", route, "-f", f"body={body}"], edit)
    hold_edit_by_operation(edit, marked("The comment before."))  # a session's own kind, added on an edit
    hold_edit_by_operation(edit, body)


@pytest.mark.parametrize("text", LEGACY)
def test_s160_7_a_legacy_thread_spelling_never_reaches_github_or_claims_no_kind(text: str) -> None:
    """A legacy spelling of a registered kind is refused; the old `check-failed`, `check-waiting`
    and `check-after` kinds are no kind the registry knows, so they pass as a person's line would
    (S-160-2) and nothing reads them"""
    args = ["issue", "comment", "41", "-R", REPO, "--body", marked(text)]
    if text.startswith("<!-- shipmill:check-"):
        hold_malformed_markers(args)
        return
    with pytest.raises(Refused) as raised:
        hold_malformed_markers(args)
    assert code_of(raised) is Code.MARKER_MALFORMED
