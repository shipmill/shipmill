"""The shared needs-decision fixtures (tests/questions.py) are what their readers read: each comes
from its writer, so a reader that counts the real comment counts the fixture"""

import datetime as dt

from shipmill.scripts import retro
from shipmill.state import triage

from . import questions


def test_the_relay_fixture_is_counted_as_the_option_or_own_answer_it_relays() -> None:
    assert retro.parse_relay(questions.relay()).answer == "1. Land it"
    own = retro.parse_relay(questions.relay(own="only h2", question_id="42"))
    assert (own.own, own.answer, own.answers) == (True, "only h2", "42")


def test_the_note_fixture_is_read_as_its_choice() -> None:
    assert triage.decision_note(questions.note(until="2026-12-01")) == {
        "by": "romamo",
        "choice": "ship it",
        "until": "2026-12-01",
    }


def test_the_question_decided_and_withdrawn_fixtures_open_with_their_markers() -> None:
    assert questions.question().startswith(triage.DECISION_MARKER)
    assert questions.decided("protected", dt.datetime(2026, 11, 2, tzinfo=dt.UTC)).startswith(
        "<!-- shipmill:decided zone=protected until=2026-11-02T00:00:00Z -->"
    )
    assert questions.withdrawn().startswith("<!-- shipmill:withdrawn -->")
