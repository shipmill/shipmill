"""`shipmill decision answer` (spec 107, spec 171): the maintainer's answer to an open question. The
rules it shares with every relay are in `test_relay_commands.py`"""

from pathlib import Path
from typing import Any

import pytest

from shipmill.agent_marker import marked
from shipmill.app_gh import LabelEdit
from shipmill.decision_label import WITHDRAWN, removing_refusal
from shipmill.domain.items import item_rules
from shipmill.domain.marks import question_family
from shipmill.domain.marks.codec import CommentRef

from . import questions, threads
from .test_plans import POSTED as PLAN
from .write_world import BOT, CONFIG, QUESTION_ID, REPO, World, comment

OPTIONS = ("Take every recommendation: it lands", "Keep it open: nothing lands")
QUESTION = questions.question("which way?", OPTIONS, to="amy")
ANSWER = ("decision", "answer", "7")
BY = ("--by", "amy")
OPTION_2 = [
    "Decision by `@amy` on comment 101: option 2.",
    "<!-- shipmill:relay by=amy question=101 option=2 -->",
    "",
    "Relayed by Claude Code.",
    "Option 2. Keep it open",
]


def at(minute: int) -> str:
    return f"2026-12-20T10:{minute:02d}:00Z"


def asked(id_: int = QUESTION_ID, body: str = QUESTION, minute: int = 1) -> dict[str, Any]:
    return comment(id_, BOT, body, at(minute))


def ours(id_: int, body: str, minute: int) -> dict[str, Any]:
    return comment(id_, BOT, marked(body), at(minute))


def read_reply(option: int) -> list[dict[str, Any]]:
    """Amy's typed answer, then the App's reading of it, through which alone it answers"""
    reading = threads.reading(12, at(2), repo=REPO, question=CommentRef(QUESTION_ID), option=option)
    return [comment(12, "amy", str(option), at(2), "OWNER"), comment(99, BOT, reading, at(3))]


def opened(tmp_path: Path, *after: dict[str, Any], **kw: Any) -> World:
    """An item whose question is open, unless what stands after it says otherwise"""
    return World.at(tmp_path, labels=("needs-decision",), comments=(asked(), *after), **kw)


@pytest.fixture
def world(tmp_path: Path) -> World:
    return opened(tmp_path)


def prose(body: str) -> list[str]:
    """A posted comment's lines, less the agent marker the writer ends it with"""
    return body.removesuffix(marked("")).rstrip().splitlines()


# proves: S-107-1, S-171-1
def test_s171_1_an_option_posts_the_relay_takes_the_label_off_and_prints_one_flat_object(world: World) -> None:
    done = world.run(*ANSWER, "2", *BY)
    assert prose(world.bodies[-1]) == OPTION_2
    assert world.steps == [f"POST repos/{REPO}/issues/7/comments", "EDIT issue 7"] and world.labels == []
    assert (done.code, done.err) == (0, "")
    assert done.json == {
        "ok": True,
        "command": "decision answer",
        "item": f"{REPO}#7",
        "comment": f"https://github.com/{REPO}/issues/7#issuecomment-9000000000",
        "dry_run": False,
        "label_removed": True,
        "already": False,
        "lines": [],
    }


def test_s171_1_a_terminal_gets_the_comments_url(world: World) -> None:
    done = world.run(*ANSWER, "2", *BY, tty=True)
    assert done.out == f"https://github.com/{REPO}/issues/7#issuecomment-9000000000\n"


def test_s107_1_a_pull_requests_label_comes_off_as_a_pull_requests(tmp_path: Path) -> None:
    world = opened(tmp_path, pull=True)
    assert world.run(*ANSWER, "1", *BY).code == 0
    assert world.steps[-1] == "EDIT pr 7"


# proves: S-107-2
@pytest.mark.parametrize(
    ("given", "line", "said"),
    [
        (("1",), "1", "Option 1. Take every recommendation"),
        (("--own", "only h2"), "own", "Their own answer: only h2"),
    ],
)
@pytest.mark.parametrize("basis", [None, "item", "round", "standing"])
@pytest.mark.parametrize("note", [None, "checked in the session"])
def test_s107_2_every_reader_counts_the_relay(
    world: World, given: tuple[str, ...], line: str, said: str, basis: str | None, note: str | None
) -> None:
    flags = (*(() if basis is None else ("--basis", basis)), *(() if note is None else ("--note", note)))
    assert world.run(*ANSWER, *given, *flags, *BY).code == 0
    body = world.bodies[-1]
    assert prose(body)[4:] == [said, *([] if note is None else [f"Note: {note}"])]
    relay = question_family.relay(body, REPO)
    assert relay is not None
    assert (relay.line, relay.question, relay.basis, relay.refused) == (line, QUESTION_ID, basis, None)
    comments = [
        item_rules.Comment(c["user"]["login"], c["author_association"], c["body"]) for c in world.item["comments"]
    ]
    assert item_rules.relay_left(item_rules.turns(comments, BOT), BOT, {"amy"}) == (1, "amy", None)
    reply = threads.answer_to({"author": {"login": BOT}, "body": body}, frozenset({BOT}), {"amy"})
    assert reply == ("" if line == "own" else line)  # pr_gate.py reads an option, and own=yes takes none
    # shipmill gh's label rule lets needs-decision come off after it (#1312)
    assert removing_refusal(comments, BOT, LabelEdit("gh issue edit", None, 7, False, True), REPO) is None


# proves: S-107-3
@pytest.mark.parametrize(
    ("given", "code", "said"),
    [
        (("3",), "NO_SUCH_OPTION", "lists no option 3 (its options: 1, 2)"),
        (("--own", "  "), "BAD_ARGUMENTS", "--own is empty"),
        (("--own", "a\nb"), "BAD_ARGUMENTS", "--own holds several lines"),
        (("1", "--note", "x\ny"), "BAD_ARGUMENTS", "--note holds several lines"),
        (("1", "--own", "x"), "BAD_ARGUMENTS", "an option's number or --own, not both"),
        ((), "BAD_ARGUMENTS", "needs an option's number or --own"),
        (("1", "--basis", "always"), "BAD_ARGUMENTS", "invalid choice: 'always'"),
    ],
)
def test_s107_3_an_answer_no_reader_counts_is_refused(
    world: World, given: tuple[str, ...], code: str, said: str
) -> None:
    done = world.run(*ANSWER, *given, *BY)
    assert (done.code, done.codes, world.steps) == (2, [code], [])
    assert said in done.json["refusals"][0]["message"]


# proves: S-171-2, S-143-1
def test_s171_2_every_broken_rule_is_in_one_refusal(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    done = world.run(*ANSWER, "1", "--own", "a\nb", "--note", "", "--by", "zed")
    assert (done.code, world.steps) == (2, [])
    assert done.codes == ["NOT_MAINTAINER", "NO_OPEN_QUESTION", "BAD_ARGUMENTS", "BAD_ARGUMENTS", "BAD_ARGUMENTS"]
    assert all(set(refusal) == {"code", "rule", "message", "fix", "next"} for refusal in done.json["refusals"])
    assert [r["next"] for r in done.json["refusals"][:2]] == ["maintainer", "you"]
    assert "decision note 7 --by zed" in done.json["refusals"][1]["fix"]


# -- which question is open --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("labels", "hint"),
    [
        (("goal-plan",), " goal-plan answer 7 accept|decline|hold|send-back --by amy"),  # #1850
        (("goal-plan", "needs-decision"), " goal-plan answer 7 accept|decline|hold|send-back --by amy"),
        (("needs-decision",), ' decision note 7 --by amy --text "<choice>"'),
        (("opportunity", "planned"), ' decision note 7 --by amy --text "<choice>"'),
    ],
)
def test_s107_3_an_item_with_no_question_names_the_command_that_fits(
    tmp_path: Path, labels: tuple[str, ...], hint: str
) -> None:
    world = World.at(tmp_path, labels=labels, body=PLAN)
    [refusal] = world.run(*ANSWER, "--own", "accept", *BY).json["refusals"]
    assert (refusal["code"], refusal["rule"]) == ("NO_OPEN_QUESTION", "S-107-3")
    assert refusal["message"].startswith("#7 carries no open needs-decision question")
    assert refusal["fix"].endswith(hint)


# #3054: a question as 0.336.0, released before spec 160's writers, still posts it: bare marker lines
# and an agent marker with no visible line above it, a legacy text (D-199, D-204)
LEGACY = (
    "<!-- shipmill:needs-decision -->\n<!-- shipmill:zone rule-departure -->\n"
    "@amy Decision needed: which way?\n\n1. Take it (recommended)\n2. Leave it\n\n<!-- shipmill:agent -->"
)


def test_s107_3_a_legacy_question_is_asked_again_and_a_persons_own_is_none(tmp_path: Path) -> None:
    old = "2026-11-20T10:01:00Z"
    world = World.at(tmp_path, comments=(comment(11, BOT, LEGACY, old), comment(12, "amy", LEGACY, old, "OWNER")))
    [refusal] = world.run(*ANSWER, "--own", "x", *BY).json["refusals"]
    assert "comment 11 of shipmill's own is a legacy text" in refusal["message"]
    assert " decision ask 7 --to amy " in refusal["fix"]


@pytest.mark.parametrize(
    "after",
    [
        read_reply(2),
        [ours(12, WITHDRAWN, 2)],
    ],
    ids=["a reply that was read", "taken back"],
)
def test_s107_3_a_settled_question_is_no_open_one(tmp_path: Path, after: list[dict[str, Any]]) -> None:
    world = opened(tmp_path, *after)
    done = world.run(*ANSWER, "1", *BY)
    assert (done.codes, world.steps) == (["NO_OPEN_QUESTION"], [])


@pytest.mark.parametrize(
    ("comments", "question"),
    [
        ([asked(), comment(12, "amy", "1", at(2), "OWNER")], 101),  # a reply nothing read answers nothing
        ([asked(), asked(102, minute=2)], 102),
        ([asked(), asked(102, minute=2), ours(103, WITHDRAWN, 3)], 101),  # D-182
        ([comment(101, "bob", QUESTION, at(1), "OWNER")], 101),  # a trusted person's question counts (#1340)
        ([asked(), comment(12, BOT, questions.relay(1, by="bob", asked_body=QUESTION), at(2))], 101),  # S-171-46
        ([asked(), ours(12, question_family.relay_pair(REPO, by="amy", question="99", option=1), 2)], 101),
    ],
    ids=[
        "unread reply",
        "the newest",
        "the newest taken back",
        "a person's",
        "a relay of no maintainer",
        "another's relay",
    ],
)
def test_2737_the_relay_names_the_newest_question_that_stands_whatever_the_label(
    tmp_path: Path, comments: list[dict[str, Any]], question: int
) -> None:
    world = World.at(tmp_path, comments=comments)
    done = world.run(*ANSWER, "1", *BY)
    assert done.code == 0, done
    relay = question_family.relay(world.bodies[-1], REPO)
    assert relay is not None and relay.question == question
    assert not done.json["label_removed"] and len(world.steps) == 1  # the label isn't on


HEAD_A, HEAD_B = "a" * 40, "b" * 40


def repeated(first: str | None, second: str | None, option: int = 1) -> list[dict[str, Any]]:
    """An ask answered at one head and asked again at another"""

    def ask(head: str | None) -> str:
        return questions.question(zone="scope", head=head, asked_for=("scope: src/a.py",), to="amy")

    taken = question_family.relay_pair(REPO, by="amy", question=str(QUESTION_ID), option=option)
    return [asked(body=ask(first)), ours(102, taken, 2), asked(103, ask(second), 3)]


# proves: S-171-26
@pytest.mark.parametrize(
    ("first", "second"), [(HEAD_A, HEAD_B), (None, HEAD_B), (HEAD_A, None)], ids=["another", "first", "none now"]
)
@pytest.mark.parametrize("option", ["1", "2"])
def test_2737_a_question_asked_again_at_another_head_takes_an_answer(
    tmp_path: Path, first: str | None, second: str | None, option: str
) -> None:
    """D-182: the merge gate holds it open where the earlier answer doesn't cover the judged head"""
    world = World.at(tmp_path, labels=("needs-decision",), comments=repeated(first, second), pull=True)
    done = world.run(*ANSWER, option, *BY)
    assert (done.code, done.json["already"], world.labels) == (0, False, [])
    relay = question_family.relay(world.bodies[-1], REPO)
    assert relay is not None and (relay.question, str(relay.option)) == (103, option)
    assert world.run(*ANSWER, option, *BY).json["already"]


@pytest.mark.parametrize("head", [HEAD_A, None], ids=["one head", "no head"])
def test_2737_a_question_asked_again_at_the_same_head_is_settled_by_a_recommended_answer(
    tmp_path: Path, head: str | None
) -> None:
    world = World.at(tmp_path, comments=repeated(head, head), pull=head is not None)
    assert (world.run(*ANSWER, "2", *BY).codes, world.steps) == (["NO_OPEN_QUESTION"], [])
    again = World.at(tmp_path / "other", comments=repeated(head, head, option=2), pull=head is not None)
    assert again.run(*ANSWER, "1", *BY).code == 0


def test_s107_3_an_outsiders_question_is_none(tmp_path: Path) -> None:
    world = World.at(tmp_path, comments=[comment(101, "stranger", QUESTION, at(1), "NONE")])
    assert world.run(*ANSWER, "1", *BY).codes == ["NO_OPEN_QUESTION"]


# -- an answer given twice (#3226) -------------------------------------------------------------


def test_3226_the_same_answer_again_posts_nothing_and_another_is_refused(world: World) -> None:
    assert world.run(*ANSWER, "2", *BY).code == 0
    posted = world.item["comments"][-1]["html_url"]
    again = world.run(*ANSWER, "2", "--by", "@Amy", "--note", "seen twice")
    assert (again.code, again.json["comment"], again.json["already"]) == (0, posted, True)
    assert world.run(*ANSWER, "2", *BY, tty=True).out == f"already posted: {posted}\n"
    assert world.run(*ANSWER, "1", *BY).codes == ["NO_OPEN_QUESTION"]
    assert len(world.steps) == 2


def test_3226_their_own_words_are_compared_as_written(world: World) -> None:
    assert world.run(*ANSWER, "--own", "only h2", *BY).code == 0
    assert world.run(*ANSWER, "--own", " only h2 ", *BY).json["already"]
    assert world.run(*ANSWER, "--own", "only h3", *BY).codes == ["NO_OPEN_QUESTION"]


def test_s171_48_the_maintainers_are_origin_heads_whatever_the_working_tree_says(world: World) -> None:
    config = world.root / ".github" / "shipmill.toml"
    config.write_text(CONFIG.replace('["amy"]', '["zed"]'), encoding="utf-8")
    assert world.run(*ANSWER, "1", "--by", "zed").codes == ["NOT_MAINTAINER"]
    assert world.run(*ANSWER, "1", *BY).code == 0
