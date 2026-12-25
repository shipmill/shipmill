"""Spec 160 part 3d (#2960, slice 3d-7): the kinds a command alone writes, `status`, `waits-on`
and `reverted`, written through `marker_text.render` and read through `command_marks` alone
(S-160-7); holds read from the `waits-on` pair and `read holds=` alone, never from prose
(S-160-23), so a legacy status comment's progress prose holds nothing (D5, risk S1). Each kind
passes `shipmill gh` on its own route, on create and on a later edit, and a hand pair is refused
anywhere in a text (S-160-3, D2); an edit that moves a quoted pair into the opening run is refused"""

import datetime as dt
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill import command_marks, item_rules, marker_text, model, walk
from shipmill.agent_marker import marked
from shipmill.app_gh import (
    NO_PAIRS,
    ComposedPairs,
    body_edit,
    hold_edit_by_operation,
    hold_malformed_markers,
    hold_wait_by_operation,
    hold_writer_by_operation,
)
from shipmill.cli import REVERT_PAIRS, WAIT_PAIRS
from shipmill.command_marks import RevertMark, Said, WaitMark
from shipmill.domain.items import readings
from shipmill.forge import item_facts
from shipmill.model import CommentRef, ItemRef, Marker
from shipmill.operations import Code, Refused

from . import threads

REPO = threads.REPO  # acme/web
ISSUE = 41
BOT = "shipmill-acme[bot]"
AT = "2026-12-15T09:12:44Z"
PERSON = "alice"
HAND = "On hold: waits on #12, the parser lands first."


def read_file(flag: str, path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def code_of(raised: pytest.ExceptionInfo[Refused]) -> Code:
    return raised.value.refusals[0].code


def node(
    body: str, login: str = BOT, association: str = "NONE", *, id: int = 7, at: str = AT, edited: str | None = None
) -> dict[str, Any]:
    kind = "Bot" if login.endswith("[bot]") else "User"
    return {
        "databaseId": id,
        "body": body,
        "createdAt": at,
        "lastEditedAt": edited,
        "author": {"__typename": kind, "login": login.removesuffix("[bot]")},
        "authorAssociation": association,
    }


def issue(*comments: Mapping[str, Any]) -> dict[str, Any]:
    return {"number": ISSUE, "comments": {"nodes": list(comments)}}


def holds(*comments: Mapping[str, Any]) -> set[ItemRef]:
    return {ItemRef(f"{o}/{n}", k) for o, n, k in item_rules.hold_refs(issue(*comments), ("acme", "web"), BOT)}


def remark_holds(*comments: Mapping[str, Any]) -> list[tuple[ItemRef, ...]]:
    found = command_marks.remark_holds(item_facts.remarks(list(comments), ("acme", "web")), BOT)
    return [found.get(i, ()) for i in range(len(comments))]


# -- the writers write the grammar (S-160-7) --------------------------------------------------------


def test_s160_7_the_status_comment_opens_with_its_pair() -> None:
    body = threads.status("Green")
    assert body.splitlines()[:2] == ["Status.", "<!-- shipmill:status -->"]
    assert command_marks.is_status(body) and command_marks.is_status(body)
    assert threads.kind(body) == command_marks.STATUS


def test_s160_7_shipmill_wait_writes_the_waits_on_pair_with_turn_for_a_turn() -> None:
    hold = threads.waits_on("acme/web#12", "the parser lands first")
    assert hold.splitlines()[:3] == [
        "Waits on #12.",
        "<!-- shipmill:waits-on item=#12 -->",
        "Waits for: the parser lands first.",
    ]
    assert command_marks.waits_on(hold, REPO) == WaitMark(ItemRef(REPO, 12))
    turn = threads.waits_on("acme/web#12", turn=True)
    assert turn.splitlines()[:2] == ["Waits its turn on #12.", "<!-- shipmill:waits-on item=#12 turn=yes -->"]  # D9
    assert command_marks.waits_on(turn, REPO) == WaitMark(ItemRef(REPO, 12), turn=True)
    other = threads.waits_on("acme/api#4", "the client")
    assert command_marks.waits_on(other, REPO) == WaitMark(ItemRef("acme/api", 4))


def test_s160_18_revert_open_writes_the_reverted_pair_and_triage_reads_its_revert_mark() -> None:
    body = threads.reopened(12, 20, "test", "main@abc1234", "https://x/run")
    assert body.splitlines()[:2] == ["#12 was reverted by #20.", "<!-- shipmill:reverted pull=#12 by=#20 -->"]
    assert command_marks.reverted(body) == RevertMark(12, 20)
    assert item_rules.reverts(issue(node(body)), BOT) == {12: 20}
    assert item_rules.reverts(issue(node(body, "mallory", "CONTRIBUTOR")), BOT) == {}  # the App's alone
    elsewhere = marked(marker_text.render(Marker.of("reverted", REPO, pull="o/r#12", by="o/r#20"))[0])
    assert command_marks.reverted(elsewhere) is None


@pytest.mark.parametrize(
    "legacy",
    [
        "<!-- shipmill:status -->\nUpdated 2026-11-24 10:15 UTC\n\nRebased; waits on #12.",
        "<!-- shipmill:waits-on acme/web#12 -->\nOn hold: waits on acme/web#12, the parser.",
        "<!-- shipmill:reverted #12 by #20 -->\nReopened.",
    ],
)
def test_s160_7_a_legacy_spelling_is_unread(legacy: str) -> None:
    """D-199: no reader reads a legacy line, and `shipmill gh` refuses it as malformed"""
    body = marked(legacy)
    assert command_marks.opening(body, REPO) is None and not command_marks.is_status(body)
    assert command_marks.reverted(body) is None and item_rules.reverts(issue(node(body)), BOT) == {}
    assert holds(node(body)) == set()
    with pytest.raises(Refused) as raised:
        hold_malformed_markers(["issue", "comment", "41", "-R", REPO, "--body", body])
    assert code_of(raised) is Code.MARKER_MALFORMED


def test_s160_7_walk_reads_the_newest_waits_on_pair_by_the_bot_a_turn_included() -> None:
    def graphql(query: str, variables: Mapping[str, Any]) -> dict[str, Any]:
        def comments(*bodies: tuple[str, str]) -> dict[str, Any]:
            nodes = [{"author": {"__typename": "Bot", "login": login}, "body": body} for login, body in bodies]
            return {"comments": {"nodes": nodes}}

        legacy = marked("<!-- shipmill:waits-on acme/web#9 -->\nOn hold: waits on acme/web#9, x.")
        return {
            "data": {
                "repository": {
                    "i3": comments(("shipmill-acme", threads.waits_on("acme/api#4", "the client"))),
                    "i4": comments(("shipmill-acme", threads.waits_on("acme/web#12", turn=True))),
                    "i5": comments(("shipmill-acme", legacy)),
                    "i6": comments(("mallory", threads.waits_on("acme/web#12", "x"))),
                }
            }
        }

    found = walk.waits_on(REPO, [3, 4, 5, 6], BOT, graphql)
    assert found == {3: ItemRef("acme/api", 4), 4: ItemRef(REPO, 12)}


# -- holds (S-160-23) -------------------------------------------------------------------------------


def test_s160_23_a_waits_on_pair_holds_and_a_turn_holds_nothing() -> None:
    assert holds(node(threads.waits_on("acme/web#12", "the parser"))) == {ItemRef(REPO, 12)}
    assert holds(node(threads.waits_on("acme/web#12", turn=True))) == set()
    assert remark_holds(node(threads.waits_on("acme/web#12", "the parser"))) == [(ItemRef(REPO, 12),)]
    assert remark_holds(node(threads.waits_on("acme/web#12", turn=True))) == [()]


def test_s160_23_a_persons_hold_prose_holds_nothing_and_is_owed_a_reading() -> None:
    """The fixture comment "waits on #12" with no reading holds nothing and its item reads UNREAD
    by the prose rule; the same comment with `read holds=#12` holds it on #12"""
    said = node(HAND, PERSON, "OWNER", id=31)
    assert holds(said) == set() and remark_holds(said) == [()]
    texts = readings.node_texts(issue(said), REPO, BOT)
    found = model.prose_rule(texts, BOT)
    assert found is not None and found.state == model.UNREAD
    reading = node(threads.reading(31, AT, holds=("#12",)), id=32, at="2026-12-15T10:00:00Z")
    assert holds(said, reading) == {ItemRef(REPO, 12)}
    assert remark_holds(said, reading) == [(ItemRef(REPO, 12),), ()]
    read = readings.node_texts(issue(said, reading), REPO, BOT)
    assert model.prose_rule(read, BOT) is None


def test_s160_23_a_reading_of_an_older_edit_holds_nothing() -> None:
    edited = node(HAND, PERSON, "OWNER", id=31, edited="2026-12-15T11:00:00Z")
    reading = node(threads.reading(31, AT, holds=("#12",)), id=32)
    assert holds(edited, reading) == set()


def test_s160_23_an_agents_hold_sentence_holds_nothing() -> None:
    """A verdict's or any agent comment's "On hold: waits on #12" is prose: only `shipmill wait`'s
    pair holds"""
    assert holds(node(marked(HAND))) == set()
    assert item_rules.agent_holds(issue(node(marked(HAND))), ("acme", "web"), BOT) == []
    assert item_rules.agent_holds(issue(node(threads.waits_on("acme/web#12", "x"))), ("acme", "web"), BOT) == [
        ("acme", "web", 12)
    ]


def test_s1_a_legacy_status_comments_progress_prose_is_no_hold() -> None:
    """Risk S1: a legacy status comment loses its exemption, and its "waits on #12" is still no hold,
    nor a hold the agent's newest word asks to link"""
    legacy = node(marked("<!-- shipmill:status -->\nUpdated 2026-11-24 10:15 UTC\n\nRebased; waits on #12."))
    assert holds(legacy) == set()
    assert item_rules.agent_holds(issue(legacy), ("acme", "web"), BOT) == []
    assert holds(node(threads.status("Rebased; waits on #12."))) == set()


def test_s160_23_an_outsiders_pair_holds_nothing_in_the_trusted_read() -> None:
    hand = node(threads.waits_on("acme/web#12", "x"), "mallory", "CONTRIBUTOR")
    assert item_rules.trusted_holds(issue(hand), ("acme", "web"), BOT) == {}


# proves: S-171-23
@pytest.mark.parametrize("bot", [BOT, PERSON, None])
def test_3015_an_outsiders_readings_comment_holds_nothing_and_undoes_no_reading(bot: str | None) -> None:
    """Its `read holds=` binds to a maintainer's comment, whether shipmill writes as the App, as a
    person or is told no login; as the newest reading it would replace the real one"""
    home = ("acme", "web")
    said = node("fine by me", PERSON, "OWNER", id=31)
    forged = node(threads.reading(31, AT, holds=("#99",)), "mallory", "NONE", id=33)
    ours = node(threads.reading(31, AT, holds=("#12",)), *((BOT, "NONE") if bot == BOT else (PERSON, "OWNER")), id=32)
    for comments, held in (([said, forged], {}), ([said, ours, forged], {(*home, 12): 0})):
        assert item_rules.trusted_holds(issue(*comments), home, bot) == held
        found = command_marks.remark_holds(item_facts.remarks(comments, home), bot)
        assert {r.number: i for i, refs in found.items() for r in refs} == {n: i for (_, _, n), i in held.items()}


def test_s160_23_a_hold_never_names_the_item_itself() -> None:
    assert holds(node(threads.waits_on(f"acme/web#{ISSUE}", "x"))) == set()


def test_said_without_its_ids_reads_pairs_alone() -> None:
    plain = Said(threads.waits_on("acme/web#12", "x"))
    assert plain.text is None
    assert command_marks.holds([plain], REPO, None) == {0: (ItemRef(REPO, 12),)}


# -- the guard (S-160-3, D2) ------------------------------------------------------------------------

PAIRS = {
    "status": (command_marks.STATUS_PAIR, ComposedPairs.of("status")),
    "waits-on": (command_marks.wait_pair(WaitMark(ItemRef(REPO, 12)), REPO), WAIT_PAIRS),
    "reverted": (command_marks.reverted_pair(RevertMark(12, 20)), REVERT_PAIRS),
}


@pytest.mark.parametrize("kind", PAIRS)
def test_s160_3_a_hand_pair_is_refused_anywhere_in_a_text(kind: str) -> None:
    pair, _ = PAIRS[kind]
    for text in (f"{pair}\nBy hand.", f"Some words.\n\n{pair}\nquoted lower"):
        for args in (
            ["issue", "comment", "41", "-R", REPO, "--body", marked(text)],
            ["issue", "create", "-R", REPO, "--title", "t", "--body", marked(text)],
        ):
            with pytest.raises(Refused) as raised:
                hold_writer_by_operation(args, NO_PAIRS, read_file)
            assert code_of(raised) is Code.WRITER_BY_OPERATION


@pytest.mark.parametrize("kind", PAIRS)
def test_s160_3_each_kind_passes_on_its_own_route_on_create_and_on_a_later_edit(kind: str) -> None:
    pair, route = PAIRS[kind]
    body = marked(f"{pair}\nWhat the command wrote.")
    args = ["issue", "comment", "41", "-R", REPO, "--body", body]
    hold_writer_by_operation(args, route, read_file)
    hold_malformed_markers(args)
    hold_wait_by_operation(args, kind == "waits-on")
    path = f"repos/{REPO}/issues/comments/9"
    patch = ["api", "-X", "PATCH", path, "-f", f"body={body}"]
    edit = body_edit(patch, read_file)
    assert edit is not None
    hold_malformed_markers(patch, edit)
    hold_wait_by_operation(patch, kind == "waits-on", edit)
    hold_edit_by_operation(edit, marked("Before."), composed=route)
    hold_edit_by_operation(edit, body)  # an edit that keeps the pair passes off the route too
    with pytest.raises(Refused) as raised:
        hold_edit_by_operation(edit, marked("Before."))
    assert code_of(raised) is Code.WRITER_BY_OPERATION


def test_s160_3_the_status_patch_passes_every_guard() -> None:
    """A `--status` write's PATCH of the status comment: its text replaced, its pair kept"""
    old, new = threads.status("Old", "2026-12-01 10:00"), threads.status("New")
    patch = ["api", "-X", "PATCH", f"repos/{REPO}/issues/comments/9", "-f", f"body={new}"]
    edit = body_edit(patch, read_file)
    assert edit is not None
    hold_wait_by_operation(patch, False, edit)
    hold_malformed_markers(patch, edit)
    hold_edit_by_operation(edit, old, composed=ComposedPairs.of("status"))
    hold_edit_by_operation(edit, old)


def test_s147_10_a_waits_on_line_anywhere_is_refused_but_on_waits_own_route() -> None:
    pair = command_marks.wait_pair(WaitMark(ItemRef(REPO, 12), turn=True), REPO)
    for text in (f"{pair}\nby hand", f"Words first.\n{pair}", "<!-- shipmill:waits-on acme/web#12 -->"):
        args = ["issue", "comment", "41", "-R", REPO, "--body", marked(text)]
        with pytest.raises(Refused) as raised:
            hold_wait_by_operation(args, False)
        assert code_of(raised) is Code.WAIT_BY_OPERATION
        hold_wait_by_operation(args, True)
    hold_wait_by_operation(["issue", "comment", "41", "-R", REPO, "--body", threads.status("x")], False)


def test_s160_3_an_edit_that_moves_a_quoted_pair_into_the_opening_run_is_refused() -> None:
    """The edit-position hole of #3004's review: a pair quoted lower in a body counts for nothing,
    and an edit that moves it to the top makes it count, so it is new there"""
    visible, line = marker_text.render(Marker.of("review", REPO, verdict="merge"))
    pair = f"{visible}\n{line}"
    current = marked(f"The review said:\n\n{pair}\n\nquoted from #3")
    moved = marked(f"{pair}\nThe review said this.")
    patch = ["api", "-X", "PATCH", f"repos/{REPO}/issues/comments/9", "-f", f"body={moved}"]
    edit = body_edit(patch, read_file)
    assert edit is not None
    with pytest.raises(Refused) as raised:
        hold_edit_by_operation(edit, current)
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    hold_edit_by_operation(edit, moved)  # it opened the body already: kept
    lower = marked(f"Still quoted:\n\n{pair}\n")
    down = body_edit(["api", "-X", "PATCH", f"repos/{REPO}/issues/comments/9", "-f", f"body={lower}"], read_file)
    assert down is not None
    hold_edit_by_operation(down, current)  # kept lower down: nothing new
    hold_edit_by_operation(down, moved)  # moved down from the top: it counts for less, not more


def test_s160_23_a_reading_binds_by_id_and_time() -> None:
    reading = threads.reading(31, AT, holds=("#12", "acme/api#4"))
    text = Said(
        reading,
        model.Author("shipmill-acme", model.Association.NONE, True),
        32,
        dt.datetime(2026, 12, 16, tzinfo=dt.UTC),
    ).text
    assert text is not None
    [facts] = readings.facts([text], REPO, "shipmill-acme", None)
    assert facts.own
    [read] = model.read_marks([facts])
    assert read.values["of"] == CommentRef(31)
    assert read.values["holds"] == (ItemRef(REPO, 12), ItemRef("acme/api", 4))
