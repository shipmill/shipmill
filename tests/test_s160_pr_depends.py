"""Spec 160 part 3e-2e (#2960): what a pull request depends on comes from its body's reading's
`depends=` and the `waits-on` pairs shipmill posts on it, never a `Depends on #N` line (S-160-23).
GitHub's blocked-by relation holds issues alone, so a pull request's dependency is the reading of a
person's body, or, on shipmill's own pull request, the pair `shipmill wait` and `chains.py link`
post. The triage facts, the gate's change check, the watch's WAITS_ON part and `chains.py link`
read and write it so"""

import json
from collections.abc import Callable
from types import ModuleType
from typing import Any

import pytest

from shipmill import command_marks, walk
from shipmill.agent_marker import marked
from shipmill.gate import cleared_pulls, held_items, pull_waits
from shipmill.model import ItemRef
from shipmill.state import triage, watch
from shipmill.walk import Changes, Pull, WaitedItem

from . import items, threads
from .test_chains import Forge, link
from .test_chains import ch as ch  # noqa: F401  (the fixture)
from .test_gate_parked_holds import BEFORE, HEAD

REPO = "o/r"
BOT = "shipmill-o[bot]"
CREATED = "2026-01-01T00:00:00Z"
LINE = "Adds the parser.\n\nDepends on #12"


def node(number: int = 7, body: str = LINE, comments: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    """An open pull request as PULL_DEPENDS reads it: a person's body, amy's, an OWNER"""
    return {
        "number": number,
        "body": body,
        "createdAt": CREATED,
        "lastEditedAt": None,
        "author": {"__typename": "User", "login": "amy"},
        "authorAssociation": "OWNER",
        "comments": {"nodes": list(comments)},
    }


def comment(body: str, *, login: str = "shipmill-o", bot: bool = True, association: str = "NONE") -> dict[str, Any]:
    return {
        "databaseId": 501,
        "body": body,
        "createdAt": "2026-01-02T00:00:00Z",
        "lastEditedAt": None,
        "author": {"__typename": "Bot" if bot else "User", "login": login},
        "authorAssociation": association,
    }


def read(pull: dict[str, Any], *refs: str) -> dict[str, Any]:
    """The pull request with its body's reading, by the App, holding depends= refs"""
    return threads.read_body(pull, BOT, repo=REPO, depends=tuple(ItemRef.parse(r, home=REPO) for r in refs))


def depends(pull: dict[str, Any], bot_login: str | None = BOT, trusted_only: bool = False) -> list[str]:
    return [f"{o}/{n}#{k}" for o, n, k in triage.pull_depends(pull, ("o", "r"), bot_login, trusted_only)]


def fact_node(pull: dict[str, Any]) -> dict[str, Any]:
    """The pull request as the triage read's PULL_FACTS reads it"""
    return {
        **pull,
        "title": "Add the parser",
        "state": "OPEN",
        "closedAt": None,
        "updatedAt": CREATED,
        "labels": {"nodes": []},
        "headRefOid": "a" * 40,
        "baseRefName": "main",
        "isDraft": False,
        "mergeStateStatus": "CLEAN",
        "isCrossRepository": False,
        "assignees": {"nodes": []},
        "commits": {"nodes": []},
    }


# -- the reader, and the facts the item cache keeps


def test_s160_23_a_depends_on_line_alone_holds_nothing() -> None:
    assert depends(node()) == []
    assert triage.pull_facts(fact_node(node()), ("o", "r"), bot_login=BOT).waits_on == ()


def test_s160_23_a_persons_pull_request_depends_on_what_its_reading_says() -> None:
    pull = read(node(body="Adds the parser."), "#12", "x/y#3")
    assert depends(pull) == ["o/r#12", "x/y#3"]
    facts = triage.pull_facts(fact_node(pull), ("o", "r"), bot_login=BOT)
    assert [str(r) for r in facts.waits_on] == ["o/r#12", "x/y#3"]
    assert [str(r) for r in facts.depends.refs] == ["o/r#12", "x/y#3"]


def test_s160_23_shipmills_waits_on_pair_holds_it_and_a_turn_holds_nothing() -> None:
    own = node(body=items.body("Builds the parser"))
    held = comment(threads.waits_on("o/r#12", "the schema", repo=REPO))
    assert depends({**own, "comments": {"nodes": [held]}}) == ["o/r#12"]
    turn = comment(threads.waits_on("o/r#12", turn=True, repo=REPO))
    assert depends({**own, "comments": {"nodes": [turn]}}) == []
    pasted = comment(held["body"], login="eve", bot=False, association="OWNER")
    assert depends({**own, "comments": {"nodes": [pasted]}}) == []  # D-62: the App's alone where it is set


def test_s160_23_with_trusted_only_an_outsiders_pair_holds_nothing() -> None:
    signed = threads.waits_on("o/r#12", "the schema", repo=REPO)
    outsider = node(comments=(comment(signed, login="eve", bot=False, association="NONE"),))
    assert depends(outsider, None) == ["o/r#12"]
    assert depends(outsider, None, trusted_only=True) == []


# -- the gate's change check and its readers


def change_node(pull: dict[str, Any]) -> dict[str, Any]:
    """The pull request as the change check's pulls connection reads it"""
    return {
        **pull,
        "updatedAt": CREATED,
        "isDraft": False,
        "isCrossRepository": False,
        "mergeable": "MERGEABLE",
        "headRefOid": "a" * 40,
        "headRefName": "feat/7-parser",
        "labels": {"nodes": []},
        "assignees": {"nodes": []},
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]},
    }


def checked(*pulls: dict[str, Any]) -> Changes:
    default = {"name": "main", "target": {"oid": "b" * 40, "statusCheckRollup": None, "history": {"nodes": []}}}
    data = {"defaultBranchRef": default, "latestRelease": None}
    nodes = {"pulls": [change_node(p) for p in pulls], "incidents": [], "updated": [], "closed": []}
    return walk.changes_of(data, nodes, [], None, ("o", "r"), BOT)


def test_s160_23_the_change_check_passes_what_each_pull_request_depends_on() -> None:
    changes = checked(node(7), read(node(8, body="Adds it."), "x/y#3"))
    prs: list[dict[str, Any]] = json.loads(json.dumps(changes.known["prs"]))
    assert [(p["number"], p["depends"]) for p in prs] == [(7, []), (8, ["x/y#3"])]
    assert all("body" not in p for p in prs)
    assert "body createdAt lastEditedAt" in walk.change_query(tuple(walk.CONNECTIONS))


def known(**depends: list[str]) -> Changes:
    numbers = {n: int(n.removeprefix("n")) for n in depends}
    prs = [
        {"number": numbers[n], "isDraft": False, "isCrossRepository": False, "depends": on} for n, on in depends.items()
    ]
    return Changes("sig", known={"prs": prs}, pulls={k: Pull(HEAD, BEFORE) for k in numbers.values()})


def test_s160_23_the_gate_holds_and_wakes_a_pull_request_by_what_it_depends_on() -> None:
    changes = known(n7=[], n8=["x/y#3"], n9=["o/r#12"])
    assert held_items(changes, REPO) == [ItemRef(REPO, 12), ItemRef("x/y", 3)]
    seen = {ItemRef("x/y", 3): WaitedItem(BEFORE, True, BEFORE), ItemRef(REPO, 12): WaitedItem(BEFORE, False)}
    assert pull_waits(changes, REPO, seen) == {9: (ItemRef(REPO, 12),)}
    assert cleared_pulls(changes, REPO, seen) == {8: BEFORE}


# -- the watch's WAITS_ON part


def watch_pr(number: int) -> dict[str, Any]:
    """An open pull request as gh pr list prints watch_state.py's PR_FIELDS"""
    return {
        "number": number,
        "isDraft": False,
        "isCrossRepository": False,
        "labels": [],
        "headRefOid": "a" * 40,
        "assignees": [],
        "author": {"login": "amy"},
    }


def fake(answers: dict[str, Any]) -> Callable[[list[str]], str]:
    def run(cmd: list[str]) -> str:
        return json.dumps(answers["pr list" if cmd[1:3] == ["pr", "list"] else "graphql"])

    return run


def test_s160_23_the_watch_parks_a_pull_request_by_its_reading_never_its_line() -> None:
    nodes = {"n7": node(7), "n8": read(node(8, body="Adds it."), "#12")}
    answers = {"pr list": [watch_pr(7), watch_pr(8)], "graphql": {"data": {"repository": nodes}}}
    prs = watch.listed_prs(REPO, BOT, False, fake(answers))
    assert [(p["number"], p["depends"]) for p in prs] == [(7, []), (8, ["o/r#12"])]
    assert watch.depends_holds(prs, REPO, lambda refs: dict.fromkeys(refs, "OPEN")) == {8: ["o/r#12"]}


# -- chains.py link on a pull request


def test_s160_23_link_posts_the_waits_on_pair_on_shipmills_pull_request(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#21", marked("Builds the parser."), kind="PullRequest")
    forge.add("o/r#25", kind="PullRequest")
    assert link(ch, forge, "o/r#21", "--blocked-by", "o/r#25") == 0
    assert forge.writes() == ["comment"]  # no body edit, no relation
    [(ref, body)] = forge.comments
    assert ref == "o/r#21" and command_marks.waits_on(body, REPO) == command_marks.WaitMark(ItemRef(REPO, 25))
    assert capsys.readouterr().out.strip() == "added to o/r#21: a waits-on pair on o/r#25"
    forge.calls.clear()
    assert link(ch, forge, "o/r#21", "--blocked-by", "o/r#25") == 0
    assert forge.writes() == [] and capsys.readouterr().out.strip() == "already linked"


def test_s160_23_link_writes_nothing_on_a_persons_pull_request(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#21", "Builds the parser.\n", kind="PullRequest")
    forge.add("o/r#25", kind="PullRequest")
    with pytest.raises(SystemExit) as exit_:
        link(ch, forge, "o/r#21", "--blocked-by", "o/r#25")
    assert exit_.value.code == 2
    assert "a person's pull request" in capsys.readouterr().err
    assert forge.writes() == [] and forge.body("o/r#21") == "Builds the parser.\n"
