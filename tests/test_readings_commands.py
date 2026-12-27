"""`readings record` and `readings show` through the runner (spec 160 part 2, spec 171 slice 11); the
rules of a reading are in `tests/test_s160_reading_once.py`"""

import json
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import readings
from shipmill.domain.marks.codec import READ_KIND, READ_VERSION, Marker, render
from shipmill.forge.item_texts import TextHub
from shipmill.forge.writer import AppReach, Writer
from shipmill.host.git import Git
from shipmill.store.token_files import TokenFiles

from .write_world import ASKED_AT, BOT, CONFIG, REPO, World, comment

RECORD = ("readings", "record", "7", "--of", "101", "--edited", ASKED_AT)
SHOW = ("readings", "show", "7")
SAID = comment(101, "amy", "after the parser, please", association="OWNER")
AGENT = "\n".join(render(Marker.of("agent", REPO)))
POST = f"POST repos/{REPO}/issues/7/comments"


def reading(of: str, **keys: object) -> Marker:
    return Marker.of(READ_KIND, REPO, of=of, edited=ASKED_AT, v=READ_VERSION, **keys)


def kept(id_: int, *marks: Marker, by: str = BOT) -> dict[str, Any]:
    return comment(id_, by, readings.comment_of(marks, REPO))


def world_of(tmp_path: Path, *comments: dict[str, Any]) -> World:
    """An issue shipmill filed, whose body is its own text and owes no reading"""
    return World.at(tmp_path, comments=comments, body=f"The parser.\n\n{AGENT}")


# proves: S-171-23
def test_s171_23_record_posts_the_reading_and_show_prints_it(tmp_path: Path) -> None:
    world = world_of(tmp_path, SAID)
    assert world.run(*SHOW).json["texts"][0]["state"] == "unread"
    done = world.run(*RECORD, "holds=#12")
    [url] = [c["html_url"] for c in world.item["comments"][1:]]
    assert done.json == {
        "ok": True,
        "command": "readings record",
        "item": f"{REPO}#7",
        "comment": url,
        "dry_run": False,
        "label_removed": False,
        "already": False,
        "lines": [],
        "of": "101",
        "replaced": False,
        "dropped": 0,
    }
    assert (done.code, world.steps) == (0, [POST])
    assert world.run(*SHOW).json == {
        "ok": True,
        "command": "readings show",
        "item": f"{REPO}#7",
        "texts": [{"of": "101", "author": "amy", "edited": ASKED_AT, "state": "read", "reading": {"holds": ["#12"]}}],
    }


# proves: S-160-16
def test_s160_16_a_terminal_gets_a_line_per_text_and_the_comments_url(tmp_path: Path) -> None:
    world = world_of(tmp_path, SAID, comment(102, "bob", "looks right", association="MEMBER"))
    assert (
        world.run(*RECORD, "holds=#12", tty=True).out == f"https://github.com/{REPO}/issues/7#issuecomment-9000000000\n"
    )
    assert world.run(*SHOW, tty=True).out.splitlines() == [
        "@amy's comment 101 of 2026-12-20: Read as (comment 101, edited 2026-12-20 10:01, readings v1): holds on #12.",
        "@bob's comment 102 of 2026-12-20: unread",
    ]
    empty = world_of(tmp_path / "none")
    assert empty.run(*SHOW, tty=True).out == f"{REPO}#7 has no text owed a reading\n"


# proves: S-171-23
def test_s171_23_an_outsiders_readings_comment_is_neither_shown_nor_edited(tmp_path: Path) -> None:
    world = world_of(tmp_path, SAID, kept(102, reading("101", holds=["#99"]), by="mallory"))
    assert [text["state"] for text in world.run(*SHOW).json["texts"]] == ["unread"]
    assert world.run(*RECORD).code == 0
    assert world.steps == [POST]


# proves: S-171-3, S-171-23
def test_s171_3_a_write_that_fails_after_another_is_named_and_a_rerun_finishes(tmp_path: Path) -> None:
    other = comment(102, "amy", "and the docs", association="OWNER")
    held = kept(103, reading("101")), kept(104, reading("102", done=True))
    world = world_of(tmp_path, SAID, other, *held)
    world.fail(1)
    done = world.run(*RECORD, "holds=#12")
    assert (done.code, done.codes) == (2, ["FAILED"])
    assert done.json["written"] == [f"https://github.com/{REPO}/issues/7#issuecomment-103"]
    again = world.run(*RECORD, "holds=#12")
    assert (again.code, again.json["comment"]) == (0, done.json["written"][0])
    assert [step.rpartition("/")[2] for step in world.steps] == ["103", "104", "104"]
    assert world.bodies[2] == readings.comment_of([reading("102", done=True), reading("101", holds=["#12"])], REPO)
    assert world.bodies[3] == readings.comment_of([], REPO)
    assert world.run(*RECORD, "holds=#12").json["already"] and len(world.steps) == 3


# proves: S-171-3
def test_s171_3_a_comment_that_landed_with_its_answer_lost_is_found_again(tmp_path: Path) -> None:
    world = world_of(tmp_path, SAID)
    world.fail(0, "HTTP 502: Bad Gateway", landed=True)
    assert world.run(*RECORD, "holds=#12").codes == ["FAILED"]
    again = world.run(*RECORD, "holds=#12").json
    assert (again["already"], again["comment"]) == (True, world.item["comments"][1]["html_url"])
    assert world.steps == [POST]


# proves: S-171-4, S-171-5
def test_s171_5_the_items_cache_row_follows_the_write_and_a_dry_run_leaves_it(tmp_path: Path) -> None:
    world = world_of(tmp_path, SAID)
    world.seed()
    before = world.row()
    shown = world.run(*RECORD, "holds=#12", "--dry-run").json
    assert (shown["comment"], world.steps, world.row()) == (None, [], before)
    assert world.run(*RECORD, "holds=#12").code == 0
    assert world.bodies[1].startswith(shown["lines"][0].rstrip())
    assert before is not None and world.row() != before


def test_the_item_may_be_another_repos_than_the_checkouts(tmp_path: Path) -> None:
    world = world_of(tmp_path, SAID)
    Git(world.root, "t", "t@example.com").run("remote", "set-url", "origin", "https://github.com/romamo/other.git")
    assert world.run(*SHOW).code == 2  # romamo/other has no item 7
    assert world.run(*SHOW, "-R", REPO).json["item"] == f"{REPO}#7"
    assert world.run(*RECORD, "-R", REPO).code == 0
    assert world.steps == [POST]
    assert "owner/name" in world.run(*SHOW, "-R", "demo").json["refusals"][0]["message"]


# D-84
@pytest.mark.parametrize("command", [SHOW, RECORD], ids=["show", "record"])
def test_a_component_reads_and_writes_its_own_repo_alone(tmp_path: Path, command: tuple[str, ...]) -> None:
    config = f'{CONFIG}\n[product]\nhome = "romamo/home"\n'
    world = World.at(tmp_path, comments=(SAID,), config=config)
    refused = world.run(*command, "-R", "romamo/home")
    assert (refused.code, world.replay.state["calls"]) == (2, [])
    assert "romamo/home" in refused.json["refusals"][0]["message"]
    assert world.run(*command, "-R", REPO).code == 0


WRITER = comment(102, "carol", "after the docs", association="CONTRIBUTOR")
READER = comment(103, "dave", "after the tests", association="CONTRIBUTOR")


# D-223, #3618
def test_show_lists_a_contributor_with_write_access_and_leaves_one_without_it(tmp_path: Path) -> None:
    """An author whose association reads CONTRIBUTOR is owed a reading by write access on the item's
    repo, as triage reads it UNREAD, so a session can record it; read access owes none"""
    world = world_of(tmp_path, WRITER, READER)
    asked: list[str] = []

    def permission_of(writer: Writer) -> Callable[[str], str | None]:
        assert writer.repo == REPO

        def read(login: str) -> str | None:
            asked.append(login)
            return {"carol": "write", "dave": "read"}.get(login)

        return read

    world.given["readings_show"] = {"permission_of": permission_of}
    shown = world.run(*SHOW).json["texts"]
    assert [(text["author"], text["state"]) for text in shown] == [("carol", "unread")]
    assert sorted(asked) == ["carol", "dave"]
    done = world.run("readings", "record", "7", "--of", "102", "--edited", ASKED_AT, "holds=#12")
    assert done.code == 0


# D-223, #3618
def test_show_asks_the_items_repo_for_permission_as_the_desk_reads(tmp_path: Path) -> None:
    """The real read: GitHub's permission answer for the item's repo, made through the desk's gh; a
    read that fails is no permission (fails closed)"""
    world = world_of(tmp_path, WRITER, READER)
    world.replay.state["reads"][f"api repos/{REPO}/collaborators/carol/permission"] = '{"permission": "maintain"}'
    shown = world.run(*SHOW).json["texts"]
    assert [(text["author"], text["state"]) for text in shown] == [("carol", "unread")]
    assert f"api repos/{REPO}/collaborators/dave/permission" in world.replay.state["unknown"]


def pages(tmp_path: Path, cursor: str | None) -> TextHub:
    """A hub whose item 7 has two pages of comments, the first naming cursor as the next one's"""

    def gh(args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        author = {"__typename": "User", "login": "amy"}
        text = {
            "body": "x",
            "createdAt": ASKED_AT,
            "lastEditedAt": None,
            "author": author,
            "authorAssociation": "OWNER",
        }
        if any("viewer{login}" in word for word in args):
            return subprocess.CompletedProcess(args, 0, f"{BOT}\n", "")
        second = any(word.startswith("after=") for word in args)
        assert "after=None" not in args
        page = {"hasNextPage": not second, "endCursor": cursor}
        node = {**text, "comments": {"pageInfo": page, "nodes": [{**text, "databaseId": 102 if second else 101}]}}
        answer = {"data": {"repository": {"issueOrPullRequest": node}}}
        return subprocess.CompletedProcess(args, 0, json.dumps(answer), "")

    world = World.at(tmp_path)
    return TextHub(
        Writer(world.root, REPO, "readings show", environ={}, home=world.home, reach=AppReach.real(TokenFiles()), gh=gh)
    )


def test_every_page_of_the_comments_is_read_and_a_page_with_no_cursor_is_refused(tmp_path: Path) -> None:
    """The old read asked for the page after "None", which GitHub answers with the first one"""
    assert [str(text.of) for text in pages(tmp_path / "a", "c1").texts(7).texts] == ["body", "101", "102"]
    with pytest.raises(ShipmillError, match="cursor did not advance"):
        pages(tmp_path / "b", None).texts(7)
