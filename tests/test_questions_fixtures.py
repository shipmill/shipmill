"""The shared needs-decision fixtures (tests/questions.py) are what their readers read: each comes
from its writer, so a reader that counts the real comment counts the fixture"""

import datetime as dt

from shipmill.domain.items import triage_text
from shipmill.domain.marks import question_family

from . import questions


def test_the_relay_fixture_is_counted_as_the_option_or_own_answer_it_relays() -> None:
    taken = question_family.relay(questions.relay(), question_family.REPO)
    assert taken is not None and (taken.by, taken.option, taken.own) == ("romamo", 1, False)
    own = question_family.relay(questions.relay(own="only h2", question_id="42"), question_family.REPO)
    assert own is not None and (own.option, own.own, own.question) == (None, True, 42)


def test_the_note_fixture_is_read_as_its_choice() -> None:
    assert triage_text.decision_note(questions.note(until="2026-12-01")) == {
        "by": "romamo",
        "choice": "ship it",
        "until": "2026-12-01",
    }


def test_the_question_decided_and_withdrawn_fixtures_open_with_their_pairs() -> None:
    asked = questions.question(zone="scope", head="a" * 40)
    assert asked.startswith(f"Asks @romamo to decide in zone scope at {'a' * 40}.\n<!-- shipmill:needs-decision ")
    assert (question_family.zone(asked), question_family.head(asked)) == ("scope", "a" * 40)
    until = dt.datetime(2026, 11, 2, tzinfo=dt.UTC)
    decided = questions.decided("protected", until)
    assert decided.startswith(
        "Decided in zone protected, open to a veto until 2026-11-02 00:00.\n"
        "<!-- shipmill:decided zone=protected until=2026-11-02T00:00:00Z -->"
    )
    assert question_family.decided(decided) == question_family.Decided("protected", until, None)
    assert questions.withdrawn().startswith("Question withdrawn.\n<!-- shipmill:withdrawn -->")
    assert question_family.withdrawn(questions.withdrawn())
