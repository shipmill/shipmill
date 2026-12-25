"""Spec 144: `shipmill decision note` records a maintainer's choice on an item with no
needs-decision question, triage and intake read it, and `shipmill gh` reads a relay's question
before its grammar, naming the command. No test reaches the network"""

import dataclasses
import json
import re
from pathlib import Path
from typing import Any

import pytest

from shipmill import decision_note, question_family
from shipmill.agent_marker import marked
from shipmill.answer import Comment
from shipmill.decision_label import _triage
from shipmill.decision_note import NoteRequest
from shipmill.domain.items import intake_rows
from shipmill.errors import ReleaseError
from shipmill.item_marks import HOME
from shipmill.model import CommentRef
from shipmill.operations import Refused

from . import intake_out, questions, threads
from . import writes as wt
from .test_answer import BOT, MAINTAINERS, FakeHub, asked, at, item
from .test_app_gh import Host, ItemReads, Runner, as_app_1484, checkout, host
from .test_app_gh_relay_question import DECIDED, HEADER, HOST_CONFIG, QUESTION, RELAY, VETO_RELAY, _as_host
from .test_moves import URL, FakeGh, cli
from .test_triage_upstream import run_triage, said

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

__all__ = ["host"]  # the fixture, shared with test_app_gh

SKILLS = Path(__file__).resolve().parents[1] / "skills"
# the note `decision note` composes (S-160-32): its pair, then the agent's prose
BODY = (
    "Decision note by `@amy`: keep the incremental way, until the module's steps have landed.\n"
    "<!-- shipmill:decision-note by=amy choice=keep%20the%20incremental%20way "
    "until=the%20module's%20steps%20have%20landed -->\n\nRecorded by Claude Code."
)
NOTE = marked(BODY)  # as posted, under the agent marker
# the legacy note (spec 144 before spec 160): no reader reads it, part 4's migration does
LEGACY = (
    "<!-- shipmill:decision-note -->\nDecided by `@amy`, recorded by Claude Code\n\n"
    "Choice: keep the incremental way\nUntil: the module's steps have landed"
)


def note(text: str = "keep the incremental way", until: str | None = "the module's steps have landed") -> NoteRequest:
    return NoteRequest(7, "amy", text, until)


def run(hub: FakeHub, request: NoteRequest) -> list[str]:
    out: list[str] = []
    assert decision_note.run(request, hub, MAINTAINERS, out.append).dry_run is request.dry_run
    return out


# -- S-144-1 ---------------------------------------------------------------------------------


def test_s144_1_a_note_posts_its_marker_by_choice_and_until_and_moves_no_label() -> None:
    hub = FakeHub(item())
    assert run(hub, note()) == ["https://github.com/o/r/issues/7#issuecomment-1"]
    assert hub.written == [("comment", BODY)]  # one comment, no unlabel


def test_s144_1_without_until_the_note_has_no_until_line() -> None:
    hub = FakeHub(item())
    run(hub, note(until=None))
    body = hub.written[0][1]
    assert body.splitlines()[:2] == [
        "Decision note by `@amy`: keep the incremental way.",
        "<!-- shipmill:decision-note by=amy choice=keep%20the%20incremental%20way -->",
    ]
    assert "until" not in body


def test_s144_1_an_answered_question_leaves_the_item_open_to_a_note() -> None:
    # the maintainer's reply settles the question, as the App's reading of it says (spec 160 section 3)
    reading = threads.reading(12, at(2), repo=HOME, question=CommentRef(1), option=1)
    replied = [Comment("amy", "OWNER", "1", at(2), "12"), Comment(BOT, "NONE", reading, at(59), "99")]
    hub = FakeHub(item(("needs-decision",), [asked(), *replied]))
    run(hub, note())
    assert [kind for kind, _ in hub.written] == ["comment"]


def test_s144_1_through_the_cli_it_prints_the_url_alone(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, '[agents]\nprompt = "/t"\nidentity = "host"\n')
    gh = FakeGh(labels=())
    assert cli(root, host, gh, "note", "7", "--text", "keep it", entity="decision") == 0
    assert wt.writes(gh.calls) == [wt.COMMENT]  # no label step
    assert capsys.readouterr().out.splitlines() == [URL]  # D-192: no state line after it


# -- #3226: one decision, one record ----------------------------------------------------------


def noted(minute: int, id_: str, **flags: str) -> Comment:
    request = NoteRequest(7, **{"by": "amy", "text": "hold until 2027-01-05", **flags})  # type: ignore[arg-type]
    return Comment(BOT, "NONE", marked(decision_note.compose(item(), request, BOT, MAINTAINERS)), at(minute), id_)


def test_3226_a_note_that_repeats_the_newest_record_posts_nothing() -> None:
    again = NoteRequest(7, "Amy", " hold until 2027-01-05 ")
    relayed = Comment(BOT, "NONE", questions.relay(own="hold until 2027-01-05", by="amy"), at(3), "33")
    for thread in ([noted(3, "33"), Comment("bob", "OWNER", "seen", at(4), "44")], [asked(), relayed]):
        hub = FakeHub(item((), thread))
        assert run(hub, again) == ["already recorded: https://github.com/o/r/issues/7#issuecomment-33"]
        assert hub.written == []


def test_3226_a_note_that_says_something_else_is_a_new_one() -> None:
    same = NoteRequest(7, "amy", "hold until 2027-01-05")
    by_ann = Comment(BOT, "NONE", noted(3, "33").body.replace("amy", "ann"), at(3), "33")
    for thread in (
        [by_ann],
        [noted(3, "33", text="go on")],
        [noted(3, "33", until="the release")],
        [noted(3, "33"), noted(4, "44", text="go on")],  # decided again after another decision
        [noted(3, "33"), Comment("amy", "OWNER", "no, go on", at(4), "44")],  # their own words since
        [noted(3, "33"), asked(), Comment(BOT, "NONE", questions.relay(1, by="amy"), at(5), "55")],
    ):
        hub = FakeHub(item((), thread))
        run(hub, same)
        assert [kind for kind, _ in hub.written] == ["comment"]


@pytest.mark.parametrize(("since", "posts"), [((), 0), (("no, go on",), 1)], ids=["repeated", "their-words-since"])
def test_3226_a_note_written_as_its_own_maintainer_is_no_word_of_theirs(since: tuple[str, ...], posts: int) -> None:
    """With `identity = "host"` shipmill's comments are the maintainer's by login; the agent marker
    tells the two apart (D-62)"""
    recorded = dataclasses.replace(noted(3, "33"), login="amy", association="OWNER")
    hub = FakeHub(item((), [recorded, *(Comment("amy", "OWNER", text, at(4), "44") for text in since)]), "amy")
    run(hub, NoteRequest(7, "amy", "hold until 2027-01-05"))
    assert len(hub.written) == posts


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
    ) == [BODY]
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
    assert _triage().decision_note(marked(bare)) == {"by": "amy", "choice": "keep the incremental way", "until": None}


@pytest.mark.parametrize(
    "body",
    [
        BODY,  # no agent marker: a person's prose
        marked(BODY.split("\n", 2)[2]),  # no pair
        "Triage: done\n\n" + NOTE,  # the pair doesn't open the comment
        NOTE.replace(" choice=keep%20the%20incremental%20way", ""),  # no choice
        NOTE.replace("`@amy`", "@amy"),  # the visible line disagrees with its marker
        NOTE.replace("keep the incremental way,", "keep it,"),
        question_family.relay_pair("o/r", by="amy", option=1) + "\n\n" + NOTE,  # a relay opens it
    ],
    ids=["unsigned", "no-pair", "not-first", "no-choice", "bare-login", "other-choice", "relay-first"],
)
def test_s144_3_a_note_out_of_its_form_reads_nothing(body: str) -> None:
    assert _triage().decision_note(body) is None


def test_2960_a_legacy_note_reads_nothing() -> None:
    """spec 160 section 6: the legacy note is prose no reader reads, signed or not"""
    ts = _triage()
    assert ts.decision_note(LEGACY) is None and ts.decision_note(marked(LEGACY)) is None
    assert ts.decision_notes(_issue(said(marked(LEGACY), BOT, "NONE", bot=True)), BOT) == []


def test_s144_3_an_untrusted_authors_note_reads_nothing() -> None:
    ts = _triage()
    assert ts.decision_notes(_issue(said(NOTE, "eve", "NONE")), BOT) == []
    assert ts.decision_notes(_issue(said(NOTE, "amy", "OWNER")), BOT)[0]["by"] == "amy"
    assert ts.decision_notes(_issue(said(BODY, "amy", "OWNER")), BOT) == []  # unsigned: prose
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
    measure = marked(question_family.pair(question_family.NOTE_KIND, by="amy", choice="measure first"))
    assert _triage().decision_note(measure) is not None
    older = {**said(measure), "createdAt": "2026-12-12T10:00:00Z"}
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
    issue = {"number": 9, "comments": {"nodes": [said(NOTE)]}}
    rows = [intake_rows.Item(9, "opportunity", "an opportunity", 0), intake_rows.Item(10, "issue", "a request", 0)]
    found = intake_rows.with_decided(rows, [issue, {"number": 10, "comments": {"nodes": []}}], BOT)
    assert intake_rows.json_row(found[0])["decided"]["choice"] == "keep the incremental way"
    assert "decided" not in intake_rows.json_row(found[1])
    shown = intake_out.text(intake_out.answer(found[:1]))[1]
    assert "decided: keep the incremental way; until the module's steps have landed" in shown
    request = intake_rows.with_decided([intake_rows.Item(10, "issue", "a request", 0)], [{**issue, "number": 10}], BOT)
    assert intake_rows.json_row(request[0])["decided"]["by"] == "amy"


# -- S-144-5 ---------------------------------------------------------------------------------

# S-143-8 refines S-144-5: a relay by hand is refused once, before any read, naming `decision note`
REFUSED = r"a relay is written by its operation.*decision note 41 --by <login> --text \"<choice>\""
OUT_OF_GRAMMAR = f"{HEADER}\n\nAnswered in the session: 1\n\nThanks, and rename the flag later."


@pytest.mark.parametrize("body", [RELAY, OUT_OF_GRAMMAR], ids=["in-grammar", "out-of-grammar"])
def test_s144_5_a_relay_on_an_item_with_no_question_is_refused_once_naming_decision_note(
    tmp_path: Path, host: Host, body: str
) -> None:
    reads, runner = ItemReads([], kind="Issue"), Runner()
    with pytest.raises(ReleaseError, match=REFUSED):
        as_app_1484(tmp_path, host, ["issue", "comment", "41", "--body", body], reads, runner=runner)
    assert runner.calls == []  # gh never ran


def test_s144_5_on_an_item_with_a_question_a_relay_out_of_grammar_is_refused_naming_its_operation(
    tmp_path: Path, host: Host
) -> None:
    question = questions.question("rename?", ("Rename", "Keep"), to="romamo")
    reads, runner = ItemReads([("romamo", "OWNER", question)], kind="Issue"), Runner()
    with pytest.raises(ReleaseError, match=REFUSED):  # S-143-8: its operation, whatever the thread holds
        as_app_1484(tmp_path, host, ["issue", "comment", "41", "--body", OUT_OF_GRAMMAR], reads, runner=runner)
    assert runner.calls == []


def test_s144_5_as_the_host_a_relay_by_hand_is_refused_too(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    runner = Runner(code=0)
    with pytest.raises(ReleaseError, match=REFUSED):
        _as_host(root, host, ["issue", "comment", "41", "--body", OUT_OF_GRAMMAR], ItemReads([], kind="Issue"), runner)
    with pytest.raises(ReleaseError, match=REFUSED):
        reads = ItemReads([("romamo", "OWNER", QUESTION)], kind="Issue")
        _as_host(root, host, ["issue", "comment", "41", "--body", OUT_OF_GRAMMAR], reads, runner)
    assert runner.calls == []


def test_s144_5_a_veto_relay_by_hand_after_a_decided_marker_is_refused(tmp_path: Path, host: Host) -> None:
    # spec 150 amends S-144-5: `decision veto` writes the veto relay, and by hand it is refused
    reads, runner = ItemReads([("romamo", "OWNER", DECIDED)], kind="Issue"), Runner()
    with pytest.raises(Refused, match="a relay is written by its operation"):
        as_app_1484(tmp_path, host, ["issue", "comment", "41", "--body", VETO_RELAY], reads, runner=runner)
    assert runner.calls == []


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
