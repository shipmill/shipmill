"""`shipmill item done` (#3876): a person's done report said in a session, relayed by the App as a `done` pair
that every reader of a done report counts from the `--bot-login` alone (D-62), and `shipmill gh`'s refusal of a
hand-written `done` comment on a person's item"""

from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items import item_rules, item_text
from shipmill.domain.marks.agent_marker import marked
from shipmill.forge import item_facts
from shipmill.ops.refusal import Code

from . import threads
from .test_s158_triage_facts import BOT, REPO, round_trip, said
from .test_s158_triage_person import HANDOFF, classify, person
from .test_s171_text_rules import GitHub
from .write_world import BOT as WORLD_BOT
from .write_world import REPO as WORLD_REPO
from .write_world import World, comment

DONE_PAIR = "Done reported by `@bob`.\n<!-- shipmill:done by=bob -->"
DONE = marked(f"{DONE_PAIR}\n\nRelayed by Claude Code.")
"""The comment `item done 7 --by bob` posts"""


def handed(*after: dict[str, Any]) -> dict[str, Any]:
    """Bob's item, handed off by the App, then what came after"""
    return person(said(HANDOFF, BOT, "NONE", 1), *after)


# -- every reader of a done report counts the App's pair ---------------------------------------------


@pytest.mark.parametrize(
    ("after", "state"),
    [
        (said(DONE, BOT, "NONE", 2), ("VERIFY_DUE", "done reported by @bob")),
        (said(DONE, "eve", "NONE", 2), ("WITH_PERSON", "with @bob since 2026-12-15T09:01:00Z")),
        (said(DONE, "other-app[bot]", "NONE", 2), ("WITH_PERSON", "with @bob since 2026-12-15T09:01:00Z")),
        (said(DONE, "carl", "MEMBER", 2), ("WITH_PERSON", "with @bob since 2026-12-15T09:01:00Z")),
    ],
    ids=["the App's pair", "an outsider's pair", "another Bot's pair", "a member's hand-written pair"],
)
def test_3876_the_apps_done_pair_alone_reads_verify_due(
    tmp_path: Path, after: dict[str, Any], state: tuple[str, str]
) -> None:
    node = handed(after)
    assert classify(node, BOT, None) == state
    kept = round_trip(tmp_path / "shipmill", item_facts.issue_facts(node, REPO))
    person_ = item_text.person_facts(kept, BOT, item_rules.parent_read(node))
    assert person_ == item_rules.person_text(node, REPO, BOT)
    assert classify(node, BOT, None, person_, item_rules.decisions_facts(kept, BOT)) == state


def test_3876_a_done_pair_before_the_newest_hand_off_reports_nothing() -> None:
    node = person(said(HANDOFF, BOT, "NONE", 1), said(DONE, BOT, "NONE", 2), said(HANDOFF, BOT, "NONE", 3))
    assert classify(node, BOT, None)[0] == "WITH_PERSON"


def test_3876_the_text_reader_names_who_reported_it_not_the_app() -> None:
    assert item_rules.person_text(handed(said(DONE, BOT, "NONE", 2)), REPO, BOT).done == ((1, "bob"),)


# -- `item done` posts the pair, and refuses an item it can't answer -----------------------------------

HANDED = comment(101, WORLD_BOT, threads.handoff(step="Run the migration", repo=WORLD_REPO))
ITEM_DONE = ("item", "done", "7")


def world(
    tmp_path: Path, *comments: dict[str, Any], labels: tuple[str, ...] = ("human",), assigned: str = "bob"
) -> World:
    found = World.at(tmp_path, labels=labels, comments=comments)
    found.item["issue"]["assignees"] = [{"login": assigned}] if assigned else []
    return found


def prose(body: str) -> list[str]:
    return body.removesuffix(marked("")).rstrip().splitlines()


def test_3876_item_done_posts_the_done_pair_and_its_note(tmp_path: Path) -> None:
    here = world(tmp_path, HANDED)
    done = here.run(*ITEM_DONE, "--by", "@bob", "--note", "ran it on staging")
    assert (done.code, done.err) == (0, ""), done.out
    assert prose(here.bodies[-1]) == [
        "Done reported by `@bob`.",
        "<!-- shipmill:done by=bob -->",
        "",
        "Relayed by Claude Code.",
        "Note: ran it on staging",
    ]
    assert here.steps == [f"POST repos/{WORLD_REPO}/issues/7/comments"]
    assert done.json["command"] == "item done" and done.json["already"] is False
    again = here.run(*ITEM_DONE, "--by", "bob")  # a second run finds it and posts nothing
    assert again.code == 0 and again.json["already"] is True and len(here.steps) == 1


def test_3876_the_maintainer_or_the_app_may_report_it_done(tmp_path: Path) -> None:
    for by in ("amy", WORLD_BOT):
        here = world(tmp_path / by.replace("[", "").replace("]", ""), HANDED)
        assert here.run(*ITEM_DONE, "--by", by).code == 0
        assert prose(here.bodies[-1])[1] == f"<!-- shipmill:done by={by} -->"


def test_3876_a_dry_run_prints_the_comment_and_writes_nothing(tmp_path: Path) -> None:
    here = world(tmp_path, HANDED)
    done = here.run(*ITEM_DONE, "--by", "bob", "--dry-run")
    assert done.code == 0 and here.steps == []
    assert done.json["dry_run"] is True and "<!-- shipmill:done by=bob -->" in done.json["lines"][0]


@pytest.mark.parametrize(
    ("labels", "comments", "by", "code"),
    [
        ((), (HANDED,), "bob", Code.NOT_THIS_KIND),
        (("role:design",), (), "bob", Code.NOT_THIS_KIND),
        (("human",), (comment(101, "eve", HANDED["body"]),), "bob", Code.NOT_THIS_KIND),
        (("human",), (HANDED,), "eve", Code.NOT_MAINTAINER),
    ],
    ids=["no person's item", "no hand-off", "an outsider's hand-off", "by no assignee or maintainer"],
)
def test_3876_item_done_refuses_what_no_reader_would_count(
    tmp_path: Path, labels: tuple[str, ...], comments: tuple[dict[str, Any], ...], by: str, code: Code
) -> None:
    here = world(tmp_path, *comments, labels=labels)
    done = here.run(*ITEM_DONE, "--by", by)
    assert done.code == 2 and here.steps == []
    assert done.codes == [code]


# -- `shipmill gh` refuses a hand-written done report on a person's item ------------------------------


@pytest.mark.parametrize("text", ["done", "Done: ran it", "DONE.", "\ndone, see the log"])
@pytest.mark.parametrize("labels", [("human",), ("role:ops",)])
def test_3876_a_done_comment_by_hand_on_a_persons_item_names_item_done(text: str, labels: tuple[str, ...]) -> None:
    refused = GitHub(labels=labels).refuses("issue", "comment", "7", "--body", text)
    assert [r.code for r in refused.refusals] == [Code.RELAY_BY_OPERATION]
    assert "item done 7 --by <login>" in (refused.refusals[0].fix or "")


@pytest.mark.parametrize(
    ("labels", "text"),
    [((), "done"), (("human",), "doneness of the step"), (("human",), "It is done"), (("bug",), "Done: ran it")],
    ids=["no label", "done is no word of its own", "done is not first", "no person's label"],
)
def test_3876_any_other_comment_passes(labels: tuple[str, ...], text: str) -> None:
    github = GitHub(labels=labels)
    github.write("issue", "comment", "7", "--body", text)
    assert len(github.sent) == 1
