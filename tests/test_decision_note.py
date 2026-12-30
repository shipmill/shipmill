"""Spec 144: `shipmill decision note` records a maintainer's choice on an item with no
needs-decision question, triage and intake read it, and `shipmill gh` reads a relay's question
before its grammar, naming the command. No test reaches the network"""

import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import intake_rows, triage_text
from shipmill.domain.items.origin import GATE_ENV
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.codec import CommentRef
from shipmill.ops.refusal import Refused

from . import intake_out, questions, threads
from .test_app_gh import Host, ItemReads, Runner, as_app_1484, checkout, host
from .test_app_gh_relay_question import DECIDED, HEADER, HOST_CONFIG, QUESTION, RELAY, VETO_RELAY, _as_host
from .test_triage_upstream import run_triage, said
from .write_world import BOT, QUESTION_ID, REPO, World, comment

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


NOTED = ("decision", "note", "7", "--by", "amy")
KEEP = (*NOTED, "--text", "keep the incremental way", "--until", "the module's steps have landed")
HOLD = (*NOTED, "--text", "hold until 2027-01-05")
ASKED = comment(QUESTION_ID, BOT, questions.question("which way?", ("Go: lands", "Stay: waits"), to="amy"))


def at(minute: int) -> str:
    return f"2026-12-20T10:{minute:02d}:00Z"


def noted(minute: int, id_: int, choice: str = "hold until 2027-01-05", login: str = BOT, **kw: Any) -> dict[str, Any]:
    association = "NONE" if login == BOT else "OWNER"
    return comment(id_, login, questions.note(choice, **{"by": "amy", **kw}), at(minute), association)


# -- S-144-1 ---------------------------------------------------------------------------------


# proves: S-144-1, S-171-26
def test_s144_1_a_note_posts_its_marker_by_choice_and_until_and_moves_no_label(tmp_path: Path) -> None:
    world = World.at(tmp_path, labels=("needs-decision",))
    done = world.run(*KEEP)
    assert world.bodies == [NOTE] and world.steps == [f"POST repos/{REPO}/issues/7/comments"]
    assert done.json == {
        "ok": True,
        "command": "decision note",
        "item": f"{REPO}#7",
        "comment": world.item["comments"][-1]["html_url"],
        "dry_run": False,
        "label_removed": False,
        "already": False,
        "lines": [],
    }


def test_s144_1_without_until_the_note_has_no_until_line(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    assert world.run(*NOTED, "--text", "keep the incremental way").code == 0
    assert world.bodies[0].splitlines()[:2] == [
        "Decision note by `@amy`: keep the incremental way.",
        "<!-- shipmill:decision-note by=amy choice=keep%20the%20incremental%20way -->",
    ]
    assert "until" not in world.bodies[0]


def test_s144_1_an_answered_question_leaves_the_item_open_to_a_note(tmp_path: Path) -> None:
    # the maintainer's reply settles the question, as the App's reading of it says (spec 160 section 3)
    reading = threads.reading(12, at(2), repo=REPO, question=CommentRef(QUESTION_ID), option=1)
    replied = (comment(12, "amy", "1", at(2), "OWNER"), comment(99, BOT, reading, at(59)))
    world = World.at(tmp_path, labels=("needs-decision",), comments=(ASKED, *replied))
    assert world.run(*KEEP).code == 0
    assert world.bodies[-1] == NOTE and world.labels == ["needs-decision"]


# -- #3226: one decision, one record ----------------------------------------------------------


def test_3226_a_note_that_repeats_the_newest_record_posts_nothing(tmp_path: Path) -> None:
    again = ("decision", "note", "7", "--by", "Amy", "--text", " hold until 2027-01-05 ")
    relayed = comment(33, BOT, questions.relay(own="hold until 2027-01-05", by="amy"), at(3))
    seen = comment(44, "bob", "seen", at(4), "OWNER")
    for place, thread in enumerate(((noted(3, 33), seen), (ASKED, relayed))):
        world = World.at(tmp_path / str(place), comments=thread)
        done = world.run(*again)
        assert (done.code, done.json["already"], world.steps) == (0, True, [])
        assert done.json["comment"].endswith("#issuecomment-33")


def test_3226_a_note_that_says_something_else_is_a_new_one(tmp_path: Path) -> None:
    for place, thread in enumerate(
        (
            (noted(3, 33, by="ann"),),
            (noted(3, 33, "go on"),),
            (noted(3, 33, until="the release"),),
            (noted(3, 33), noted(4, 44, "go on")),  # decided again after another decision
            (noted(3, 33), comment(44, "amy", "no, go on", at(4), "OWNER")),  # their own words since
            (noted(3, 33), ASKED, comment(55, BOT, questions.relay(1, by="amy"), at(5))),
        )
    ):
        world = World.at(tmp_path / str(place), comments=thread)
        assert not world.run(*HOLD).json["already"] and len(world.steps) == 1, place


@pytest.mark.parametrize(("since", "posts"), [((), 0), (("no, go on",), 1)], ids=["repeated", "their-words-since"])
def test_3226_a_note_written_as_its_own_maintainer_is_no_word_of_theirs(
    tmp_path: Path, since: tuple[str, ...], posts: int
) -> None:
    """With `identity = "host"` shipmill's comments are the maintainer's by login; the agent marker
    tells the two apart (D-62)"""
    said = (comment(44, "amy", text, at(4), "OWNER") for text in since)
    world = World.at(tmp_path, comments=(noted(3, 33, login="amy"), *said))
    world.replay.state["viewer"] = "amy"
    assert world.run(*HOLD).code == 0
    assert len(world.steps) == posts


# -- S-144-2 ---------------------------------------------------------------------------------


# proves: S-144-2
@pytest.mark.parametrize(
    ("given", "refused"),
    [
        (("--text", "  "), "--text is empty"),
        (("--text", "keep it\nand more"), "--text holds several lines"),
        (("--text", "keep it", "--until", ""), "--until is empty"),
        (("--text", "keep it", "--until", "a\nb"), "--until holds several lines"),
    ],
    ids=["empty-text", "multi-line-text", "empty-until", "multi-line-until"],
)
def test_s144_2_a_note_its_reader_wouldnt_count_exits_2_and_writes_nothing(
    tmp_path: Path, given: tuple[str, ...], refused: str
) -> None:
    world = World.at(tmp_path)
    done = world.run(*NOTED, *given)
    [refusal] = done.json["refusals"]
    assert (done.code, refusal["code"], refusal["rule"], world.steps) == (2, "BAD_ARGUMENTS", "S-144-2", [])
    assert refused in refusal["message"]


def test_s144_2_an_open_question_is_answered_with_decision_answer(tmp_path: Path) -> None:
    world = World.at(tmp_path, comments=(ASKED,))
    done = world.run("decision", "note", "7", "--by", "zed", "--text", "x\ny")
    assert (done.codes, world.steps) == (["NOT_MAINTAINER", "OPEN_QUESTION", "BAD_ARGUMENTS"], [])
    assert "decision answer 7 <option> --by zed" in done.json["refusals"][1]["fix"]


# -- S-144-7, S-144-8: --accept ----------------------------------------------------------------


ACCEPT = (*NOTED, "--accept")


# proves: S-144-7
def test_s144_7_accept_writes_its_key_and_fills_the_choice_in(tmp_path: Path) -> None:
    world = World.at(tmp_path, labels=("bug",))
    assert world.run(*ACCEPT).code == 0
    assert world.bodies[0].splitlines()[:2] == [
        "Decision note by `@amy`, accepting the issue: build it.",
        "<!-- shipmill:decision-note by=amy choice=build%20it accept=yes -->",
    ]
    assert world.steps == [f"POST repos/{REPO}/issues/7/comments"] and world.labels == ["bug"]
    assert question_family.note(world.bodies[0]) == question_family.Note("amy", "build it", None, True)
    assert world.run(*ACCEPT).json["already"] and len(world.steps) == 1  # a second run writes nothing


def test_s144_7_accept_keeps_the_text_given_and_a_dry_run_writes_nothing(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    done = world.run(*ACCEPT, "--text", "the CLI half only", "--dry-run")
    assert "accepting the issue: the CLI half only." in done.json["lines"][0]
    assert (done.code, world.steps) == (0, [])


@pytest.mark.parametrize("accepted", [False, True])
def test_s144_7_the_same_words_with_and_without_accept_are_two_choices(tmp_path: Path, accepted: bool) -> None:
    before = comment(33, BOT, questions.note("build it", by="amy", accept=accepted), at(3))
    world = World.at(tmp_path, comments=(before,))
    flags = ("--text", "build it") if accepted else ("--accept",)
    assert not world.run(*NOTED, *flags).json["already"] and len(world.steps) == 1


def test_s144_7_a_note_needs_its_text_or_accept(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    done = world.run(*NOTED)
    assert (done.codes, world.steps) == (["BAD_ARGUMENTS"], [])
    assert "--text (or --accept)" in done.json["refusals"][0]["message"]


# proves: S-144-8
def test_s144_8_accept_is_refused_in_a_gate_session_where_a_plain_note_is_not(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.environ = {**world.environ, GATE_ENV: "1"}
    for flags in ((), ("--dry-run",)):
        done = world.run(*ACCEPT, *flags)
        [refusal] = done.json["refusals"]
        assert (done.code, refusal["code"], refusal["rule"], world.steps) == (2, "ACCEPT_IN_GATE", "S-144-8", [])
    assert world.run(*HOLD).code == 0 and len(world.steps) == 1


def test_s144_8_accept_is_refused_for_no_maintainer_with_until_and_on_a_pull_request(tmp_path: Path) -> None:
    world = World.at(tmp_path / "issue")
    done = world.run("decision", "note", "7", "--by", "zed", "--accept", "--until", "the release")
    assert (done.codes, world.steps) == (["NOT_MAINTAINER", "BAD_ARGUMENTS"], [])
    pull = World.at(tmp_path / "pull", pull=True)
    assert (pull.run(*ACCEPT).codes, pull.steps) == (["NOT_THIS_KIND"], [])


# -- S-144-3 ---------------------------------------------------------------------------------


def _issue(*comments: dict[str, Any]) -> dict[str, Any]:
    return {"number": 7, "comments": {"nodes": list(comments)}}


def test_s144_3_the_reader_reads_the_composed_note() -> None:
    assert triage_text.decision_note(NOTE) == {
        "by": "amy",
        "choice": "keep the incremental way",
        "until": "the module's steps have landed",
    }
    bare = questions.note("keep the incremental way", by="amy")
    assert triage_text.decision_note(bare) == {"by": "amy", "choice": "keep the incremental way", "until": None}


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
    assert triage_text.decision_note(body) is None


def test_2960_a_legacy_note_reads_nothing() -> None:
    """spec 160 section 6: the legacy note is prose no reader reads, signed or not"""
    assert triage_text.decision_note(LEGACY) is None and triage_text.decision_note(marked(LEGACY)) is None
    assert triage_text.decision_notes(_issue(said(marked(LEGACY), BOT, "NONE", bot=True)), BOT) == []


def test_s144_3_an_untrusted_authors_note_reads_nothing() -> None:
    assert triage_text.decision_notes(_issue(said(NOTE, "eve", "NONE")), BOT) == []
    assert triage_text.decision_notes(_issue(said(NOTE, "amy", "OWNER")), BOT)[0]["by"] == "amy"
    assert triage_text.decision_notes(_issue(said(BODY, "amy", "OWNER")), BOT) == []  # unsigned: prose
    assert triage_text.decision_notes(_issue(said(marked(NOTE), BOT, "NONE", bot=True)), BOT)[0]["choice"] == (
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
    assert triage_text.decision_note(measure) is not None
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
    with pytest.raises(ShipmillError, match=REFUSED):
        as_app_1484(tmp_path, host, ["issue", "comment", "41", "--body", body], reads, runner=runner)
    assert runner.calls == []  # gh never ran


def test_s144_5_on_an_item_with_a_question_a_relay_out_of_grammar_is_refused_naming_its_operation(
    tmp_path: Path, host: Host
) -> None:
    question = questions.question("rename?", ("Rename", "Keep"), to="romamo")
    reads, runner = ItemReads([("romamo", "OWNER", question)], kind="Issue"), Runner()
    with pytest.raises(ShipmillError, match=REFUSED):  # S-143-8: its operation, whatever the thread holds
        as_app_1484(tmp_path, host, ["issue", "comment", "41", "--body", OUT_OF_GRAMMAR], reads, runner=runner)
    assert runner.calls == []


def test_s144_5_as_the_host_a_relay_by_hand_is_refused_too(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    runner = Runner(code=0)
    with pytest.raises(ShipmillError, match=REFUSED):
        _as_host(root, host, ["issue", "comment", "41", "--body", OUT_OF_GRAMMAR], ItemReads([], kind="Issue"), runner)
    with pytest.raises(ShipmillError, match=REFUSED):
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
