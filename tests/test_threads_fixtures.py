"""The shared thread fixtures (tests/threads.py) are what their readers read: each builder's text
reads back through today's readers (a remark's opening marker, `thread_marks`, `command_marks`,
`status_comment`'s lookup, walk's waits-on marker) as the kind it says"""

import datetime as dt

from shipmill.domain.items import command_marks
from shipmill.domain.items.command_marks import RevertMark
from shipmill.domain.marks import thread_marks
from shipmill.domain.marks.agent_marker import carries
from shipmill.domain.marks.thread_marks import CheckKind, CheckMark, HandOffMark
from shipmill.domain.reference import ItemRef

from . import threads

BOT = "shipmill-demo[bot]"


def mark(body: str) -> str | None:
    return threads.kind(body)


def test_the_status_fixture_is_the_status_comment_shipmill_writes() -> None:
    body = threads.status("Rebased on main.", "2026-12-01 10:00")
    assert body.splitlines()[2] == "Updated 2026-12-01 10:00 UTC" and carries(body)
    assert command_marks.is_status(body)
    assert mark(body) == command_marks.STATUS


def test_the_session_fixtures_read_as_their_marks() -> None:
    for body, expected in (
        (threads.handoff("@amy, your turn"), thread_marks.HANDOFF),
        (threads.verified("Checked"), thread_marks.VERIFIED),
        (threads.still_waits("It waits on `@amy`."), thread_marks.STILL_WAITS),
        (threads.check_failed("Still broken"), thread_marks.CHECK),
        (threads.veto_handled("security", "Reverted."), thread_marks.VETO_HANDLED),
        (threads.veto_handled(), thread_marks.VETO_HANDLED),
    ):
        assert mark(body) == expected, body
    assert carries(threads.verified()) and not carries(threads.verified(signed=False))
    assert thread_marks.kind(threads.close_confirmed("The close is right")) == thread_marks.CLOSE_CONFIRMED
    assert mark(threads.close_confirmed()) == thread_marks.CLOSE_CONFIRMED
    assert mark(threads.verified(signed=False)) is None  # D18: a person's hand-typed line counts for nothing


def test_the_check_fixtures_read_as_their_check_marks() -> None:
    assert thread_marks.check(threads.check_failed("No `colour`.")) == CheckMark(CheckKind.FAILED)
    waiting = thread_marks.check(threads.check_waiting("`@bob` runs it", who="bob"))
    assert waiting == CheckMark(CheckKind.WAITING, who="bob")
    after = thread_marks.check(threads.check_after("2026-09-20T06:16:00Z", "The deploy lands then"))
    assert after == CheckMark(CheckKind.AFTER, after=dt.datetime(2026, 9, 20, 6, 16, tzinfo=dt.UTC))


def test_the_handoff_fixtures_give_their_steps_from_the_pair() -> None:
    plain = thread_marks.handoff_of(
        thread_marks.opening(threads.handoff(threads.quote("Merge #97"), step="Merge #97", waits=("#9",)), "acme/web")
    )
    assert plain == HandOffMark("Merge #97", (ItemRef("acme/web", 9),))
    turn = threads.your_turn("@amy", "acme/web#3 closed", ("Merge #97", "Migrate"), check="`make check`")
    assert thread_marks.handoff_of(thread_marks.opening(turn, "acme/web")) == HandOffMark(
        "Merge #97; Migrate", check=True
    )
    assert "\nWhen it's done, this must hold:\n\n> `make check`\n" in turn and mark(turn) == thread_marks.HANDOFF


def test_the_command_fixtures_read_as_the_marks_their_readers_key_on() -> None:
    hold = threads.waits_on("o/r#7", "the parser lands first")
    assert command_marks.waits_on(hold, threads.REPO) == command_marks.WaitMark(ItemRef("o/r", 7)) and carries(hold)
    assert hold.splitlines()[2] == "Waits for: the parser lands first."
    turn = threads.waits_on("o/r#7", turn=True)
    assert turn.splitlines()[0] == "Waits its turn on o/r#7." and command_marks.waits_on(
        turn, threads.REPO
    ) == command_marks.WaitMark(ItemRef("o/r", 7), turn=True)
    assert command_marks.reverted(threads.reverted(8, 30, "Reopened")) == RevertMark(8, 30)
    assert command_marks.reverted(threads.reopened(12, 20, "test", "main@abc1234", "https://x/run")) == RevertMark(
        12, 20
    )
