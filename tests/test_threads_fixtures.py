"""The shared thread fixtures (tests/threads.py) are what their readers read: each builder's text
reads back through today's readers (triage's `comment_mark`, `check_of`, `revert_mark`,
`item_links.step_of`, `app_gh`'s status lookup, walk's waits-on marker) as the kind it says"""

import datetime as dt

from shipmill import app_gh, model, walk
from shipmill.agent_marker import carries
from shipmill.item_links import step_of
from shipmill.state import triage

from . import threads

BOT = "shipmill-demo[bot]"
Mark = model.CommentMark


def mark(body: str) -> Mark | None:
    return triage.comment_mark(body, "Triage:")


def test_the_status_fixture_is_the_status_comment_shipmill_writes() -> None:
    body = threads.status("Rebased on main.", "2026-12-01 10:00")
    assert body.splitlines()[1] == "Updated 2026-12-01 10:00 UTC" and carries(body)
    assert app_gh.is_status(body) and app_gh.own_status([(9, BOT, body)], BOT) == 9
    assert mark(body) is Mark.STATUS


def test_the_session_fixtures_read_as_their_marks() -> None:
    for body, expected in (
        (threads.handoff("@amy, your turn"), Mark.HANDOFF),
        (threads.verified("Checked"), Mark.VERIFIED),
        (threads.still_waits("It waits on `@amy`."), Mark.STILL_WAITS),
        (threads.check_failed("Still broken", signed=False), Mark.CHECK),
        (threads.veto_handled("security", "Reverted."), Mark.VETO_HANDLED),
        (threads.veto_handled(), Mark.VETO_HANDLED),
    ):
        assert mark(body) is expected, body
    assert carries(threads.verified()) and not carries(threads.verified(signed=False))
    assert triage.first_line(threads.close_confirmed("The close is right")) == triage.CLOSE_CONFIRMED_MARKER


def test_the_check_fixtures_read_as_their_check_marks() -> None:
    assert triage.check_of(threads.check_failed("No `colour`.")) == model.CheckMark(model.CheckKind.FAILED)
    waiting = triage.check_of(threads.check_waiting("`@bob` runs it"))
    assert waiting == model.CheckMark(model.CheckKind.WAITING, who="bob")
    after = triage.check_of(threads.check_after("2026-09-20T06:16:00Z", "The deploy lands then"))
    assert after == model.CheckMark(model.CheckKind.AFTER, after=dt.datetime(2026, 9, 20, 6, 16, tzinfo=dt.UTC))


def test_the_handoff_fixtures_give_their_quoted_steps() -> None:
    assert step_of(threads.handoff(threads.quote("Merge #97"), signed=False)) == "Merge #97"
    turn = threads.your_turn("@amy", "acme/web#3 closed", ("1. Merge #97", "2. Migrate"), check="`make check`")
    assert step_of(turn) == "Merge #97; Migrate"
    assert "\nWhen it's done, this must hold:\n\n> `make check`\n" in turn and mark(turn) is Mark.HANDOFF


def test_the_command_fixtures_read_as_the_marks_their_readers_key_on() -> None:
    hold = threads.waits_on("o/r#7", "the parser lands first")
    head, _, rest = hold.partition("\n")
    found = walk.WAITS_ON.fullmatch(head)
    assert found is not None and (found[1], found[2]) == ("o/r", "7") and carries(hold)
    assert rest.startswith("On hold: waits on o/r#7, the parser lands first.\n")
    assert threads.waits_on("o/r#7", turn=True, signed=False).splitlines()[1] == "Behind, waiting its turn after o/r#7."
    assert triage.revert_mark(threads.reverted(8, 30, "Reopened")) == model.RevertMark(8, 30)
    assert triage.revert_mark(threads.reopened(12, 20, "test", "main@abc1234", "https://x/run")) == model.RevertMark(
        12, 20
    )
