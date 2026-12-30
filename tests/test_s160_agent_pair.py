"""Spec 160 part 3b-1: the agent marker stands under its visible line, as every marker does, so a
text shipmill writes parses with no malformed agent line (S-160-7, S-160-8)"""

import datetime as dt

import pytest

from shipmill.domain.author import Association, Author
from shipmill.domain.marks import agent_marker, codec
from shipmill.domain.marks.codec import Malformed, Marker

APP = Author("shipmill-acme[bot]", Association.NONE, bot=True)
T0 = dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    "body",
    [
        "Triage: implement",
        "",
        f"text\n\n{agent_marker.PAIR}",
        f"text\n\n{agent_marker.MARKER}",  # issue 3933: a body file ending with a bare marker
        f"text\n\n{agent_marker.MARKER}\n",
        f"text\nprose\n{agent_marker.MARKER}",  # a line above it that isn't its visible line
        f"{agent_marker.MARKER}\n\ntext",
    ],
)
def test_s160_7_a_marked_body_holds_the_agent_pair_and_parses_with_no_malformed_line(body: str) -> None:
    written = agent_marker.marked(body)
    found = codec.parse(written, APP, T0, "acme/widget", app=APP.login)
    assert [m.kind for m in found if isinstance(m, Marker)] == ["agent"]
    assert not [m for m in found if isinstance(m, Malformed)]
    assert agent_marker.marked(written) == written  # marking twice writes nothing more
    assert agent_marker.VISIBLE not in agent_marker.unsigned(written)
    assert written.count(agent_marker.VISIBLE) == 1


def test_issue_3933_a_bare_marker_gets_its_visible_line_and_the_pair_stays_byte_for_byte() -> None:
    bare = f"Problem\n\n{agent_marker.MARKER}\n"
    assert agent_marker.marked(bare) == f"Problem\n\n{agent_marker.PAIR}\n"
    assert agent_marker.unmarked(agent_marker.marked(bare)) == "Problem"
    assert agent_marker.stripped(agent_marker.marked(bare)) == "Problem"
    for body in (f"text\n\n{agent_marker.PAIR}\n", f"  {agent_marker.PAIR}  \ntext", f"a\r\n\r\n{agent_marker.PAIR}"):
        assert agent_marker.marked(body) == body
    # a marker line with a later attribute keeps it, the visible line written above it
    via = "text\n\n<!-- shipmill:agent via=gh -->"
    assert agent_marker.marked(via) == f"text\n\n{agent_marker.VISIBLE}\n<!-- shipmill:agent via=gh -->"
    assert agent_marker.stripped(agent_marker.marked(via)) == "text"
    assert agent_marker.closed_with(via, "Opened.") == f"text\n\nOpened.\n\n{agent_marker.PAIR}"


def test_s160_8_the_pair_is_the_registrys_rendering_of_the_agent_kind() -> None:
    assert agent_marker.PAIR == "Written by shipmill.\n<!-- shipmill:agent -->"
    assert agent_marker.unmarked(agent_marker.marked("hi")) == "hi"
    assert agent_marker.stripped(agent_marker.marked("hi")) == "hi"
