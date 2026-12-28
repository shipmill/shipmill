"""Spec 089 (S-089-12): a subject left unchanged because it waits on another item names that
item in a comment the `waits-on item=<owner/repo#N>` pair opens (spec 160), posted as the
--bot-login; the walk that finds the subject idle hands it again once the named item was
updated after the hand. A marker by anyone else counts for nothing"""

import datetime as dt
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Marker
from shipmill.domain.gate.gate_records import WaitedItem
from shipmill.domain.items import command_marks
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.forge.change_check import waited_items, waits, waits_on
from shipmill.host.git import Git, state_dir
from shipmill.reconcile.state_read import StateRead

from .test_gate import checkout
from .test_gate_walk import NOW, REPO
from .tick_parts import watch_state

__all__ = ["checkout"]  # the fixture, imported for the tests below

BOT = "shipmill-demo[bot]"
APP = {"__typename": "Bot", "login": "shipmill-demo"}  # the bot as GraphQL spells its login
PERSON = {"__typename": "User", "login": "amy"}


# -- reading the markers


class GraphQL:
    """Answers the waits-on queries: each subject's comments, and each named item's updatedAt
    and closed (closed when listed in shut)"""

    def __init__(
        self,
        comments: Mapping[int, list[dict[str, Any]]],
        updated: Mapping[str, str | None],
        shut: frozenset[str] = frozenset(),
    ) -> None:
        self.comments, self.updated, self.shut = comments, updated, shut
        self.queries: list[str] = []

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        self.queries.append(query)
        if "comments(last: 50)" in query:
            assert dict(variables) == {"owner": "romamo", "name": "demo"}
            numbers = [int(n) for n in re.findall(r"i(\d+): issueOrPullRequest", query)]
            repo = {f"i{n}": {"comments": {"nodes": self.comments.get(n, [])}} for n in numbers}
            return {"data": {"repository": repo}}
        found = re.findall(r'(w\d+): resource\(url: "https://github\.com/([^/"]+/[^/"]+)/issues/(\d+)"\)', query)
        data: dict[str, Any] = {}
        for alias, repo, number in found:
            at = self.updated.get(f"{repo}#{number}")
            named = f"{repo}#{number}"
            data[alias] = None if at is None else {"updatedAt": at, "closed": named in self.shut}
        return {"data": data}


def marker(named: str, rest: str = "\nWaits for: the answer there.", repo: str = REPO) -> str:
    """The hold `shipmill wait` posts on an item of repo: its waits-on pair naming named, then
    rest, signed; a ref the registry refuses (`o/lib#0`) is spelled by hand, as a forged pair"""
    try:
        pair = command_marks.wait_pair(command_marks.WaitMark(ItemRef.parse(named)), repo)
    except ShipmillError:
        pair = f"Waits on {named}.\n<!-- shipmill:waits-on item={named} -->"
    return marked(f"{pair}{rest}")


def test_s089_12_the_newest_marker_by_the_bot_names_the_waited_item() -> None:
    comments = {
        3: [
            {"author": APP, "body": marker("romamo/demo#7")},
            {"author": APP, "body": marker("other/lib#12")},  # the newest by the bot wins
            {"author": PERSON, "body": marker("romamo/demo#9")},  # anyone else's counts for nothing
            {"author": APP, "body": "Still waiting.\n" + marker("romamo/demo#10", "")},  # not its first line
        ],
        4: [{"author": PERSON, "body": marker("romamo/demo#7")}],
        5: [{"author": {"__typename": "User", "login": BOT}, "body": marker("romamo/demo#8")}],  # REST's spelling
    }
    found = waits_on(REPO, [3, 4, 5], BOT, GraphQL(comments, {}))
    assert found == {3: ItemRef("other/lib", 12), 5: ItemRef("romamo/demo", 8)}


def test_s089_12_the_waited_items_are_read_across_repos_and_a_gone_one_wakes_nothing() -> None:
    graphql = GraphQL({}, {"romamo/demo#7": "2026-11-23T06:40:00Z", "other/lib#12": None})
    found = waited_items([ItemRef("romamo/demo", 7), ItemRef("other/lib", 12)], graphql)
    assert found == {ItemRef("romamo/demo", 7): WaitedItem(dt.datetime(2026, 11, 23, 6, 40, tzinfo=dt.UTC), False)}
    assert len(graphql.queries) == 1


def test_s089_12_a_subject_waiting_on_an_answer_elsewhere_wakes_once_it_comes() -> None:
    # #1441 waited on the answer on #1253; the answer came 2026-11-23 06:40, after the hand of 2026-11-20
    comments = {1441: [{"author": APP, "body": marker("shipmill/shipmill#1253")}]}
    graphql = GraphQL(comments, {"shipmill/shipmill#1253": "2026-11-23T06:40:00Z"})
    found = waits("romamo/demo", [1441], BOT, graphql)
    item = WaitedItem(dt.datetime(2026, 11, 23, 6, 40, tzinfo=dt.UTC), False)
    assert found == {1441: Marker(ItemRef("shipmill/shipmill", 1253), item)}
    assert waits("romamo/demo", [1441], "someone-else[bot]", graphql) == {}


def test_s089_12_a_gate_without_an_apps_bot_reads_no_marker(checkout: Git) -> None:
    def gh(cmd: list[str], workspace: Path) -> str:
        raise AssertionError("no bot: no marker counts, so nothing is read")

    assert watch_state(REPO, checkout.root, StateRead(), state_dir(checkout), NOW, gh).waited([3]) == {}


def test_s089_12_a_marker_naming_an_item_the_token_cant_read_wakes_nothing_and_fails_no_tick(checkout: Git) -> None:
    # gh api graphql exits 1 on any errors entry, as run_command raises: GitHub answers a
    # repository() or issueOrPullRequest() it can't resolve with a NOT_FOUND error, a resource() with null alone
    comments = [{"author": APP, "body": marker("other/private#12")}]

    def gh(cmd: list[str], workspace: Path) -> str:
        query = cmd[cmd.index("-f") + 1]
        if "comments(last: 50)" in query:
            return json.dumps({"data": {"repository": {"i3": {"comments": {"nodes": comments}}}}})
        if "repository(owner:" in query:
            raise ShipmillError("gh api graphql failed: Could not resolve to a Repository named 'other/private'.")
        return json.dumps({"data": {"w0": None}})

    read = StateRead(bot_login=BOT)
    found = watch_state(REPO, checkout.root, read, state_dir(checkout), NOW, gh).waited([3])
    assert found == {3: Marker(ItemRef("other/private", 12), None)}  # named, but nothing read: no wake
