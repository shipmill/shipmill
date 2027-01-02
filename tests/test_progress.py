"""`shipmill progress` and `shipmill gh ... --status`: an item's one status comment (specs 090 and 147)"""

import datetime as dt
import functools
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import frame, item_read
from shipmill.commands import progress as command
from shipmill.commands.frame import Desk
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.start import unread_take
from shipmill.domain.items.graph import Detail, Edge, EdgeType, ItemGraph, Node, conditions_of
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.state import Triaged
from shipmill.domain.items.status_comment import STILL_OPEN, status_text, with_holds
from shipmill.domain.marks.agent_marker import BODY_LIMIT, PAIR, marked
from shipmill.domain.marks.mention import bare_mention
from shipmill.domain.reference import ItemRef
from shipmill.forge.gh_status import status_write
from shipmill.forge.writer import AppReach, OneCall, Writer
from shipmill.host.git import Git
from shipmill.ops import Refused
from shipmill.ops.progress import ProgressHub
from shipmill.policy.private_file import PRIVATE_FILE
from shipmill.store.token_files import TokenFiles

from .gh_main import main
from .test_app import key_file
from .test_s158_item_cache import T0, Forge, iso, issue
from .test_s161_items_show import WIP
from .test_s161_live_at_write import reading
from .write_world import BOT, CONFIG, NUMBER, REPO, World, comment, landed

NOW = dt.datetime(2026, 12, 24, 9, 5, tzinfo=dt.UTC)
URL = f"https://github.com/{REPO}/issues/{NUMBER}#issuecomment-"
MARKER = status_text("x", NOW).splitlines()[1]


def old(id_: int, login: str = BOT, text: str = "Old") -> dict[str, Any]:
    return comment(id_, login, marked(status_text(text, NOW)))


def through_gh(world: World, *argv: str) -> int:
    """`shipmill gh` in the world's checkout"""
    return main(
        ["--repo", str(world.root), "gh", *argv],
        environ=world.environ,
        home=world.home,
        gh_writer=functools.partial(_writer, world),
    )


def _writer(world: World, top: Path, repo: str, command: str, **_given: object) -> Any:
    return world.writer(top, repo, command)


# proves: S-171-24, S-147-1, S-147-3, S-090-1, S-090-2
def test_s171_24_both_commands_write_one_status_comment(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = World.at(tmp_path, comments=[old(3, "someone")])
    first = world.run("progress", "7", "--text", "Rebased", "--json").json
    url = first["comment"]
    assert first == {
        "ok": True,
        "command": "progress",
        "item": f"{REPO}#{NUMBER}",
        "comment": url,
        "dry_run": False,
        "label_removed": False,
        "already": False,
        "lines": [],
        "created": True,
    }
    note = tmp_path / "note.md"
    note.write_text("CI pending", encoding="utf-8")
    assert through_gh(world, "issue", "comment", "7", "--status", "--body-file", str(note)) == 0
    assert capsys.readouterr().out == f"{url}\n"
    assert through_gh(world, "pr", "comment", "7", "--status", "--body", "Green") == 0
    again = world.run("progress", "7", "--text", "Merged", "--json").json
    assert (again["created"], again["comment"]) == (False, url)
    assert [step.split()[0] for step in world.steps] == ["POST", "PATCH", "PATCH", "PATCH"]
    _, body = world.bodies
    lines = body.splitlines()
    assert lines[:2] == ["Status.", MARKER] and re.fullmatch(r"Updated \d{4}-\d\d-\d\d \d\d:\d\d UTC", lines[2])
    assert lines[3:] == ["", "Merged", "", *PAIR.splitlines()]


def test_s090_3_the_writers_oldest_status_comment_is_edited(tmp_path: Path) -> None:
    unmarked = comment(1, BOT, status_text("no agent marker", NOW))
    others = [comment(n, "someone", "hello") for n in range(200, 320)]
    held = [unmarked, old(2, "someone"), *others, old(400, BOT.title().replace("[Bot]", "[bot]")), old(401)]
    world = World.at(tmp_path, comments=held)
    assert world.run("progress", "7", "--text", "New").code == 0
    changed = [c["id"] for c in world.item["comments"] if "\nNew\n" in c["body"]]
    assert changed == [400] and len(world.item["comments"]) == len(held)


def test_s147_1_a_dry_run_shows_the_comment_and_writes_nothing(tmp_path: Path) -> None:
    world = World.at(tmp_path, comments=[old(3)])
    found = world.run("progress", "7", "--text", "New", "--dry-run", "--json").json
    assert (found["comment"], found["dry_run"], found["created"]) == (None, True, False)
    assert "\nNew" in found["lines"][0] and world.steps == []


def test_s147_2_every_broken_rule_is_in_one_refusal_before_any_read(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    pair = "<!-- shipmill:relay question=#1 -->"
    text = f"thanks @amy\n{MARKER}\n{pair}\n<!-- shipmill:relay"
    codes = world.run("progress", "7", "--text", text, "--json").codes
    assert codes[:2] == ["MARKER_IN_TEXT", "MENTION"] and "MARKER_MALFORMED" in codes[2:]
    assert world.replay.state["unknown"] == [] and world.steps == []


@pytest.mark.parametrize(
    ("argv", "code"),
    [
        (["--text", "x" * BODY_LIMIT], "TOO_LONG"),
        ([], "BAD_ARGUMENTS"),
        (["--text", "a", "--body-file", "f.md"], "BAD_ARGUMENTS"),
        (["--body-file", "missing.md"], "BAD_ARGUMENTS"),
        (["--text", "  "], "BAD_ARGUMENTS"),
        (["--text", "a", "--product"], "BAD_ARGUMENTS"),
    ],
    ids=["too-long", "no-text", "both", "no-file", "empty", "product"],
)
def test_s147_2_a_text_that_cant_be_written_is_refused(tmp_path: Path, argv: list[str], code: str) -> None:
    world = World.at(tmp_path)
    answered = world.run("progress", "7", *argv, "--json")
    assert (answered.code, answered.codes, world.steps) == (2, [code], [])


# proves: S-147-2, S-090-5
@pytest.mark.parametrize("dry", [(), ("--dry-run",)], ids=["write", "dry-run"])
def test_s147_2_a_leak_names_its_kind_and_never_the_term(tmp_path: Path, dry: tuple[str, ...]) -> None:
    world = World.at(tmp_path)
    private = world.home / PRIVATE_FILE
    private.parent.mkdir(parents=True, exist_ok=True)
    private.write_text('terms = ["Acme Rocket"]\n', encoding="utf-8")
    answered = world.run("progress", "7", "--text", "acme rocket is pending", *dry, "--json")
    assert answered.codes == ["LEAK"] and "acme" not in answered.out.lower() and world.steps == []


# proves: S-158-33
def test_s158_33_the_cached_item_shows_the_comment_created_then_edited(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.seed()
    for text, edited in (("Rebased", False), ("Green", True)):
        assert world.run("progress", "7", "--text", text).code == 0
        row = world.row()
        assert row is not None
        [remark] = row.comments
        assert remark.agent and remark.author.login == BOT and (remark.edited is not None) is edited


# proves: S-158-34
@pytest.mark.parametrize("answer", ["not json\n", '{"id": 1}\n'], ids=["no JSON", "no comment facts"])
def test_s158_34_a_write_whose_answer_cant_be_read_drops_the_row(tmp_path: Path, answer: str) -> None:
    world = World.at(tmp_path)
    world.seed()

    def garbled(args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        before = len(world.steps)
        done = world.replay.gh(args, env, stdin)
        return done if len(world.steps) == before else subprocess.CompletedProcess(args, 0, answer, "")

    def writer(top: Path, repo: str, name: str, *, once: OneCall | None = None) -> Writer:
        return Writer(
            top,
            repo,
            name,
            once=once,
            environ=world.environ,
            home=world.home,
            gh=garbled,
            reach=AppReach.real(TokenFiles()),
        )

    at = functools.partial(frame.desk, environ=world.environ, login=lambda: "amy", writer=writer)
    with pytest.raises(Refused):
        command.run(["7", "--text", "Rebased", "--repo", str(world.root)], at)
    assert len(world.bodies) == 1 and world.row() is None


# a write that went through with its answer lost is found by its marker and edited
def test_s171_24_a_retry_edits_the_comment_whose_answer_was_lost(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.fail(0, "gh: HTTP 502", landed=True)
    assert world.run("progress", "7", "--text", "Rebased", "--json").code == 2
    assert world.run("progress", "7", "--text", "Rebased", "--json").json["created"] is False
    assert len(world.bodies) == 1


@pytest.mark.parametrize(
    ("argv", "said"),
    [
        (["issue", "comment", "7", "--status", "--body", "cc @amy"], "MENTION: "),
        (["issue", "comment", "7", "--status", "--body", " "], "BAD_ARGUMENTS: "),
        (["issue", "comment", "7", "--status", "--body", "<!-- shipmill:relay"], "MARKER_MALFORMED: "),
        (["issue", "comment", "7", "--status"], "with no --body"),
        (["issue", "comment", "7", "--status", "--status", "--body", "a"], "given 2 times"),
        (["issue", "comment", "7", "--status", "--edit-last", "--body", "a"], "--edit-last"),
        (["issue", "create", "--status", "--body", "a"], "only `gh issue comment <n>`"),
        (["--product", REPO, "issue", "comment", "7", "--status", "--body", "a"], "--product"),
    ],
)
def test_s090_4_status_is_refused_with_no_write(tmp_path: Path, argv: list[str], said: str) -> None:
    world = World.at(tmp_path)
    with pytest.raises(ShipmillError) as refused:
        through_gh(world, *argv)
    shown = refused.value.lines()[0] if isinstance(refused.value, Refused) else str(refused.value)
    assert said in shown and world.steps == []


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("cc @amy", "amy"),
        ("(@amy)", "amy"),
        ("`@amy` and ``x ` @bo``", None),
        ("```\n@amy\n```\ndone", None),
        ("~~~\n@amy\n```\n@bo\n~~~\n@cy", "cy"),
        ("<!-- @amy -->", None),
        ("mail amy@example.com, docs/@amy, @shipmill-demo[bot]", None),
    ],
)
def test_s090_4_a_bare_mention_is_one_github_emails(text: str, found: str | None) -> None:
    assert bare_mention(text) == found


def test_the_item_may_be_another_repos_than_the_checkouts(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    Git(world.root, "t", "t@example.com").run("remote", "set-url", "origin", "https://github.com/romamo/other.git")
    assert world.run("progress", "7", "--text", "a", "-R", REPO, "--json").json["item"] == f"{REPO}#7"
    assert world.run("progress", "7", "--text", "a", "-R", "").code == 2
    assert len(world.steps) == 1


def test_d84_a_component_writes_to_its_own_repo_alone(tmp_path: Path) -> None:
    config = f'{CONFIG}\n[product]\nhome = "romamo/home"\n'
    world = World.at(tmp_path, config=config)
    assert world.run("progress", "7", "--text", "a", "-R", "romamo/other", "--json").code == 2
    assert world.steps == []
    assert world.run("progress", "7", "--text", "a", "-R", REPO, "--json").code == 0


# -- `--holds`: the list of what still holds the item, read live -----------------------------------

BLOCKER, ADDED = 11, 12
RULES = WIP.__class__(
    {
        NUMBER: Triaged("BLOCKED", f"waits on {REPO}#{BLOCKER}:open", Holder.POSTPONED),
        BLOCKER: Triaged("IN_PROGRESS", None, Holder.AGENT),
        ADDED: Triaged("IN_PROGRESS", None, Holder.AGENT),
    }
)


def on(number: int) -> ItemRef:
    return ItemRef(REPO, number)


def told(world: World, forge: Forge, *argv: str) -> list[str]:
    """The lines of the comment `progress 7 --holds` writes, its item graph read from forge"""

    def holds(here: Desk[ProgressHub], number: int) -> ItemGraph:
        return item_read.live(reading(forge, RULES), item_read.ReadSettings(), here.top, on(number), None).graph

    effect = command.run(["7", "--text", "Waits", "--holds", *argv, "--repo", str(world.root)], world.desk, holds)
    body = effect.result.lines[0] if effect.result.dry_run else world.bodies[-1]
    return body.splitlines()


# proves: S-161-39
def test_s161_39_the_list_is_read_live_not_from_the_cache(tmp_path: Path) -> None:
    world, forge = World.at(tmp_path), Forge()
    forge.put(issue(NUMBER, T0, REPO, waits_on=(on(BLOCKER),)))
    forge.put(issue(BLOCKER, T0, REPO))
    lines = told(world, forge, "--dry-run")
    [listed] = [line for line in lines[lines.index(STILL_OPEN) + 1 :] if line.startswith("- ")]
    assert re.fullmatch(rf"- #{BLOCKER}: IN_PROGRESS, holder `[a-z]+`, needs .+", listed), listed
    later = T0 + dt.timedelta(minutes=1)  # since: one closed, which the cache holds open, and one added
    forge.put(issue(BLOCKER, later, REPO, open=False, closed_at=iso(later)))
    forge.put(issue(ADDED, later, REPO))
    forge.put(issue(NUMBER, later, REPO, waits_on=(on(BLOCKER), on(ADDED))))
    lines = told(world, forge)
    after = lines[lines.index(STILL_OPEN) + 1 :]
    assert after[0].startswith(f"- #{ADDED}: IN_PROGRESS, holder `") and after[1] == ""


# proves: S-161-39
def test_s161_39_with_nothing_open_the_text_stands_alone(tmp_path: Path) -> None:
    forge = Forge()
    forge.put(issue(NUMBER, T0, REPO))
    assert STILL_OPEN not in told(World.at(tmp_path), forge)
    assert forge.list_reads == [REPO]


# proves: S-161-39
def test_s161_39_without_holds_no_graph_is_read(tmp_path: Path) -> None:
    def holds(here: Desk[ProgressHub], number: int) -> ItemGraph:
        raise AssertionError("the item's graph was read")

    world = World.at(tmp_path)
    command.run(["7", "--text", "Building", "--repo", str(world.root)], world.desk, holds)
    assert len(world.bodies) == 1


def test_s161_39_an_unread_item_is_listed_with_why_on_one_line() -> None:
    root, gone = on(1), on(2)
    why = "HTTP 502\nx\u202e"
    nodes = {
        root: Node(Kind.ISSUE, "t", None, (), True, "BLOCKED", Holder.POSTPONED, True, (), False),
        gone: Node(
            None,
            None,
            None,
            (),
            None,
            None,
            None,
            False,
            conditions_of(unread_take(why), True),  # spec 162 section 9: "a read that succeeds", on nothing
            False,
            why,
        ),
    }
    graph = ItemGraph(root, NOW, nodes, (Edge(root, gone, EdgeType.WAITS_ON),), Detail())
    assert with_holds("Text", graph).splitlines() == [
        "Text",
        "",
        STILL_OPEN,
        "- #2: unread: HTTP 502 x, holder `none`, needs a read that succeeds",
    ]


# proves: S-171-5
def test_s158_23_the_status_route_brings_the_cache_up_to_its_write(tmp_path: Path) -> None:
    alone, routed = World.at(tmp_path / "a"), World.at(tmp_path / "b")
    for world in (alone, routed):
        world.seed()
    alone.run("progress", "7", "--text", "Rebased")
    through_gh(routed, "issue", "comment", "7", "--status", "--body", "Rebased")
    assert routed.row() == alone.row()


def test_s090_1_a_url_names_the_item_and_an_app_key_and_as_host_reach_the_writer(tmp_path: Path) -> None:
    world, given = World.at(tmp_path), []
    landed(world.root, CONFIG.replace('identity = "host"', "app_id = 4242"))
    key, url = str(key_file(tmp_path)), f"https://github.com/{REPO}/issues/7"

    def writer(top: Path, repo: str, name: str, **how: Any) -> Any:
        given.append((repo, how["once"].as_host, how["environ"].get("SHIPMILL_APP_KEY")))
        raise ShipmillError("no write")

    argv = ["--repo", str(world.root), "gh", "--app-key", key, "issue", "comment", "--status", "--body", "a", url]
    with pytest.raises(ShipmillError, match="no write"):
        main(argv, environ=world.environ, home=world.home, gh_writer=writer)
    landed(world.root, CONFIG)
    with pytest.raises(ShipmillError, match="no write"):
        main(["--repo", str(world.root), "gh", "--as-host", *argv[5:]], environ={}, home=world.home, gh_writer=writer)
    assert given == [(REPO, False, key), (REPO, True, None)]


def test_s1_a_legacy_status_comment_is_not_found_so_one_is_created(tmp_path: Path) -> None:
    legacy = marked("<!-- shipmill:status -->\nUpdated 2026-11-24 10:15 UTC\n\nOld")
    world = World.at(tmp_path, comments=[comment(3, BOT, legacy)])
    assert world.run("progress", "7", "--text", "New", "--json").json["created"] is True


def test_s160_3_a_pair_its_own_command_writes_is_refused_and_the_words_alone_pass(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    pair = "Decided.\n<!-- shipmill:decided by=amy -->"
    codes = world.run("progress", "7", "--text", pair, "--json").codes
    assert codes[0] in ("WRITER_BY_OPERATION", "MARKER_MALFORMED") and world.steps == []
    assert world.run("progress", "7", "--text", "Decision by me.").code == 0


def test_s090_4_without_a_status_write_gh_gets_its_arguments_as_given() -> None:
    def unread(name: str, value: str) -> str:
        raise AssertionError(f"{name} {value} was read")

    plain = ["issue", "comment", "7", "--body", "--status"]  # a body, no flag
    assert status_write(plain, unread) == (None, plain)
    assert status_write(["issue", "comment", "--status", "--help"], unread) == (None, ["issue", "comment", "--help"])


def test_s147_2_an_item_that_cant_be_read_is_refused_with_no_write(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    answered = world.run("progress", "8", "--text", "a", "--json")
    assert (answered.code, answered.codes, world.steps) == (2, ["FAILED"], [])
