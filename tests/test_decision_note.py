"""Spec 144: `shipmill decision note` records a maintainer's choice on an item with no
needs-decision question, triage and intake read it, and `shipmill gh` reads a relay's question
before its grammar, naming the command. No test reaches the network"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from shipmill import decision_note
from shipmill.agent_marker import marked
from shipmill.answer import Comment, _intake
from shipmill.decision_label import _triage
from shipmill.decision_note import NoteRequest
from shipmill.errors import ReleaseError

from .test_answer import BOT, MAINTAINERS, FakeHub, asked, at, item
from .test_app_gh import Host, ItemReads, Runner, as_app_1484, checkout, host
from .test_app_gh_relay_question import DECIDED, HEADER, HOST_CONFIG, QUESTION, RELAY, VETO_RELAY, _as_host
from .test_moves import URL, FakeGh, ItemState, cli
from .test_triage_upstream import run_triage, said

__all__ = ["host"]  # the fixture, shared with test_app_gh

SKILLS = Path(__file__).resolve().parents[1] / "skills"
NOTE = (
    "<!-- shipmill:decision-note -->\nDecided by `@amy`, recorded by Claude Code\n\n"
    "Choice: keep the incremental way\nUntil: the module's steps have landed"
)


def note(text: str = "keep the incremental way", until: str | None = "the module's steps have landed") -> NoteRequest:
    return NoteRequest(7, "amy", text, until)


def run(hub: FakeHub, request: NoteRequest) -> list[str]:
    out: list[str] = []
    assert decision_note.run(request, hub, MAINTAINERS, out.append) == 0
    return out


# -- S-144-1 ---------------------------------------------------------------------------------


def test_s144_1_a_note_posts_its_marker_by_choice_and_until_and_moves_no_label() -> None:
    hub = FakeHub(item())
    assert run(hub, note()) == ["https://github.com/o/r/issues/7#issuecomment-1"]
    assert hub.written == [("comment", NOTE)]  # one comment, no unlabel


def test_s144_1_without_until_the_note_has_no_until_line() -> None:
    hub = FakeHub(item())
    run(hub, note(until=None))
    body = hub.written[0][1]
    assert body.endswith("Choice: keep the incremental way") and "Until:" not in body


def test_s144_1_an_answered_question_leaves_the_item_open_to_a_note() -> None:
    answered = Comment("amy", "OWNER", "1", at(2))  # the maintainer's reply settles the question
    hub = FakeHub(item(("needs-decision",), [asked(), answered]))
    run(hub, note())
    assert [kind for kind, _ in hub.written] == ["comment"]


def test_s144_1_through_the_cli_it_prints_the_url_then_the_state(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, '[agents]\nprompt = "/t"\nidentity = "host"\n')
    gh = FakeGh(labels=())
    after = ItemState()
    assert cli(root, host, gh, "note", "7", "--text", "keep it", entity="decision", after=after) == 0
    assert [call[:2] for call in gh.calls if call[0] == "issue"] == [["issue", "comment"]]  # no label step
    assert capsys.readouterr().out.splitlines() == [URL, "state: active; 2 of 3 parts open"]
    assert after.asked == [7]


# -- S-144-2 ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("request_", "refused"),
    [
        (NoteRequest(7, "eve", "keep it"), "--by eve is not the maintainer"),
        (NoteRequest(7, "amy", "  "), "--text is empty"),
        (NoteRequest(7, "amy", "keep it\nand more"), "--text holds several lines"),
        (NoteRequest(7, "amy", "keep it", ""), "--until is empty"),
        (NoteRequest(7, "amy", "keep it", "a\nb"), "--until holds several lines"),
        (NoteRequest(7, "amy", "keep it", relayed_by="a\nb"), "--relayed-by holds several lines"),
    ],
    ids=["not-maintainer", "empty-text", "multi-line-text", "empty-until", "multi-line-until", "multi-line-agent"],
)
def test_s144_2_a_note_its_reader_wouldnt_count_exits_2_and_writes_nothing(request_: NoteRequest, refused: str) -> None:
    hub = FakeHub(item())
    with pytest.raises(ReleaseError, match=re.escape(refused)):
        run(hub, request_)
    assert hub.written == []


def test_s144_2_an_open_question_is_answered_with_decision_answer() -> None:
    hub = FakeHub(item(("needs-decision",), [asked()]))
    with pytest.raises(ReleaseError, match=r"open needs-decision question.*decision answer 7"):
        run(hub, note())
    assert hub.written == []


def test_s144_2_dry_run_prints_the_comment_and_writes_nothing() -> None:
    hub = FakeHub(item())
    assert run(
        hub, NoteRequest(7, "amy", "keep the incremental way", "the module's steps have landed", dry_run=True)
    ) == [NOTE]
    assert hub.written == []


# -- S-144-3 ---------------------------------------------------------------------------------


def _issue(*comments: dict[str, Any]) -> dict[str, Any]:
    return {"number": 7, "comments": {"nodes": list(comments)}}


def test_s144_3_the_reader_reads_the_composed_note() -> None:
    body = decision_note.compose(item(), note(), BOT, MAINTAINERS)
    assert _triage().decision_note(marked(body)) == {
        "by": "amy",
        "choice": "keep the incremental way",
        "until": "the module's steps have landed",
    }
    bare = decision_note.compose(item(), note(until=None), BOT, MAINTAINERS)
    assert _triage().decision_note(bare) == {"by": "amy", "choice": "keep the incremental way", "until": None}


@pytest.mark.parametrize(
    "body",
    [
        NOTE.replace("<!-- shipmill:decision-note -->\n", ""),  # no marker
        "Triage: done\n\n" + NOTE,  # the marker isn't the first line
        NOTE + "\n\nThanks!",  # a line outside the form
        NOTE.replace("Choice: keep the incremental way\n", ""),  # no choice
        NOTE + "\nUntil: twice",  # a second until
        NOTE.replace("`@amy`", "@amy"),  # the login not in a code span
    ],
    ids=["no-marker", "not-first-line", "extra-line", "no-choice", "two-untils", "bare-login"],
)
def test_s144_3_a_note_out_of_its_form_reads_nothing(body: str) -> None:
    assert _triage().decision_note(body) is None


def test_s144_3_an_untrusted_authors_note_reads_nothing() -> None:
    ts = _triage()
    assert ts.decision_notes(_issue(said(NOTE, "eve", "NONE")), BOT) == []
    assert ts.decision_notes(_issue(said(NOTE, "amy", "OWNER")), BOT)[0]["by"] == "amy"
    assert ts.decision_notes(_issue(said(marked(NOTE), BOT, "NONE", bot=True)), BOT)[0]["choice"] == (
        "keep the incremental way"
    )


# -- S-144-4 ---------------------------------------------------------------------------------


def _open(*comments: dict[str, Any]) -> dict[str, Any]:
    from .test_triage_state import open_issue

    found = open_issue(5, list(comments))
    found["author"] = {"__typename": "User", "login": "amy"}
    found["authorAssociation"] = "OWNER"
    return found


def test_s144_4_triage_rows_carry_the_newest_trusted_note(tmp_path: Path) -> None:
    older = {**said(NOTE.replace("keep the incremental way", "measure first")), "createdAt": "2026-12-12T10:00:00Z"}
    newer = {**said(NOTE), "createdAt": "2026-12-13T10:00:00Z"}
    proc = run_triage(tmp_path, [_open(older, newer, said(NOTE.replace("amy", "eve"), "eve", "NONE"))])
    rows = [json.loads(line) for line in proc.stdout.splitlines()]
    assert rows[0]["decided"] == {
        "by": "amy",
        "choice": "keep the incremental way",
        "until": "the module's steps have landed",
        "at": "2026-12-13T10:00:00Z",
    }
    plain = run_triage(tmp_path, [_open()])
    assert "decided" not in json.loads(plain.stdout.splitlines()[0])


def test_s144_4_the_text_output_appends_the_choice_and_its_condition() -> None:
    assert _triage().decided_text({"choice": "keep it", "until": "June"}) == "decided: keep it; until June"
    assert _triage().decided_text({"choice": "keep it", "until": None}) == "decided: keep it"


def test_s144_4_intake_rows_carry_the_newest_note() -> None:
    intake = _intake()
    issue = {"number": 9, "comments": {"nodes": [said(NOTE)]}}
    rows = [intake.Item(9, "opportunity", "an opportunity", 0), intake.Item(10, "issue", "a request", 0)]
    found = intake.with_decided(rows, [issue, {"number": 10, "comments": {"nodes": []}}], BOT)
    assert intake.json_row(found[0])["decided"]["choice"] == "keep the incremental way"
    assert "decided" not in intake.json_row(found[1])
    assert "decided: keep the incremental way; until the module's steps have landed" in intake.show(found[0])
    request = intake.with_decided([intake.Item(10, "issue", "a request", 0)], [{**issue, "number": 10}], BOT)
    assert intake.json_row(request[0])["decided"]["by"] == "amy"


# -- S-144-5 ---------------------------------------------------------------------------------
# Spec 143 changes these: a relay composed by hand that is no veto ends at RELAY_BY_OPERATION
# before the thread is read, so #2726's refusal of a relay on an item with no question is reached
# only by a veto relay: refused on an item with no decided marker, posted after one (D-103, D-120)

REFUSED = r"no needs-decision question.*S-055-5.*decision note 41 --by <login> --text <choice>"
OUT_OF_GRAMMAR = f"{HEADER}\n\nAnswered in the session: 1\n\nThanks, and rename the flag later."
VETO_OUT_OF_GRAMMAR = f"{HEADER}\n\nown: veto\n\nThanks, and rename the flag later."
BY_OPERATION = r"relay composed by hand.*decision note 41 --by <login> --text <choice>"


@pytest.mark.parametrize("body", [RELAY, OUT_OF_GRAMMAR], ids=["in-grammar", "out-of-grammar"])
def test_s144_5_a_relay_by_hand_is_refused_once_naming_decision_note(tmp_path: Path, host: Host, body: str) -> None:
    reads, runner = ItemReads([], kind="Issue"), Runner()
    with pytest.raises(ReleaseError, match=BY_OPERATION):
        as_app_1484(tmp_path, host, ["issue", "comment", "41", "--body", body], reads, runner=runner)
    assert (runner.calls, reads.calls) == ([], [])  # gh never ran, nothing read


@pytest.mark.parametrize("body", [VETO_RELAY, VETO_OUT_OF_GRAMMAR], ids=["in-grammar", "out-of-grammar"])
def test_s144_5_a_veto_relay_on_an_item_with_no_decided_marker_is_refused_naming_decision_note(
    tmp_path: Path, host: Host, body: str
) -> None:
    reads, runner = ItemReads([], kind="Issue"), Runner()
    with pytest.raises(ReleaseError, match=REFUSED):
        as_app_1484(tmp_path, host, ["issue", "comment", "41", "--body", body], reads, runner=runner)
    assert runner.calls == []


def test_s144_5_on_an_item_with_a_question_a_veto_relay_out_of_grammar_is_refused_for_its_grammar(
    tmp_path: Path, host: Host
) -> None:
    question = "<!-- shipmill:needs-decision -->\n@romamo Decision needed: rename?\n\n1. Rename\n2. Keep"
    reads, runner = ItemReads([("romamo", "OWNER", question)], kind="Issue"), Runner()
    with pytest.raises(ReleaseError, match=r"relay grammar.*relay not counted: format"):
        as_app_1484(tmp_path, host, ["issue", "comment", "41", "--body", VETO_OUT_OF_GRAMMAR], reads, runner=runner)
    assert runner.calls == []


def test_s144_5_as_the_host_the_question_is_read_before_the_grammar_too(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    runner = Runner(code=0)
    with pytest.raises(ReleaseError, match=REFUSED):
        reads = ItemReads([], kind="Issue")
        _as_host(root, host, ["issue", "comment", "41", "--body", VETO_OUT_OF_GRAMMAR], reads, runner)
    with pytest.raises(ReleaseError, match=r"relay grammar.*relay not counted: format"):
        reads = ItemReads([("romamo", "OWNER", QUESTION)], kind="Issue")
        _as_host(root, host, ["issue", "comment", "41", "--body", VETO_OUT_OF_GRAMMAR], reads, runner)
    assert runner.calls == []


def test_s144_5_a_veto_relay_after_a_decided_marker_still_posts(tmp_path: Path, host: Host) -> None:
    reads = ItemReads([("romamo", "OWNER", DECIDED)], kind="Issue")
    runner = as_app_1484(tmp_path, host, ["issue", "comment", "41", "--body", VETO_RELAY], reads)
    assert len(runner.calls) == 1  # D-103


# -- S-144-6 ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "doc",
    [
        "github-issue-triage/references/needs-decision.md",
        "github-issue-triage/SKILL.md",
        "product-intake/SKILL.md",
    ],
)
def test_s144_6_the_skills_name_decision_note_and_decided(doc: str) -> None:
    text = (SKILLS / doc).read_text(encoding="utf-8")
    assert "decision note" in text
    assert "`decided`" in text
