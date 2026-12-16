"""The shared thread fixtures (tests/threads.py) are what their readers read: each builder's text
reads back through today's readers (triage's `comment_mark`, `thread_marks`, `revert_mark`,
`app_gh`'s status lookup, walk's waits-on marker) as the kind it says"""

import datetime as dt

from shipmill import app_gh, command_marks, model, thread_marks
from shipmill.agent_marker import carries
from shipmill.model import ItemRef
from shipmill.state import triage
from shipmill.thread_marks import HandOffMark

from . import threads

BOT = "shipmill-demo[bot]"
Mark = model.CommentMark


def mark(body: str) -> Mark | None:
    return triage.comment_mark(body, "Triage:")


def test_the_status_fixture_is_the_status_comment_shipmill_writes() -> None:
    body = threads.status("Rebased on main.", "2026-12-01 10:00")
    assert body.splitlines()[2] == "Updated 2026-12-01 10:00 UTC" and carries(body)
    assert app_gh.is_status(body) and app_gh.own_status([(9, BOT, body)], BOT) == 9
    assert mark(body) is Mark.STATUS


def test_the_session_fixtures_read_as_their_marks() -> None:
    for body, expected in (
        (threads.handoff("@amy, your turn"), Mark.HANDOFF),
        (threads.verified("Checked"), Mark.VERIFIED),
        (threads.still_waits("It waits on `@amy`."), Mark.STILL_WAITS),
        (threads.check_failed("Still broken"), Mark.CHECK),
        (threads.veto_handled("security", "Reverted."), Mark.VETO_HANDLED),
        (threads.veto_handled(), Mark.VETO_HANDLED),
    ):
        assert mark(body) is expected, body
    assert carries(threads.verified()) and not carries(threads.verified(signed=False))
    assert thread_marks.kind(threads.close_confirmed("The close is right")) == thread_marks.CLOSE_CONFIRMED
    assert mark(threads.close_confirmed()) is None  # close_confirmed reads its node, with no comment mark
    assert mark(threads.verified(signed=False)) is None  # D18: a person's hand-typed line counts for nothing


def test_the_check_fixtures_read_as_their_check_marks() -> None:
    assert thread_marks.check(threads.check_failed("No `colour`.")) == model.CheckMark(model.CheckKind.FAILED)
    waiting = thread_marks.check(threads.check_waiting("`@bob` runs it", who="bob"))
    assert waiting == model.CheckMark(model.CheckKind.WAITING, who="bob")
    after = thread_marks.check(threads.check_after("2026-09-20T06:16:00Z", "The deploy lands then"))
    assert after == model.CheckMark(model.CheckKind.AFTER, after=dt.datetime(2026, 9, 20, 6, 16, tzinfo=dt.UTC))


def test_the_handoff_fixtures_give_their_steps_from_the_pair() -> None:
    plain = thread_marks.handoff(
        threads.handoff(threads.quote("Merge #97"), step="Merge #97", waits=("#9",)), "acme/web"
    )
    assert plain == HandOffMark("Merge #97", (ItemRef("acme/web", 9),))
    turn = threads.your_turn("@amy", "acme/web#3 closed", ("Merge #97", "Migrate"), check="`make check`")
    assert thread_marks.handoff(turn, "acme/web") == HandOffMark("Merge #97; Migrate", check=True)
    assert "\nWhen it's done, this must hold:\n\n> `make check`\n" in turn and mark(turn) is Mark.HANDOFF


def test_the_command_fixtures_read_as_the_marks_their_readers_key_on() -> None:
    hold = threads.waits_on("o/r#7", "the parser lands first")
    assert command_marks.waits_on(hold, threads.REPO) == command_marks.WaitMark(ItemRef("o/r", 7)) and carries(hold)
    assert hold.splitlines()[2] == "Waits for: the parser lands first."
    turn = threads.waits_on("o/r#7", turn=True)
    assert turn.splitlines()[0] == "Waits its turn on o/r#7." and command_marks.waits_on(
        turn, threads.REPO
    ) == command_marks.WaitMark(ItemRef("o/r", 7), turn=True)
    assert triage.revert_mark(threads.reverted(8, 30, "Reopened")) == model.RevertMark(8, 30)
    assert triage.revert_mark(threads.reopened(12, 20, "test", "main@abc1234", "https://x/run")) == model.RevertMark(
        12, 20
    )
